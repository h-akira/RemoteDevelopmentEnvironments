"""Open files of two projects through the real Caddy, with the container options that the VM uses.

The container has a random name and is removed at the end. Usage: python tests/viewer_smoke.py
"""
from __future__ import annotations

import secrets
import shutil
import socket
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ansible/files/host"))
sys.path.insert(0, str(ROOT / "tests"))
from dev_operator import viewer
from dev_operator.__main__ import Application, main
from dev_operator.registry import Project, ProjectError, Registry
from dev_operator.runtime import Runtime
from test_dev_operator import FakeRuntime

viewer.NAME = f"viewer-smoke-{secrets.token_hex(3)}"


class FolderRuntime(FakeRuntime):
  """Starts no development container, but leaves the folders of one."""

  def start(self, project: Project) -> None:
    super().start(project)
    storage = data / "projects" / str(project.id)
    if storage.exists():
      return
    for name, content in {
      "workspace/docs/slides.html": "<title>slides</title><script>1</script>",
      "workspace/docs/図 1.md": f"# {project.name}\n\n```mermaid\ngraph LR; A-->B\n```\n",
      "workspace/index.html": "index", "workspace/main.py": "print(1)",
      "workspace/.env": "SECRET", "workspace/.git/config": "SECRET", "workspace/.git/README.md": "SECRET",
      "claude/.credentials.json": "SECRET", "codex/auth.json": "SECRET",
    }.items():
      path = storage / name
      path.parent.mkdir(parents=True, exist_ok=True)
      path.write_text(content)


def request(path: str, method: str = "GET") -> tuple[int, str, str]:
  try:
    with urllib.request.urlopen(urllib.request.Request(origin + path, method=method), timeout=5) as answer:
      return answer.status, answer.read().decode(), answer.headers.get("Content-Security-Policy", "")
  except urllib.error.HTTPError as error:
    return error.code, error.read().decode(), error.headers.get("Content-Security-Policy", "")


def operate(*args: str) -> None:
  assert main(args, app) == 0
  for _ in range(50):
    try:
      request("/")
      return
    except OSError:
      time.sleep(0.1)
  raise AssertionError("Caddy does not answer")


(ROOT / "tmp").mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as folder, socket.socket() as free:
  data = Path(folder)
  data.chmod(0o755)
  config = data / "viewer"
  shutil.copytree(ROOT / "ansible/files/viewer", config)
  free.bind(("127.0.0.1", 0))
  port = free.getsockname()[1]
  free.close()
  origin = f"http://127.0.0.1:{port}"
  app = Application(Registry(data), FolderRuntime(), lambda: None, viewer=viewer.Viewer(data, config, port))
  try:
    operate("create", "one")
    operate("create", "two")
    listing = request("/")[1]
    assert "one/" in listing and "two/" in listing

    status, body, policy = request("/one/docs/slides.html")
    assert status == 200 and "<title>slides" in body and "sandbox allow-scripts" in policy, (status, policy)
    status, body, policy = request("/two/docs/%E5%9B%B3%201.md")
    assert status == 200 and "<h1" in body and "two</h1>" in body and "language-mermaid" in body and policy, body
    assert request("/two/docs/%E5%9B%B3%201.md?raw=1")[1].startswith("# two")
    assert request("/_viewer/markdown.js")[0] == request("/_viewer/style.css")[0] == 200
    assert request("/one/main.py")[1] == "print(1)"
    listing = request("/one/")[1]
    assert "main.py" in listing and ".env" not in listing and ".git" not in listing

    for path in ("/one/.env", "/one/.git/config", "/one/.git/README.md", "/one/../claude/.credentials.json", "/claude/"):
      status, body, _ = request(path)
      assert status == 404 and "SECRET" not in body, (path, status)
    assert request("/one/new.txt", "PUT")[0] in (404, 405)

    # Nothing but the workspaces is in the container, whatever Caddy is asked for.
    shown = Runtime.docker("exec", viewer.NAME, "ls", "-A", "/srv")
    assert shown == "one\ntwo\n", shown
    mounts = Runtime.docker("exec", viewer.NAME, "cat", "/proc/mounts")
    assert "claude" not in mounts and "codex" not in mounts, mounts
    try:
      Runtime.docker("exec", viewer.NAME, "touch", "/srv/one/new.txt")
      raise AssertionError("the workspace is writable")
    except ProjectError:
      pass

    main(["stop", "one"], app)
    assert request("/one/main.py")[0] == 200
    operate("delete", "one")
    assert request("/one/main.py")[0] == 404 and request("/two/main.py")[0] == 200
    assert "one/" not in request("/")[1]
  finally:
    app.viewer.remove()
print("viewer: OK")
