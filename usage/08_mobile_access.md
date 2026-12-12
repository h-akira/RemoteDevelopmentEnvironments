# 外出先からスマホで使う

外出先の Android スマホから開発環境に入る手順です。Tailscale の私設ネットワーク（tailnet）を経由するので、スマホの IP が変わっても接続できます。VM の受信ポートは増やしません。

| やりたいこと | 方法 |
|---|---|
| Claude Code に指示する | Claude アプリの Remote Control を使う（tailnet は不要） |
| Codex に指示する、コマンドを打つ | Termius で開発コンテナに SSH して、tmux に入る |
| 作業中のファイルを見る | Termius の SFTP で開発コンテナの `/workspace` を開く |

```mermaid
flowchart LR
  P["スマホ<br/>Tailscale・Termius"] -->|"tailnet"| H["ホスト oci-dev<br/>tailscaled"]
  H -->|"ポート 22"| S["ホストの SSH"]
  H -->|"ポート 22001 など"| C["開発コンテナの SSH"]
```

## 1. Tailscale を準備する（初回だけ）

### アカウントと許可の設定

1. [Tailscale](https://tailscale.com/) に、Google や GitHub などのアカウントでサインアップします。個人の非商用の利用なら無料です。
2. 管理画面の「Access controls」で、ポリシーを次の内容に置き換えます。`you@example.com` は、自分のログインアカウントのメールアドレスに置き換えます。新しい tailnet の既定のポリシーはすべての通信を許可するので、必ず置き換えてください。

```jsonc
{
  "groups": {
    "group:dev": ["you@example.com"]
  },
  "tagOwners": {
    "tag:dev-vm": ["group:dev"]
  },
  "grants": [
    {
      // Your devices may reach the VM's host SSH and the development containers' SSH only.
      "src": ["group:dev"],
      "dst": ["tag:dev-vm"],
      "ip": ["tcp:22", "tcp:22001-22999"]
    }
  ],
  "tests": [
    {
      "src": "you@example.com",
      "accept": ["tag:dev-vm:22", "tag:dev-vm:22001"],
      "deny": ["tag:dev-vm:80"]
    }
  ]
}
```

`tag:dev-vm` を送信元にする許可はないので、VM からスマホや PC には接続できません。 [grants の書き方](https://tailscale.com/docs/reference/syntax/grants.md) [タグ](https://tailscale.com/kb/1068/tags)

### ホストを tailnet に参加させる

いつものように手元の PC から `ssh oci-dev` でホストに入り、次を実行します。

```sh
sudo tailscale up --advertise-tags=tag:dev-vm --hostname=oci-dev
```

表示された URL をブラウザで開き、ポリシーを設定したアカウントでログインします。タグ付きで参加した端末は、ログインの期限が切れません。`--ssh` は付けません。付けると、tailnet からの SSH を Tailscale が引き受けて、今の鍵の認証を通らなくなります。

参加できたら、起動中のプロジェクトの SSH ポートを tailnet に公開します。

```sh
dev-operator start --all
sudo tailscale serve status
```

`tcp://127.0.0.1:22001` のような行が、プロジェクトごとに表示されれば公開できています。以後は `dev-operator create` と `start` が自動で公開し、`delete` で公開をやめます。tailnet に参加していないときは何もしません。手動で起動したプロジェクト（`autostart` が `off`）は、`dev-operator start <プロジェクト名>` で公開されます。 [tailscale serve](https://tailscale.com/kb/1242/tailscale-serve)

## 2. スマホを準備する（初回だけ）

1. Google Play から **Tailscale** を入れ、同じアカウントでログインします。管理画面の「Machines」に、スマホと `oci-dev` が表示されます。
2. Google Play から **Termius** を入れます。無料の Starter プランで、SSH と SFTP を使えます。
3. Termius の「Keychain」で、新しい SSH 鍵を Ed25519 で作ります。作った鍵の公開鍵をコピーし、手元の PC などに送ります。 [Termius の鍵](https://docs.termius.com/keychain/ssh-keys-and-certificates)
4. 手元の PC から `ssh oci-dev` でホストに入り、スマホの公開鍵を2か所に追記します。`<公開鍵>` は、コピーした `ssh-ed25519 ...` の1行です。

```sh
# For the host (dev-admin)
echo '<公開鍵>' >> ~/.ssh/authorized_keys
# For every development container. Append in place: the file is bind-mounted into the containers.
echo '<公開鍵>' | sudo tee -a /etc/common-dev/authorized_keys
```

`/etc/common-dev/authorized_keys` は、エディタで保存し直すと、起動中のコンテナに反映されないことがあります。上のように追記してください。VM を作り直すと、この2か所の追記は消えます。そのときは、もう一度追記してください。

スマホを失くしたら、Tailscale の管理画面の「Machines」でスマホを削除します。すぐに tailnet から外れます。あわせて、上の2か所からスマホの公開鍵の行を消します。

## 3. 接続する

Tailscale アプリのスイッチを入れてから、Termius で操作します。Android では、同時に使える VPN は1つだけです。ほかの VPN を使っているときは切り替えます。

### Termius にホストを登録する

| 登録名 | Address | Port | Username | Key |
|---|---|---|---|---|
| `oci-dev` | `oci-dev` | 22 | `dev-admin` | 作った鍵 |
| プロジェクト名（例：`sample-project`） | `oci-dev` | プロジェクトの SSH ポート（例：22001） | `developer` | 作った鍵 |

プロジェクトの SSH ポートは、ホストで `dev-operator list` を実行すると確認できます。`oci-dev` という名前で届かないときは、Tailscale アプリに表示される `100.` で始まる IP アドレスを Address に入れます。

初回の接続では、ホスト鍵の指紋の確認が出ます。正しい指紋は、ホストで次を実行すると表示されます。`<ID>` は `dev-operator list` の ID 列の値です。ホスト自身（ポート 22）の指紋は、[初回の SSH 接続](02_ssh_connection.md)で照合したものと同じです。

```sh
sudo ssh-keygen -lf /srv/dev-data/ssh-host-keys/<ID>/ssh_host_ed25519_key.pub
```

### コマンドを打つ（Codex など）

プロジェクトのホストをタップして接続し、tmux に入ります。

```sh
tmux new -A -s main
cd /workspace
codex
```

接続が切れても、tmux の中の Codex は動き続けます。もう一度接続して `tmux new -A -s main` を実行すると、続きから操作できます。

### ファイルを見る（SFTP）

プロジェクトのホストの「︙」メニューから「Connect via SFTP」を選び、`/workspace` を開きます。フォルダをたどって、ファイルを確かめられます。 [Termius の SFTP](https://docs.termius.com/organize-and-connect-to-hosts/managing-files-with-sftp)

push 済みのファイルや PR の差分は、Forgejo を導入したあと、スマホのブラウザで見る予定です。

## 自宅からの接続は変わらない

手元の PC からの `ssh oci-dev` と、`ProxyJump` を使ったプロジェクトへの接続は、今までどおり使えます。PC に Tailscale を入れた場合は、`~/.ssh/config` の `Host oci-dev` の `HostName` を `oci-dev`（tailnet の名前）に変えると、自宅の外からも同じ設定で接続できます。

## Tailscale を新しい版にする

`dev-operator update` は、使っている接続を切らないように、入っている Tailscale を新しい版にしません。新しい版にするときは、ホストで次を実行します。実行中は、tailnet を通る接続（スマホからの SSH など）が一度切れます。

```sh
sudo apt-get update && sudo apt-get install --only-upgrade tailscale
```
