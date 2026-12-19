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
2. 管理画面の [Users](https://console.tailscale.com/admin/users) で、自分のログイン用メールアドレスを確認します。Google でログインした場合は、その Google アカウントのメールアドレスです。
3. 管理画面の [Access controls](https://console.tailscale.com/admin/acls) で **JSON editor** を開き、ポリシーを次の内容に置き換えて **Save** を押します。`you@example.com` の2か所には、手順2で確認したメールアドレスを入れます。新しい tailnet の既定のポリシーはすべての通信を許可するので、必ず置き換えてください。ほかの用途のルールがある tailnet では、置き換えずに必要な行を足します。

```json
{
  "tagOwners": {
    "tag:dev-vm": ["you@example.com"]
  },
  "grants": [
    {
      "src": ["you@example.com"],
      "dst": ["tag:dev-vm"],
      "ip": ["tcp:22", "tcp:22001-22999"]
    }
  ]
}
```

`tagOwners` は、自分のアカウントでホストを `tag:dev-vm` 付きで参加させるための設定です。`grants` は、同じアカウントで参加したスマホや PC から、ホストの SSH（22）と開発コンテナの SSH（22001〜22999）にだけ接続を許可します。`tag:dev-vm` を送信元にする許可はないので、VM からスマホや PC には接続できません。 [grants の書き方](https://tailscale.com/docs/reference/syntax/grants.md) [タグ](https://tailscale.com/kb/1068/tags)

### ホストを tailnet に参加させる

いつものようにローカルの PC から `ssh oci-dev` でホストに入り、次を実行します。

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
3. Termius の「Keychain」で、新しい SSH 鍵を Ed25519 で作ります。作った鍵の公開鍵をコピーし、ローカルの PC などに送ります。 [Termius の鍵](https://docs.termius.com/keychain/ssh-keys-and-certificates)
4. PC 側の `terraform/env/personal/stateless/terraform.tfvars.json` を開き、`ssh_public_keys` に PC とスマホの公開鍵をそれぞれ1要素として入れます。従来の `ssh_public_key` がある場合、その値を一覧に含めてから旧項目を外します。公開鍵の各行をコピーし、秘密鍵は Termius に保管します。

```json
{
  "ssh_public_keys": [
    "<PC の OpenSSH 公開鍵1行>",
    "<スマホの OpenSSH 公開鍵1行>"
  ]
}
```

これは公開鍵の設定だけを抜き出した例です。VM の初期設定で、一覧はホストの `dev-admin` と全開発コンテナの認証に使われます。VM を作り直しても同じ一覧が使われます。既存 VM に対しては `make plan` で置き換えの有無を確認し、置き換える場合は [VM の操作手順](06_vm_operation.md#vm-を削除置き換えする)に従ってください。

> **重大な注意：公開鍵は、ホストと全開発コンテナで共通です。コンテナごとに鍵を足す手段はありません。**
>
> - 一覧にある鍵を持つ端末は、すべてのプロジェクトのコンテナとホストに入れます。「このスマホはプロジェクト A だけ」といった絞り込みはできません。
> - 鍵を失くしたり、漏らしたりしたときの影響は、全プロジェクトに及びます。下のとおり、すぐに一覧から外してください。
> - コンテナの中の `~/.ssh/authorized_keys` に鍵を足しても、`sshd` は読まないので、入れるようになりません。AI がコンテナの中から、自分で入れる鍵を増やすこともできません。

スマホを失くしたら、Tailscale の管理画面の「Machines」でスマホを削除し、Terraform の一覧からスマホの公開鍵を外します。稼働中の VM でも `dev-admin` の `~/.ssh/authorized_keys` と `/etc/common-dev/authorized_keys` の両方から該当行を除いてください。後者はコンテナが参照しているため、管理者はファイルの内容を同じファイルに書き直し、稼働中のコンテナにも反映されたことを確認します。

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

ローカルの PC からの `ssh oci-dev` と、`ProxyJump` を使ったプロジェクトへの接続は、今までどおり使えます。PC に Tailscale を入れた場合は、`~/.ssh/config` の `Host oci-dev` の `HostName` を `oci-dev`（tailnet の名前）に変えると、自宅の外からも同じ設定で接続できます。

## Tailscale を新しいバージョンにする

`dev-operator update` は、使っている接続を切らないように、入っている Tailscale を新しいバージョンにしません。新しいバージョンにするときは、ホストで次を実行します。実行中は、tailnet を通る接続（スマホからの SSH など）が一度切れます。

```sh
sudo apt-get update && sudo apt-get install --only-upgrade tailscale
```
