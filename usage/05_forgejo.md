# Forgejo を使う

## 手元のブラウザで開く

手元のターミナルで、[設定済みのホスト `oci-dev`](02_ssh_connection.md) に SSH トンネルを張ります。

```sh
ssh -NT -o ExitOnForwardFailure=yes -L 127.0.0.1:9300:127.0.0.1:3000 oci-dev
```

コマンドを実行したまま、手元のブラウザで `http://localhost:9300` を開きます。初回は次の節で管理者アカウントを作り、以降はそのアカウントでログインします。手元の 9300 番が使用中と表示されたら、そのポートを使っているアプリを確認してください。トンネルを閉じるときは、起動したターミナルで `Ctrl+C` を押します。

## 初回だけ Forgejo を設定する

初期設定画面が表示されたら、データベースに SQLite3、Forgejo のベース URL に `http://localhost:9300/` を指定し、自分の管理者アカウントを作ります。リポジトリは初期設定を完了してから作成できます。 [Forgejo の初期設定](https://forgejo.org/docs/latest/admin/installation/binary/#forgejos-web-based-configuration)

## 開発コンテナからリポジトリを使う

開発コンテナでは Forgejo の内部アドレス `http://git-service:3000` を使います。手元の SSH トンネルを閉じていても接続できます。

既存リポジトリを取得する場合は、[対象コンテナへ接続](04_development.md)し、次を実行します。`OWNER` と `REPO` は、Forgejo 上の所有者名とリポジトリ名に置き換えます。

```sh
cd /workspace
git clone http://git-service:3000/OWNER/REPO.git
```

手元の PC で Git を使う場合は、SSH トンネルを開いた状態で `http://localhost:9300/OWNER/REPO.git` にアクセスします。
