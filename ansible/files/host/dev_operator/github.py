from __future__ import annotations

import base64
import json
import os
import re
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .registry import Project, ProjectError
from .runtime import Runtime

SERVER = "common-dev-github-proxy"  # The nginx container, made by dev-github-proxy.service.
ALIAS = "github-proxy"  # Its host name inside the development containers.
API = "https://api.github.com"

# Git keeps showing github.com as the host of the remote, which gh needs to recognize the repository.
# The change to http:// lets nginx read the request and add the token; nginx uses HTTPS to GitHub.
GIT_SETTINGS = f"""git config --system url.http://github.com/.insteadOf https://github.com/ &&
git config --system http.http://github.com/.proxy http://{ALIAS}:80"""


@dataclass(frozen=True)
class Access:
  """What a token can reach, as GitHub reports it."""
  repositories: list[str]
  expiration: str


def query(token: str) -> Access | None:
  """Return None when GitHub refuses the token."""
  repositories: list[str] = []
  expiration = ""
  url: str | None = f"{API}/user/repos?visibility=private&per_page=100"
  while url is not None:
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"})
    try:
      with urllib.request.urlopen(request, timeout=30) as response:
        repositories.extend(item["full_name"] for item in json.load(response))
        expiration = response.headers.get("GitHub-Authentication-Token-Expiration", "")
        following = re.search(r'<([^>]+)>; rel="next"', response.headers.get("Link", ""))
    except urllib.error.HTTPError as error:
      if error.code == 401:
        return None
      raise ProjectError(f"GitHub の API が失敗しました。HTTP {error.code}") from error
    except OSError as error:
      raise ProjectError(f"GitHub に接続できません。{error}") from error
    url = following.group(1) if following else None
  return Access(sorted(repositories), expiration)


class GitHub:
  """Keep one token per project, and let the shared nginx add it to the requests of that project."""

  def __init__(self, root: Path) -> None:
    self.folder = root / "github"  # Root only. The nginx container mounts it.

  def token_path(self, project: Project) -> Path:
    return self.folder / f"{project.id}.token"

  def token(self, project: Project) -> str | None:
    path = self.token_path(project)
    return path.read_text() if path.is_file() else None

  def write_secret(self, path: Path, content: str) -> None:
    self.folder.mkdir(mode=0o700, exist_ok=True)
    # NamedTemporaryFile creates the file with mode 0600.
    with tempfile.NamedTemporaryFile("w", dir=self.folder, delete=False) as pending:
      pending.write(content)
    os.replace(pending.name, path)

  def apply(self) -> None:
    """Tell nginx which token belongs to which project network. Docker may give a new network another subnet."""
    basic, bearer = [], []
    for path in sorted(self.folder.glob("*.token")):
      token = path.read_text()
      subnets = Runtime.docker(
        "network", "inspect", "--format", "{{range .IPAM.Config}}{{println .Subnet}}{{end}}", f"common-dev-{path.stem}",
        absent_ok=True,
      )
      for subnet in (subnets or "").split():
        # Git over HTTPS takes the token as a password, the API as a bearer token.
        basic.append(f'{subnet} "Basic {base64.b64encode(f"x-access-token:{token}".encode()).decode()}";\n')
        bearer.append(f'{subnet} "Bearer {token}";\n')
    self.write_secret(self.folder / "basic.conf", "".join(basic))
    self.write_secret(self.folder / "bearer.conf", "".join(bearer))
    # Without the container there is nothing to reload: nginx reads the files when it starts.
    Runtime.docker("exec", SERVER, "nginx", "-s", "reload", absent_ok=True)

  def is_attached(self, project: Project) -> bool:
    networks = Runtime.docker("container", "inspect", "--format", "{{json .NetworkSettings.Networks}}", SERVER, absent_ok=True)
    return networks is not None and Runtime.resource_name(project) in json.loads(networks)

  def connect(self, project: Project) -> None:
    """Let a running project reach nginx. Git goes through it only when the project has a token."""
    # The tokens first: a new network may have the subnet of a deleted one.
    self.apply()
    name = Runtime.resource_name(project)
    if not self.is_attached(project):
      Runtime.docker("network", "connect", "--alias", ALIAS, name, SERVER)
    if self.token(project) is not None:
      Runtime.docker("exec", "--user", "root", name, "sh", "-c", GIT_SETTINGS)

  def register(self, project: Project, token: str) -> None:
    self.write_secret(self.token_path(project), token)

  def forget(self, project: Project) -> None:
    """Remove the token from this host and leave the network. The token stays valid on GitHub."""
    self.token_path(project).unlink(missing_ok=True)
    self.apply()
    if self.is_attached(project):
      Runtime.docker("network", "disconnect", Runtime.resource_name(project), SERVER)
