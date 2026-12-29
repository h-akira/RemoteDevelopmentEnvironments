.PHONY: sync stateful-plan stateful-apply plan apply destroy outputs github-token github-list viewer tunnel

PYTHON ?= python3
SOURCE_BUCKET ?= bucket-rde-source
SSH_HOST ?= oci-dev

# Stop unless ~/.ssh/config has an entry for the host: $(call require_ssh,<host>,<user>,<guide>).
# `ssh -G` prints the settings without connecting. Without an entry the user is the one of this PC.
# The address is not checked, because it differs between home and outside.
require_ssh = ssh -G "$(1)" | grep -qx "user $(2)" || { echo "~/.ssh/config に Host $(1) の設定（User $(2)）がありません。$(3) を見て追加してください。" >&2; exit 1; }
require_host = $(call require_ssh,$(SSH_HOST),dev-admin,usage/02_ssh_connection.md)

# Forward a port of this PC until Ctrl+C: $(call open_tunnel,<port>,<destination>,<host>). It fails when
# the port is in use. Both addresses of localhost are named, because ssh is content with one of them,
# and the browser could then show the other application.
open_tunnel = ssh -N -o ExitOnForwardFailure=yes -L "127.0.0.1:$(1):$(2)" -L "[::1]:$(1):$(2)" "$(3)"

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
	@$(require_host)
	@echo "登録済みの PAT:"
	@ssh $(SSH_HOST) dev-operator github-list $(PROJECT)
	@echo "ブラウザで PAT の発行ページを開きます。Only select repositories でリポジトリを選び、Generate token を押してください。"
	@$(PYTHON) -m webbrowser "$(TOKEN_FORM)" > /dev/null
	@ssh -t $(SSH_HOST) dev-operator github-token $(PROJECT)

github-list:
	@$(require_host)
	@ssh $(SSH_HOST) dev-operator github-list

# Open the files of all projects in a browser on this PC, through SSH to the Caddy on the VM.
viewer:
	@$(require_host)
	@echo "ブラウザで http://localhost:23000/ を開いてください。終わるときは Ctrl+C を押します。"
	@$(call open_tunnel,23000,127.0.0.1:23000,$(SSH_HOST))

# Open an application that runs in a development container on the same port of this PC.
tunnel:
	@test -n "$(PROJECT)" && test -n "$(PORT)" || { echo "make tunnel PROJECT=<プロジェクト名> PORT=<ポート番号> と指定してください。" >&2; exit 1; }
	@$(call require_ssh,$(PROJECT),developer,usage/03_project_management.md)
	@echo "ブラウザで http://localhost:$(PORT)/ を開いてください。終わるときは Ctrl+C を押します。"
	@$(call open_tunnel,$(PORT),localhost:$(PORT),$(PROJECT))
