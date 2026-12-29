# 外出先からスマホで使う

外出先の Android スマホから開発環境に入る手順です。Tailscale の私設ネットワーク（tailnet）を経由するので、スマホの IP が変わっても接続できます。VM の受信ポートは増やしません。

| やりたいこと | 方法 |
|---|---|
| Claude Code に指示する | Claude アプリの Remote Control を使う（tailnet は不要） |
| Codex に指示する、コマンドを打つ | Termius で開発コンテナに SSH して、tmux に入る |
| 作業中の Markdown や HTML を見る | ブラウザで `http://oci-dev:23000/` を開く |
| 作業中のファイルをスマホに保存する、書き換える | Termius の SFTP で開発コンテナの `/workspace` を開く |
| push 済みのファイルや PR の差分を見る | ブラウザか GitHub アプリで GitHub を開く（tailnet は不要） |

```mermaid
flowchart LR
  P["スマホ<br/>Tailscale・Termius・ブラウザ"] -->|"tailnet"| H["ホスト oci-dev<br/>tailscaled"]
  H -->|"ポート 22"| S["ホストの SSH"]
  H -->|"ポート 22001 など"| C["開発コンテナの SSH"]
  H -->|"ポート 23000"| V["Caddy<br/>全プロジェクトの /workspace"]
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
      "ip": ["tcp:22", "tcp:22001-22999", "tcp:23000"]
    }
  ]
}
```

