.PHONY: sync stateful-plan stateful-apply plan apply destroy outputs

PYTHON ?= python3
SOURCE_BUCKET ?= bucket-rde-source

# Put the files the VM fetches into the bucket as they are. The bucket becomes a copy of them:
# objects that are no longer here are deleted (the bucket keeps earlier versions). Without the
# public keys a new VM could not be reached, so stop before touching the bucket.
sync:
	@test -s ansible/files/authorized_keys || { echo "ansible/files/authorized_keys に公開鍵がありません。" >&2; exit 1; }
	rm -rf build/bucket
	mkdir -p build/bucket
	rsync -a --exclude __pycache__ --exclude "*.pyc" --exclude .DS_Store ansible build/bucket/
	oci os object sync --bucket-name $(SOURCE_BUCKET) --src-dir build/bucket --delete

stateful-plan:
	$(PYTHON) scripts/resource_manager.py stateful-plan

stateful-apply:
	$(PYTHON) scripts/resource_manager.py stateful-apply

plan:
	$(PYTHON) scripts/resource_manager.py plan

# A new VM fetches the bucket at its first boot, so sync always comes first.
apply: sync
	$(PYTHON) scripts/resource_manager.py apply

destroy:
	$(PYTHON) scripts/resource_manager.py destroy

outputs:
	$(PYTHON) scripts/resource_manager.py outputs
