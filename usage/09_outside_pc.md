# 外出先の PC から使う

MacBook などの PC で、自宅の外から開発環境に入る手順です。先に、[Tailscale の準備](08_tailscale.md)を済ませておきます。PC は、自宅でも外でも同じ設定で使えます。

## 1. Tailscale を入れる

[Homebrew](https://brew.sh/ja/) で入れます。

```sh
brew install tailscale
sudo brew services start tailscale
sudo tailscale up
```

`sudo tailscale up` が表示する URL を、ブラウザで開き、[準備](08_tailscale.md#アカウントと許可の設定)で使ったアカウントでログインします。URL は、別の端末のブラウザで開いてもかまいません。`sudo brew services start` で動かしたので、Mac を再起動しても自動でつながります。

| 操作 | コマンド |
|---|---|
| 端末の一覧を見る。`ts-oci-dev` が出れば、つながっている | `tailscale status` |
| オフにする | `sudo tailscale down` |
| もう一度オンにする | `sudo tailscale up` |

## 2. 鍵を用意して登録する

すでに SSH の鍵があれば、それを使えます。ECDSA など、種類は問いません。`<ローカルの秘密鍵ファイルのパス>` には、自分の鍵のパス（`.pub` の付かないほう）を入れます。

PC のターミナルで、公開鍵を表示します。`No such file or directory` と出たら、`ssh-keygen -t ed25519` で鍵を作ってから、もう一度実行します。

```sh
cat <ローカルの秘密鍵ファイルのパス>.pub
```

表示された1行を、[端末の公開鍵を登録する](08_tailscale.md#端末の公開鍵を登録する)の手順で登録します。`.pub` の付かないファイルは秘密鍵なので、送りません。

## 3. SSH の設定を書く

PC の `~/.ssh/config` に、次を1回だけ書きます。`IdentityFile` には、手順 2 の鍵のパスを入れます。

```sshconfig
Host ts-oci-dev
  HostName ts-oci-dev
  User dev-admin
  IdentityFile <ローカルの秘密鍵ファイルのパス>
  IdentitiesOnly yes

Host rdet-*
  User developer
  ProxyCommand ssh ts-oci-dev dev-operator connect %n
  IdentityFile <ローカルの秘密鍵ファイルのパス>
  IdentitiesOnly yes
```

プロジェクトを増やしても、この設定は直しません。自宅で使う PC に `Host oci-dev` と `Host rde-*` の設定がすでにあっても、そのまま並べて書けます。

## 4. つなぐ

```sh
ssh ts-oci-dev
```

初回は、ホスト鍵の指紋を、[初回の SSH 接続](02_ssh_connection.md#接続を確かめる)で照合したものと比べます。入れたら `exit` で抜けて、プロジェクトにも入ります。プロジェクトの指紋は、[ホストで表示できます](03_project_management.md#プロジェクトの指紋を確かめる)。

```sh
ssh rdet-sample-project
```

VS Code の Remote - SSH でも、接続先に `rdet-sample-project` と入力します。入ったあとの使い方は、[プロジェクトで開発する](04_development.md)と同じです。つながらないときは、[つながらないとき](08_tailscale.md#つながらないとき)を見ます。

## 5. ブラウザで見る

| 見たいもの | 方法 |
|---|---|
| 作業中の Markdown や HTML | ブラウザで `http://ts-oci-dev:23000/` を開く |
| 開発コンテナで動かしたアプリ | リポジトリ直下で `make tunnel PROJECT=rdet-sample-project PORT=8080` を実行し、`http://localhost:8080/` を開く |

リポジトリの無い PC では、アプリを見るときに、次を直接実行します。

```sh
ssh -N -L 8080:localhost:8080 rdet-sample-project
```

自宅で使う `make viewer` なども、`make viewer SSH_HOST=ts-oci-dev` のように `SSH_HOST` を付けると、外出先から使えます。
