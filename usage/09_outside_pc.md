# 外出先の PC から使う

MacBook などの PC で、自宅の外から開発環境に入る手順です。先に、[Tailscale の準備](08_tailscale.md)を済ませておきます。PC は、自宅でも外でも同じ設定で使えます。

## 1. Tailscale を入れる

[Homebrew](https://brew.sh/ja/) で、次のどちらかを入れます。両方は入れません。

| | 画面のあるアプリ | コマンドだけ |
|---|---|---|
| 向いている人 | ふつうはこちら。Tailscale の公式の推奨 | 画面を使わず、ターミナルだけで済ませたい人 |
| オン・オフ | メニューバーのスイッチ | `sudo tailscale up` / `sudo tailscale down` |
| 端末の一覧 | メニューバー | `sudo tailscale status` |

どちらでも、[準備](08_tailscale.md#アカウントと許可の設定)で使ったアカウントでログインします。端末の一覧に `ts-oci-dev` が出れば、つながっています。 [Mac 版の違い](https://tailscale.com/kb/1065/macos-variants)

### 画面のあるアプリ

```sh
brew install --cask tailscale-app
```

「アプリケーション」から Tailscale を開き、画面に従って許可し、ログインします。

### コマンドだけ

```sh
brew install --formula tailscale
sudo brew services start tailscale
sudo tailscale up
```

`sudo tailscale up` が表示する URL を、ブラウザで開いてログインします。URL は、別の端末のブラウザで開いてもかまいません。`sudo brew services start` で動かしたので、Mac を再起動しても自動でつながります。

## 2. 鍵を用意して登録する

PC のターミナルで、公開鍵を表示します。`No such file or directory` と出たら、`ssh-keygen -t ed25519` で鍵を作ってから、もう一度実行します。

```sh
cat ~/.ssh/id_ed25519.pub
```

表示された1行を、[端末の公開鍵を登録する](08_tailscale.md#端末の公開鍵を登録する)の手順で登録します。`.pub` の付かない `id_ed25519` は秘密鍵なので、送りません。

## 3. SSH の設定を書く

PC の `~/.ssh/config` に、ホストとプロジェクトの設定を書きます。

```sshconfig
Host ts-oci-dev
  HostName ts-oci-dev
  User dev-admin
  IdentityFile ~/.ssh/id_ed25519
  IdentitiesOnly yes

Host ts-sample-project
  HostName 127.0.0.1
  Port 22001
  User developer
  ProxyJump ts-oci-dev
  HostKeyAlias common-dev-<ID>
  IdentityFile ~/.ssh/id_ed25519
  IdentitiesOnly yes
```

`Port` と `<ID>` には、ホストで `dev-operator list` を実行したときの、SSH ポートと ID を入れます。プロジェクトごとに、`Host ts-<プロジェクト名>` の項目を足します。自宅で使う PC に `Host oci-dev` の設定がすでにあっても、そのまま並べて書けます。

## 4. つなぐ

```sh
ssh ts-oci-dev
```

初回は、ホスト鍵の指紋を、[初回の SSH 接続](02_ssh_connection.md#接続を確かめる)で照合したものと比べます。入れたら `exit` で抜けて、プロジェクトにも入ります。プロジェクトの指紋は、[ホストで表示できます](#プロジェクトの指紋を確かめる)。

```sh
ssh ts-sample-project
```

VS Code の Remote - SSH でも、接続先に `ts-sample-project` を選びます。入ったあとの使い方は、[プロジェクトで開発する](04_development.md)と同じです。つながらないときは、[つながらないとき](08_tailscale.md#つながらないとき)を見ます。

### プロジェクトの指紋を確かめる

ホストで実行します。`<ID>` は `dev-operator list` の ID 列の値です。

```sh
sudo ssh-keygen -lf /srv/dev-data/ssh-host-keys/<ID>/ssh_host_ed25519_key.pub
```

## 5. ブラウザで見る

| 見たいもの | 方法 |
|---|---|
| 作業中の Markdown や HTML | ブラウザで `http://ts-oci-dev:23000/` を開く |
| 開発コンテナで動かしたアプリ | リポジトリ直下で `make tunnel PROJECT=ts-sample-project PORT=8080` を実行し、`http://localhost:8080/` を開く |

リポジトリの無い PC では、アプリを見るときに、次を直接実行します。

```sh
ssh -N -L 8080:localhost:8080 ts-sample-project
```

自宅で使う `make viewer` なども、`make viewer SSH_HOST=ts-oci-dev` のように `SSH_HOST` を付けると、外出先から使えます。
