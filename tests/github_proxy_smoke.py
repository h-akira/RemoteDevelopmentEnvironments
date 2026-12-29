"""Use git and gh in real project containers, through the real nginx, against a stand-in for GitHub.

The stand-in has its own certificate authority, so no request leaves this machine and no real token is needed.
Everything has a random name and is removed at the end. Usage: python tests/github_proxy_smoke.py
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST = ROOT / "ansible/files/host"
sys.path.insert(0, str(HOST))
from dev_operator import github
from dev_operator.__main__ import Application, main as operate
from dev_operator.registry import Project, Registry
from dev_operator.runtime import Runtime

NAME = f"github-smoke-{secrets.token_hex(3)}"
FAKE = f"{NAME}-fake"
IMAGE = f"rde-workspace:{NAME}"
TOKENS = {"github_pat_one": ["me/one", "me/extra"], "github_pat_two": ["me/two"]}

# github.com serves Git with git http-backend, api.github.com answers GET /repos/<owner>/<repository>.
FAKE_GITHUB = r'''
import base64, http.server, json, os, ssl, subprocess, sys

TOKENS = json.loads(sys.argv[1])

class Handler(http.server.BaseHTTPRequestHandler):
  protocol_version = "HTTP/1.1"

  def body(self):
    if self.headers.get("Transfer-Encoding") != "chunked":
      return self.rfile.read(int(self.headers.get("Content-Length", 0)))
    data = b""
    while size := int(self.rfile.readline(), 16):
      data += self.rfile.read(size)
      self.rfile.readline()
    self.rfile.readline()
    return data

  def reply(self, status, headers, data):
    self.send_response(status)
    for name, value in headers:
      self.send_header(name, value)
    self.send_header("Content-Length", str(len(data)))
    self.end_headers()
    self.wfile.write(data)

  def handle_request(self):
    data = self.body()
    path, _, query = self.path.partition("?")
    kind, _, value = self.headers.get("Authorization", "").partition(" ")
    api = self.headers["Host"] == "api.github.com"
    parts = path.strip("/").split("/")
    if api:
      token, repository = (value if kind == "Bearer" else ""), "/".join(parts[1:3])
    else:
      token = base64.b64decode(value).decode().removeprefix("x-access-token:") if kind == "Basic" else ""
      repository = "/".join(parts[:2]).removesuffix(".git")
    if len(self.headers.get_all("Authorization", [])) != 1 or repository not in TOKENS.get(token, []):
      return self.reply(404, [], b'{"message":"Not Found"}')
    if api:
      return self.reply(200, [("Content-Type", "application/json")], json.dumps({"full_name": repository, "method": self.command}).encode())
    environment = {**os.environ, "GIT_PROJECT_ROOT": "/srv/git", "GIT_HTTP_EXPORT_ALL": "1", "REMOTE_USER": "x", "PATH_INFO": "/" + repository + ".git/" + "/".join(parts[2:]),
      "QUERY_STRING": query, "REQUEST_METHOD": self.command, "CONTENT_TYPE": self.headers.get("Content-Type", ""), "CONTENT_LENGTH": str(len(data)),
      "HTTP_CONTENT_ENCODING": self.headers.get("Content-Encoding", ""), "GIT_PROTOCOL": self.headers.get("Git-Protocol", "")}
    head, _, content = subprocess.run(["git", "http-backend"], input=data, env=environment, stdout=subprocess.PIPE).stdout.partition(b"\r\n\r\n")
    headers = [tuple(line.split(": ", 1)) for line in head.decode().split("\r\n")]
    status = next((int(value.split()[0]) for name, value in headers if name == "Status"), 200)
    self.reply(status, [item for item in headers if item[0] != "Status"], content)

  do_GET = do_POST = handle_request

for repositories in TOKENS.values():
  for repository in repositories:
    subprocess.run(["git", "init", "-q", "--bare", f"/srv/git/{repository}.git"], check=True)
server = http.server.ThreadingHTTPServer(("", 443), Handler)
context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
context.load_cert_chain("/tls/server.pem")
server.socket = context.wrap_socket(server.socket, server_side=True)
server.serve_forever()
'''


def docker(*args: str) -> str:
  output = Runtime.docker(*args)
  assert output is not None
  return output


def check(title: str, actual: object, expected: object) -> None:
  print(f"{'OK' if actual == expected else 'NG'}: {title}")
  assert actual == expected, f"{title}: expected {expected!r}, got {actual!r}"


def certificates(folder: Path) -> None:
  """Make server.pem for both GitHub names, and ca.pem that signs it."""
  folder.mkdir()
  script = """set -e
    openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN=smoke-ca -keyout ca.key -out ca.pem
    openssl req -newkey rsa:2048 -nodes -subj /CN=github.com -keyout server.key -out server.csr
    printf 'subjectAltName=DNS:github.com,DNS:api.github.com' > extension
    openssl x509 -req -in server.csr -CA ca.pem -CAkey ca.key -CAcreateserial -days 2 -extfile extension -out server.crt
    cat server.crt server.key > server.pem"""
  subprocess.run(["sh", "-c", script], cwd=folder, check=True, capture_output=True)


def proxy_command(data: Path) -> list[str]:
  """The docker run command of the unit, with a separate name and separate files."""
  unit = (HOST / "dev-github-proxy.service").read_text().replace("\\\n", " ")
  command = shlex.split(re.search(r"^ExecStart=(.*)$", unit, re.M).group(1))[1:]
  replaced = [
    item.replace("common-dev-github-proxy", NAME).replace("/etc/common-dev/github-proxy.conf", str(HOST / "github-proxy.conf"))
    .replace("/srv/dev-data", str(data))
    for item in command
  ]
  authority = f"type=bind,source={data / 'tls/ca.pem'},target=/etc/ssl/certs/ca-certificates.crt,readonly"
  return [replaced[0], "--detach", "--mount", authority, *replaced[1:]]


class SmokeRuntime(Runtime):
  def prepare_project(self, project: Project) -> tuple[Path, Path]:
    storage, key = super().prepare_project(project)
    if os.geteuid() != 0:  # The bind mount preserves the host UID on Docker Desktop.
      for name in ("workspace", "claude", "codex"):
        (storage / name).chmod(0o777)
    return storage, key


def main() -> None:
  docker("build", "--tag", IMAGE, str(ROOT / "ansible/files/container"))
  github.SERVER = NAME
  with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as folder:
    data = Path(folder)
    identity = data / "client"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(identity)], check=True)
    (data / "keys").mkdir()
    (data / "keys/authorized_keys").write_text(identity.with_suffix(".pub").read_text())
    (data / "claude-code").mkdir()
    certificates(data / "tls")
    access = github.GitHub(data)
    app = Application(Registry(data), SmokeRuntime(data, data / "keys", data / "claude-code", IMAGE, container_runtime="runc"), lambda: None, github=access)

    def operator(*args: str) -> None:
      assert operate(args, app) == 0, args

    def run(name: str, script: str) -> tuple[int, str]:
      """Run a script over SSH, as a person or an agent in the development container does."""
      project = app.registry.load()[name]
      result = subprocess.run([
        "ssh", "-F", "/dev/null", "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes", "-o", "LogLevel=ERROR", "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null", "-i", str(identity), "-p", str(project.ssh_port), "developer@127.0.0.1",
        f"export GIT_TERMINAL_PROMPT=0; {script}",
      ], capture_output=True, text=True, timeout=60)
      return result.returncode, (result.stdout + result.stderr).strip()

    def refused(name: str, script: str, reason: str) -> bool:
      code, output = run(name, script)
      if code == 0 or reason not in output:
        print(code, output)
      return code != 0 and reason in output

    try:
      docker("network", "create", NAME)
      docker(
        "run", "--detach", "--name", FAKE, "--network", NAME, "--network-alias", "github.com", "--network-alias", "api.github.com",
        "--mount", f"type=bind,source={data / 'tls'},target=/tls,readonly", "--entrypoint", "python3", IMAGE, "-c", FAKE_GITHUB, json.dumps(TOKENS),
      )
      access.folder.mkdir(mode=0o700)
      for name in ("basic.conf", "bearer.conf"):
        (access.folder / name).touch()
      docker(*proxy_command(data))
      for name in ("one", "two", "none"):
        operator("create", name)
      projects = app.registry.load()
      for name in ("one", "two"):
        access.register(projects[name], f"github_pat_{name}")
        access.connect(projects[name])
      time.sleep(1)  # The old nginx worker may take the first request after a reload.

      push = """set -e
        git config --global user.name ai; git config --global user.email ai@example.invalid
        git init -q /workspace/{0}; cd /workspace/{0}; git remote add origin https://github.com/me/{0}.git
        head -c 3000000 /dev/urandom > big; echo {0} > f; git add .; git commit -qm first; git push -q origin main
        git clone -q https://github.com/me/{0}.git /tmp/{0}; cat /tmp/{0}/f"""
      for project, repository in (("one", "one"), ("one", "extra"), ("two", "two")):
        check(f"git: {project} pushes to and clones me/{repository}", run(project, push.format(repository)), (0, repository))
      check("git: the remote is still shown as github.com", run("one", "git -C /workspace/one remote get-url origin")[1], "http://github.com/me/one.git")
      for repository in ("one", "extra"):
        check(f"gh: finds me/{repository} from the current directory", run("one", f"cd /workspace/{repository} && gh api 'repos/{{owner}}/{{repo}}' --jq .full_name"), (0, f"me/{repository}"))
      check("gh: sends a write", run("two", "cd /workspace/two && gh api 'repos/{owner}/{repo}/pulls' -f title=t --jq .method"), (0, "POST"))

      check("git: the repository of the other project is refused", refused("one", "git ls-remote https://github.com/me/two.git", "not found"), True)
      check("gh: the repository of the other project is refused", refused("one", "gh api repos/me/two", "Not Found"), True)
      stolen = "github_pat_two"
      check("git: credentials of the client are replaced", refused("one", f"git ls-remote http://x-access-token:{stolen}@github.com/me/two.git", "not found"), True)
      check("gh: credentials of the client are replaced", refused("one", f"GH_TOKEN={stolen} gh api repos/me/two", "Not Found"), True)
      forged = "-H 'Authorization: Bearer github_pat_two' -H 'X-Forwarded-For: 127.0.0.1' -H 'X-Real-IP: 127.0.0.1'"
      check("curl: forged headers do not change the token", run("one", f"curl -s -o /dev/null -w '%{{http_code}}' {forged} -H 'Host: api.github.com' http://github-proxy/repos/me/two")[1], "404")
      check("a project without a token is refused", refused("none", "gh api repos/me/one", "No GitHub token is registered"), True)
      check("a project without a token uses the real address for git", run("none", "git config --system --get-regexp 'github'"), (1, ""))
      check("other hosts are refused", run("one", "curl -s -o /dev/null -w '%{http_code}' -H 'Host: example.com' http://github-proxy/")[1], "403")
      check("nginx does not forward packets", docker("exec", NAME, "cat", "/proc/sys/net/ipv4/ip_forward").strip(), "0")
      check("no token is readable in the container", run("one", "env | grep -c github_pat; grep -rs github_pat_one ~ /etc /run /workspace | wc -l")[1], "0\n0")

      operator("recreate", "one")
      check("git and gh work after recreate", run("one", "cd /workspace/one && git fetch -q && gh api 'repos/{owner}/{repo}' --jq .full_name"), (0, "me/one"))
      operator("stop", "one")
      operator("start", "one")
      check("gh works after a restart of the container", run("one", "cd /workspace/one && gh api 'repos/{owner}/{repo}' --jq .full_name"), (0, "me/one"))

      access.register(projects["two"], "github_pat_one")
      access.connect(projects["two"])
      time.sleep(1)
      check("a replaced token is used without a restart", run("two", "gh api repos/me/extra --jq .full_name"), (0, "me/extra"))

      operator("delete", "one")
      check("delete removes the token", any("github_pat_one" in path.read_text() for path in access.folder.glob(f"{projects['one'].id}*")), False)
      check("the other project keeps working", run("two", "gh api repos/me/one --jq .full_name"), (0, "me/one"))
      print("GitHub proxy smoke: OK")
    except BaseException:
      subprocess.run(["docker", "logs", "--tail", "20", NAME])
      subprocess.run(["docker", "logs", "--tail", "20", FAKE])
      raise
    finally:
      subprocess.run(["docker", "rm", "--force", NAME, FAKE], capture_output=True)
      for project in app.registry.load().values():
        app.runtime.delete(project)
      subprocess.run(["docker", "network", "rm", NAME], capture_output=True)
      subprocess.run(["docker", "image", "rm", IMAGE], capture_output=True)


if __name__ == "__main__":
  main()
