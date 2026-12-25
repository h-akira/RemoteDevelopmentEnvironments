import importlib.util
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

PATH = Path(__file__).resolve().parents[1] / "terraform/modules/dev_environment/bootstrap/fetch.py"
spec = importlib.util.spec_from_file_location("fetch", PATH)
fetch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch)


class FakeClient:
  """Serves objects one per page, as a paginated bucket would."""

  def __init__(self, objects):
    self.objects = objects

  def list_objects(self, namespace, bucket, start=None):
    names = [name for name in sorted(self.objects) if start is None or name >= start]
    following = names[1] if len(names) > 1 else None
    return SimpleNamespace(data=SimpleNamespace(objects=[SimpleNamespace(name=name) for name in names[:1]], next_start_with=following))

  def get_object(self, namespace, bucket, name):
    return SimpleNamespace(data=SimpleNamespace(content=self.objects[name]))


class FetchTests(unittest.TestCase):
  def setUp(self):
    folder = tempfile.TemporaryDirectory()
    self.addCleanup(folder.cleanup)
    self.target = Path(folder.name) / "new"

  def test_downloads_every_page(self):
    objects = {"ansible/files/container/.dockerignore": b"*", "ansible/files/container/Dockerfile": b"FROM x", "ansible/files/host/volume.sh": "日本語".encode()}
    fetch.download(FakeClient(objects), "namespace", "bucket", self.target)
    found = {path.relative_to(self.target).as_posix(): path.read_bytes() for path in self.target.rglob("*") if path.is_file()}
    self.assertEqual(found, objects)

  def test_rejects_paths_outside_the_target(self):
    for name in ("../evil", "/etc/evil", "host/../../evil"):
      with self.subTest(name=name), self.assertRaises(ValueError):
        fetch.download(FakeClient({name: b"x"}), "namespace", "bucket", self.target)
    self.assertFalse((self.target.parent / "evil").exists())

  def test_rejects_an_empty_bucket(self):
    with self.assertRaises(ValueError):
      fetch.download(FakeClient({}), "namespace", "bucket", self.target)


if __name__ == "__main__":
  unittest.main()
