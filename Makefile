.PHONY: sync stateful-plan stateful-apply plan apply destroy outputs github-token github-list

PYTHON ?= python3
SOURCE_BUCKET ?= bucket-rde-source
SSH_HOST ?= oci-dev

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

# The form of GitHub cannot take the repositories from the URL, so a person selects them. It ignores
# expires_in=366 and falls back to 30 days, although its documentation allows 366.
TOKEN_FORM = https://github.com/settings/personal-access-tokens/new?name=rde-$(PROJECT)-$(shell date +%y%m%d)&expires_in=365&contents=write&pull_requests=write

# Register the GitHub token of a project. The token goes from the keyboard to the VM over SSH.
github-token:
	@test -n "$(PROJECT)" || { echo "make github-token PROJECT=<プロジェクト名> と指定してください。" >&2; exit 1; }
	@echo "登録済みの PAT:"
	@ssh $(SSH_HOST) dev-operator github-list $(PROJECT)
	@echo "ブラウザで PAT の発行ページを開きます。Only select repositories でリポジトリを選び、Generate token を押してください。"
	@$(PYTHON) -m webbrowser "$(TOKEN_FORM)" > /dev/null
	@ssh -t $(SSH_HOST) dev-operator github-token $(PROJECT)

github-list:
	@ssh $(SSH_HOST) dev-operator github-list
