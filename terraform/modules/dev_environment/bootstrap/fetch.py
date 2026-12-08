"""Download the VM source files from Object Storage with the instance principal."""
from __future__ import annotations

import sys
import time
from pathlib import Path, PurePosixPath
from typing import Any

ATTEMPTS = 60
INTERVAL_SECONDS = 60


def download(client: Any, namespace: str, bucket: str, target: Path) -> None:
  names: list[str] = []
  start = None
  while True:
    page = client.list_objects(namespace, bucket, start=start).data
    names.extend(item.name for item in page.objects)
    start = page.next_start_with
    if not start:
      break
  if not names:
    raise ValueError("The source bucket is empty.")
  for name in names:
    relative = PurePosixPath(name)
    if relative.is_absolute() or ".." in relative.parts:
      raise ValueError(f"Unsafe object name: {name}")
    path = target / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(client.get_object(namespace, bucket, name).data.content)


def main() -> None:
  import oci

  namespace, bucket, target = sys.argv[1:]
  for attempt in range(1, ATTEMPTS + 1):
    try:
      signer = oci.auth.signers.InstancePrincipalsSecurityTokenSigner()
      client = oci.object_storage.ObjectStorageClient(
        {"region": signer.region}, signer=signer, retry_strategy=oci.retry.DEFAULT_RETRY_STRATEGY,
      )
      download(client, namespace, bucket, Path(target))
      return
    except oci.exceptions.ServiceError as error:
      # New dynamic groups and policies can take a while to become effective.
      if error.status not in (401, 403, 404) or attempt == ATTEMPTS:
        raise
      print(f"Waiting for access to the source bucket ({attempt}/{ATTEMPTS}): {error.code}", file=sys.stderr, flush=True)
      time.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
  main()
