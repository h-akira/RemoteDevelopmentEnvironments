import base64
import contextlib
import io
import json
import stat
import sys
import tempfile
import unittest
import urllib.error
from email.message import Message
from pathlib import Path
from unittest.mock import patch

HOST = Path(__file__).resolve().parents[1] / "ansible" / "files" / "host"
sys.path.insert(0, str(HOST))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dev_operator.__main__ import Application, main
from dev_operator.github import Access, GitHub, query
from dev_operator.registry import Project, ProjectError, Registry
from test_dev_operator import FakeRuntime

FIRST = Project("first", id="0123456789ab", ssh_port=22001)
SECOND = Project("second", id="ba9876543210", ssh_port=22002)


class Response(io.BytesIO):
  def __init__(self, repositories: list[str], headers: dict[str, str]) -> None:
    super().__init__(json.dumps([{"full_name": name} for name in repositories]).encode())
    self.headers = headers


class QueryTests(unittest.TestCase):
  def test_follows_pages_and_reads_the_expiration(self) -> None:
    expiration = {"GitHub-Authentication-Token-Expiration": "2027-12-27 00:00:00 UTC"}
    pages = [Response(["me/b"], {**expiration, "Link": '<https://api.github.com/page2>; rel="next", <https://api.github.com/page2>; rel="last"'}), Response(["me/a"], expiration)]
    with patch("dev_operator.github.urllib.request.urlopen", side_effect=pages) as urlopen:
      self.assertEqual(query("t"), Access(["me/a", "me/b"], "2027-12-27 00:00:00 UTC"))
    first, second = (call.args[0] for call in urlopen.call_args_list)
    self.assertIn("visibility=private", first.full_url)
    self.assertEqual(second.full_url, "https://api.github.com/page2")
    self.assertEqual(second.get_header("Authorization"), "Bearer t")

  def test_tells_a_refused_token_from_other_failures(self) -> None:
    def failure(code: int) -> urllib.error.HTTPError:
      return urllib.error.HTTPError("https://api.github.com", code, "", Message(), None)

    with patch("dev_operator.github.urllib.request.urlopen", side_effect=failure(401)):
      self.assertIsNone(query("t"))
    for error in (failure(503), OSError("offline")):
      with self.subTest(error=error), patch("dev_operator.github.urllib.request.urlopen", side_effect=error), self.assertRaises(ProjectError):
        query("t")


