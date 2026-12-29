# 外出先のスマホから使う

外出先の Android スマホから開発環境に入る手順です。先に、[Tailscale の準備](08_tailscale.md)を済ませておきます。

| やりたいこと | 方法 |
|---|---|
| Claude Code に指示する | Claude アプリの Remote Control を使う（tailnet は不要） |
| Codex に指示する、コマンドを打つ | Termius で開発コンテナに SSH して、tmux に入る |
| 作業中の Markdown や HTML を見る | ブラウザで `http://ts-oci-dev:23000/` を開く |
| 作業中のファイルをスマホに保存する、書き換える | Termius の SFTP で開発コンテナの `/workspace` を開く |
| push 済みのファイルや PR の差分を見る | ブラウザか GitHub アプリで GitHub を開く（tailnet は不要） |

## 1. スマホを準備する（初回だけ）

1. Google Play から **Tailscale** を入れ、[準備](08_tailscale.md#アカウントと許可の設定)で使ったアカウントでログインします。端末の一覧に `ts-oci-dev` が表示されます。
2. Google Play から **Termius** を入れます。無料の Starter プランで、SSH と SFTP を使えます。
3. Termius の「Keychain」で、新しい SSH 鍵を Ed25519 で作ります。作った鍵の公開鍵をコピーし、[端末の公開鍵を登録する](08_tailscale.md#端末の公開鍵を登録する)の手順で登録します。秘密鍵は Termius に保管します。 [Termius の鍵](https://docs.termius.com/keychain/ssh-keys-and-certificates)

ブラウザでファイルを見るだけなら、手順1だけで足ります。

## 2. 接続する

Tailscale アプリのスイッチを入れてから、Termius で操作します。Android では、同時に使える VPN は1つだけです。ほかの VPN を使っているときは切り替えます。

### Termius にホストを登録する

| 登録名 | Address | Port | Username | Key |
|---|---|---|---|---|
| `ts-oci-dev` | `ts-oci-dev` | 22 | `dev-admin` | 作った鍵 |
| `ts-<プロジェクト名>`（例：`ts-sample-project`） | `ts-oci-dev` | プロジェクトの SSH ポート（例：22001） | `developer` | 作った鍵 |

プロジェクトの SSH ポートは、ホストで `dev-operator list` を実行すると確認できます。`ts-oci-dev` という名前で届かないときは、Tailscale アプリに表示される `100.` で始まる IP アドレスを Address に入れます。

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

スマホのブラウザで `http://ts-oci-dev:23000/` を開きます。プロジェクトの一覧が出るので、フォルダをたどってファイルをタップします。`http://` を省くと、ブラウザが検索や `https://` にすることがあります。`ts-oci-dev` で開けないときは、代わりに、Tailscale アプリに表示される `100.` で始まる IP アドレスを使います。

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

開けないときは、[つながらないとき](08_tailscale.md#つながらないとき)を見ます。

### ファイルを見る（SFTP）

プロジェクトのホストの「︙」メニューから「Connect via SFTP」を選び、`/workspace` を開きます。フォルダをたどって、ファイルを確かめられます。 [Termius の SFTP](https://docs.termius.com/organize-and-connect-to-hosts/managing-files-with-sftp)

### push 済みのファイルや PR の差分を見る

スマホのブラウザか GitHub アプリで、対象のリポジトリの PR を開きます。Tailscale は要りません。開発コンテナから push する準備は、[開発コンテナで GitHub を使う](05_github.md)にあります。