`tagOwners` は、自分のアカウントでホストを `tag:dev-vm` 付きで参加させるための設定です。`grants` は、同じアカウントで参加したスマホや PC から、ホストの SSH（22）と開発コンテナの SSH（22001〜22999）、ファイルを見る Caddy（23000）にだけ接続を許可します。Caddy にはログインの画面が無いので、この許可がある端末は、全プロジェクトの `/workspace` を見られます。`tag:dev-vm` を送信元にする許可はないので、VM からスマホや PC には接続できません。 [grants の書き方](https://tailscale.com/docs/reference/syntax/grants.md) [タグ](https://tailscale.com/kb/1068/tags)

### ホストを tailnet に参加させる

いつものようにローカルの PC から `ssh oci-dev` でホストに入り、次を実行します。

```sh
sudo tailscale up --advertise-tags=tag:dev-vm --hostname=oci-dev
```

表示された URL をブラウザで開き、ポリシーを設定したアカウントでログインします。タグ付きで参加した端末は、ログインの期限が切れません。`--ssh` は付けません。付けると、tailnet からの SSH を Tailscale が引き受けて、今の鍵の認証を通らなくなります。

参加できたら、プロジェクトの SSH ポートと Caddy を tailnet に公開します。

```sh
dev-operator start --all
sudo tailscale serve status
```

`tcp://127.0.0.1:22001` のような行がプロジェクトごとに、`tcp://127.0.0.1:23000` の行が1つ表示されれば公開できています。以後は `dev-operator create` と `start` が自動で公開し、`delete` で公開をやめます。tailnet に参加していないときは何もしません。手動で起動したプロジェクト（`autostart` が `off`）は、`dev-operator start <プロジェクト名>` で公開されます。 [tailscale serve](https://tailscale.com/kb/1242/tailscale-serve)

## 2. スマホを準備する（初回だけ）

1. Google Play から **Tailscale** を入れ、同じアカウントでログインします。管理画面の「Machines」に、スマホと `oci-dev` が表示されます。
2. Google Play から **Termius** を入れます。無料の Starter プランで、SSH と SFTP を使えます。
3. Termius の「Keychain」で、新しい SSH 鍵を Ed25519 で作ります。作った鍵の公開鍵をコピーし、ローカルの PC などに送ります。 [Termius の鍵](https://docs.termius.com/keychain/ssh-keys-and-certificates)
4. PC 側のリポジトリの `ansible/files/authorized_keys` を開き、PC とスマホの公開鍵を、1行に1つずつ書きます。公開鍵の各行をコピーし、秘密鍵は Termius に保管します。

```text
<PC の OpenSSH 公開鍵1行>
<スマホの OpenSSH 公開鍵1行>
```

5. ローカルで `make sync` を実行してバケットに置き、ホストに入って `dev-operator update` を実行します。ホストの `dev-admin` と全開発コンテナが、同じ一覧を使うようになります。VM は作り直しません。稼働中の開発コンテナにも、再起動せずに届きます。鍵が空・不正・無いときは、更新が失敗し、今の鍵が残ります。VM を作り直しても、バケットの同じ一覧が使われます。

> **重大な注意：公開鍵は、ホストと全開発コンテナで共通です。コンテナごとに鍵を足す手段はありません。**
>
> - 一覧にある鍵を持つ端末は、すべてのプロジェクトのコンテナとホストに入れます。「このスマホはプロジェクト A だけ」といった絞り込みはできません。
> - 鍵を失くしたり、漏らしたりしたときの影響は、全プロジェクトに及びます。下のとおり、すぐに一覧から外してください。
> - コンテナの中の `~/.ssh/authorized_keys` に鍵を足しても、`sshd` は読まないので、入れるようになりません。AI がコンテナの中から、自分で入れる鍵を増やすこともできません。

スマホを失くしたら、Tailscale の管理画面の「Machines」でスマホを削除し、`ansible/files/authorized_keys` からスマホの公開鍵の行を消します。そのあと `make sync` と、ホストでの `dev-operator update` で反映します。反映するまで、その鍵は使えるので、先に Tailscale でスマホを外します。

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

### ブラウザでファイルを見る

スマホのブラウザで `http://oci-dev:23000/` を開きます。プロジェクトの一覧が出るので、フォルダをたどってファイルをタップします。`http://` を省くと、ブラウザが検索や `https://` にすることがあります。`oci-dev` で開けないときは、`oci-dev` の代わりに、Tailscale アプリに表示される `100.` で始まる IP アドレスを使います。

| ファイル | 表示 |
|---|---|
| Markdown | 表、チェックリスト、Mermaid の図を含めて整形する。ページの上の「原文」で元の文章を見られる |
| HTML | そのまま動く。会議のスライドのように、1つのファイルに JavaScript を書いたものも開ける |
| 画像 | そのまま表示する |
| ソースコード | 文字のまま表示する |

- 見るだけで、書き換えはできません。停止中のプロジェクトのファイルも見られます。
- `.env` や `.git` のように、`.` で始まる名前のファイルとフォルダは表示しません。
- インターネットの画像や JavaScript を読み込む HTML は、その部分が表示されません。
- ローカルの PC では、Tailscale が無くても [`make viewer`](04_development.md#作業中のファイルをブラウザで見る) で見られます。

開けないときは、上から順に確かめます。

1. スマホの Tailscale アプリのスイッチが入っているか。
2. 管理画面の [Access controls](https://console.tailscale.com/admin/acls) の `ip` に、`tcp:23000` があるか。[ポリシーの例](#アカウントと許可の設定)と見比べます。足して保存すれば、ホストでの操作は要りません。
3. ホストで次を実行し、直前に開こうとした時刻の行に `no rules matched` と出るか。出れば、2の許可が足りません。

   ```sh
   sudo journalctl -u tailscaled | grep Drop
   ```

4. ホストで `dev-operator viewer` を実行します。Caddy を作り直して tailnet に公開し、失敗したときは原因を表示します。

### ファイルを見る（SFTP）

プロジェクトのホストの「︙」メニューから「Connect via SFTP」を選び、`/workspace` を開きます。フォルダをたどって、ファイルを確かめられます。 [Termius の SFTP](https://docs.termius.com/organize-and-connect-to-hosts/managing-files-with-sftp)

### push 済みのファイルや PR の差分を見る

スマホのブラウザか GitHub アプリで、対象のリポジトリの PR を開きます。Tailscale は要りません。開発コンテナから push する準備は、[開発コンテナで GitHub を使う](05_github.md)にあります。

## 自宅からの接続は変わらない

ローカルの PC からの `ssh oci-dev` と、`ProxyJump` を使ったプロジェクトへの接続は、今までどおり使えます。PC に Tailscale を入れた場合は、`~/.ssh/config` の `Host oci-dev` の `HostName` を `oci-dev`（tailnet の名前）に変えると、自宅の外からも同じ設定で接続できます。2台目の PC を足す手順は、[別の PC を足す](02_ssh_connection.md#別の-pc-を足す)にあります。

## Tailscale を新しいバージョンにする

`dev-operator update` は、使っている接続を切らないように、入っている Tailscale を新しいバージョンにしません。新しいバージョンにするときは、ホストで次を実行します。実行中は、tailnet を通る接続（スマホからの SSH など）が一度切れます。

```sh
sudo apt-get update && sudo apt-get install --only-upgrade tailscale
```