class GitHubTests(unittest.TestCase):
  def setUp(self) -> None:
    temporary = tempfile.TemporaryDirectory()
    self.addCleanup(temporary.cleanup)
    self.github = GitHub(Path(temporary.name))
    self.commands: list[tuple[str, ...]] = []
    self.subnets = {"common-dev-0123456789ab": "172.20.0.0/16\n", "common-dev-ba9876543210": "172.21.0.0/16\n"}
    self.attached: set[str] = set()
    patcher = patch("dev_operator.github.Runtime.docker", side_effect=self.docker)
    patcher.start()
    self.addCleanup(patcher.stop)

  def docker(self, *args: str, absent_ok: bool = False) -> str | None:
    self.commands.append(args)
    if args[:2] == ("network", "inspect"):
      return self.subnets.get(args[-1])
    if args[:2] == ("container", "inspect"):
      return json.dumps({name: {} for name in self.attached})
    if args[:2] == ("network", "connect"):
      self.attached.add(args[-2])
    if args[:2] == ("network", "disconnect"):
      self.attached.remove(args[-2])
    return ""

  def read(self, name: str) -> str:
    return (self.github.folder / name).read_text()

  def test_each_subnet_gets_the_token_of_its_own_project(self) -> None:
    self.github.register(FIRST, "one")
    self.github.register(SECOND, "two")
    self.github.apply()
    self.assertEqual(self.read("bearer.conf"), '172.20.0.0/16 "Bearer one";\n172.21.0.0/16 "Bearer two";\n')
    encoded = [base64.b64encode(f"x-access-token:{token}".encode()).decode() for token in ("one", "two")]
    self.assertEqual(self.read("basic.conf"), f'172.20.0.0/16 "Basic {encoded[0]}";\n172.21.0.0/16 "Basic {encoded[1]}";\n')
    self.assertEqual(stat.S_IMODE(self.github.folder.stat().st_mode), 0o700)
    for path in self.github.folder.iterdir():
      self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600, path.name)
    self.assertFalse([argument for args in self.commands for argument in args if "one" in argument])

  def test_a_project_without_a_network_gets_no_entry(self) -> None:
    self.subnets.clear()
    self.github.register(FIRST, "one")
    self.github.apply()
    self.assertEqual(self.read("bearer.conf"), "")

  def test_connect_reloads_before_joining_and_sets_git_only_with_a_token(self) -> None:
    self.github.connect(FIRST)
    kinds = [args[:2] for args in self.commands]
    self.assertLess(kinds.index(("exec", "common-dev-github-proxy")), kinds.index(("network", "connect")))
    self.assertNotIn(("exec", "--user"), kinds)
    self.github.register(FIRST, "one")
    self.github.connect(FIRST)
    kinds = [args[:2] for args in self.commands]
    self.assertEqual(kinds.count(("network", "connect")), 1)
    self.assertIn(("exec", "--user"), kinds)

  def test_forget_removes_the_token_and_leaves_the_network(self) -> None:
    self.github.register(FIRST, "one")
    self.github.connect(FIRST)
    self.github.forget(FIRST)
    self.assertIsNone(self.github.token(FIRST))
    self.assertEqual((self.read("basic.conf"), self.read("bearer.conf"), self.attached), ("", "", set()))
    self.github.forget(FIRST)


class FakeGitHub(GitHub):
  def __init__(self, root: Path) -> None:
    super().__init__(root)
    self.calls: list[tuple[str, str]] = []
    self.fail = False

  def connect(self, project: Project) -> None:
    self.calls.append(("connect", project.name))
    if self.fail:
      raise ProjectError("試験用の接続エラー")

  def forget(self, project: Project) -> None:
    self.calls.append(("forget", project.name))
    if self.fail:
      raise ProjectError("試験用の接続エラー")


class ApplicationGitHubTests(unittest.TestCase):
  def setUp(self) -> None:
    temporary = tempfile.TemporaryDirectory()
    self.addCleanup(temporary.cleanup)
    root = Path(temporary.name)
    self.runtime = FakeRuntime()
    self.github = FakeGitHub(root)
    self.app = Application(Registry(root), self.runtime, lambda: None, github=self.github)
    self.assertEqual(self.invoke("create", "demo")[0], 0)
    self.github.calls.clear()

  def invoke(self, *args: str) -> tuple[int, str, str]:
    with contextlib.redirect_stdout(io.StringIO()) as output, contextlib.redirect_stderr(io.StringIO()) as errors:
      result = main(args, self.app)
    return result, output.getvalue(), errors.getvalue()

  def register(self, token: str, access: Access | None, answer: str = "y") -> tuple[int, str, str]:
    with patch("dev_operator.__main__.getpass.getpass", return_value=token), patch("dev_operator.__main__.query", return_value=access), patch("builtins.input", return_value=answer) as self.question:
      return self.invoke("github-token", "demo")

  def stored(self) -> str | None:
    return self.github.token(self.app.registry.load()["demo"])

  def test_project_commands_keep_the_proxy_connected(self) -> None:
    for command in ("start", "recreate", "stop", "delete"):
      self.assertEqual(self.invoke(command, "demo")[0], 0)
    self.assertEqual([name for name, _ in self.github.calls], ["connect", "connect", "forget"])

  def test_a_proxy_failure_warns_but_starts_the_project(self) -> None:
    self.github.fail = True
    result, _, errors = self.invoke("start", "demo")
    self.assertEqual(result, 0)
    self.assertIn("試験用の接続エラー", errors)

  def test_delete_stops_when_the_token_could_not_be_removed(self) -> None:
    self.github.fail = True
    self.assertEqual(self.invoke("delete", "demo")[0], 1)
    self.assertFalse(self.app.registry.load()["demo"].deleted)

  def test_registering_shows_the_repositories_and_needs_a_yes(self) -> None:
    access = Access(["me/one", "me/two"], "2027-12-27 00:00:00 UTC")
    result, output, _ = self.register("github_pat_A1", access, answer="")
    self.assertEqual((result, self.stored()), (0, None))
    for text in ("me/one", "me/two", "2027-12-27"):
      self.assertIn(text, output)
    result, output, _ = self.register(" github_pat_A1\n", access)
    self.assertEqual((result, self.stored()), (0, "github_pat_A1"))
    self.assertEqual(self.github.calls, [("connect", "demo")])
    self.assertNotIn("github_pat_A1", output)
    self.assertNotIn("personal-access-tokens", output)

  def test_the_received_length_and_ending_appear_before_asking_github(self) -> None:
    for token, expected in (("github_pat_ABCDEFG", "18 文字、末尾は DEFG"), ("", "0 文字")):
      with self.subTest(token=token), patch("dev_operator.__main__.getpass.getpass", return_value=token), patch("dev_operator.__main__.query", side_effect=ProjectError("offline")):
        result, output, _ = self.invoke("github-token", "demo")
        self.assertEqual(result, 1)
        self.assertIn(expected, output)
        self.assertNotIn("github_pat_ABCDEFG", output)

  def test_replacing_keeps_the_old_token_until_a_yes(self) -> None:
    access = Access(["me/one"], "")
    self.register("github_pat_old", access)
    for token, reached, answer in (
      ("github_pat_new", access, "n"), ("github_pat_new", None, "y"), ("github_pat_new", Access([], ""), "y"), ("ghp_classic", access, "y"),
      ('github_pat_x"; 0.0.0.0/0 "y', access, "y"),
    ):
      with self.subTest(token=token, answer=answer):
        self.register(token, reached, answer)
        self.assertEqual(self.stored(), "github_pat_old")
    result, output, _ = self.register("github_pat_new", access)
    self.assertEqual((result, self.stored()), (0, "github_pat_new"))
    self.assertIn("置き換え", self.question.call_args.args[0])
    self.assertIn("https://github.com/settings/personal-access-tokens", output)

  def test_interrupting_changes_nothing(self) -> None:
    for error in (KeyboardInterrupt, EOFError):
      with self.subTest(error=error), patch("dev_operator.__main__.getpass.getpass", side_effect=error):
        self.assertEqual(self.invoke("github-token", "demo")[0], 1)
        self.assertIsNone(self.stored())

  def test_a_stopped_project_is_connected_when_it_starts(self) -> None:
    self.invoke("stop", "demo")
    self.register("github_pat_A1", Access(["me/one"], ""))
    self.assertEqual(self.github.calls, [])

  def test_list_shows_every_state_and_never_the_token(self) -> None:
    self.register("github_pat_A1", Access(["me/one"], ""))
    for reached, expected in ((Access(["me/one"], "2027-12-27"), ("demo: 有効", "2027-12-27", "me/one")), (None, ("demo: 無効",)), (ProjectError("offline"), ("demo: 確認できません",))):
      with self.subTest(expected=expected), patch("dev_operator.__main__.query", side_effect=[reached]):
        self.invoke("create", "other")
        result, output, _ = self.invoke("github-list")
        self.assertEqual(result, 0)
        for text in (*expected, "other: 未登録"):
          self.assertIn(text, output)
        self.assertNotIn("github_pat_A1", output)
    self.assertEqual(self.invoke("github-list", "other")[1], "other: 未登録\n")
    self.assertEqual(self.invoke("github-list", "missing")[0], 1)


if __name__ == "__main__":
  unittest.main()
