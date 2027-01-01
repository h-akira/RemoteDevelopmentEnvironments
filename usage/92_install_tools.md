# ツールを追加で入れる

[最初から使えるツール](04_development.md#最初から使えるツール)のほかに、プロジェクトによって使うツールの入れ方です。開発コンテナの OS は Ubuntu 24.04（ARM64）です。

ここで入れたツールとログインの情報は、開発コンテナを停止・再開しても残り、作り直すと消えます。

## クラウドにログインする前に

**開発コンテナで OCI や AWS にログインすると、同じ開発コンテナの AI も、そのログインで同じ操作ができます。** GitHub のトークンと違い、AI から隠すしくみはありません。

- そのプロジェクトに必要な権限だけを持つユーザーでログインします。
- この開発環境の VM がある OCI アカウントに、管理者としてログインしないでください。AI が VM や共有ボリュームを消せる状態になります。

## OCI CLI

### 入れる

開発コンテナで実行します。1分ほどかかり、ディスクを約 700 MB 使います。

```sh
python3 -m venv ~/.local/share/oci-cli
~/.local/share/oci-cli/bin/pip install oci-cli
ln -s ~/.local/share/oci-cli/bin/oci ~/.local/bin/oci
oci --version
```

新しいバージョンにするときは、`~/.local/share/oci-cli/bin/pip install --upgrade oci-cli` を実行します。

### ログインする

ログインは PC のブラウザで行い、結果は `http://localhost:8181` に戻ってきます。開発コンテナで受け取れるように、先に 8181 番を転送します。

1. ローカルの PC のリポジトリ直下で実行し、ログインが終わるまで動かしておきます。VS Code でつないでいるときは、代わりに「ポート」ビューで 8181 番を転送しても構いません。

   ```sh
   make tunnel PROJECT=rde-sample-project PORT=8181
   ```

   `http://localhost:8181/` を開くように表示されますが、ここでは開きません。

2. 開発コンテナで実行します。リージョンは、使うものに合わせます。

   ```sh
   oci session authenticate --profile-name DEFAULT --region ap-tokyo-1
   ```

3. 表示された `https://login.` で始まる URL を、PC のブラウザで開いてログインします。
4. 開発コンテナの `oci` が終わったら、手順 1 のコマンドを `Ctrl+C` で止めます。

`oci` を使うターミナルでは、先に次を実行します。

```sh
export OCI_CLI_AUTH=security_token
```

ログインは1時間で切れます。切れる前に次を実行すると延長でき、最長で 24 時間使えます。切れたあとは、もう一度ログインします。 [OCI CLI のセッション認証](https://docs.oracle.com/en-us/iaas/Content/API/SDKDocs/clitoken.htm)

```sh
oci session refresh --profile DEFAULT
```

## AWS CLI

### 入れる

開発コンテナで実行します。ディスクを約 300 MB 使います。

```sh
sudo apt update
sudo apt install unzip
cd "$(mktemp -d)"
curl -fsS https://awscli.amazonaws.com/awscli-exe-linux-aarch64.zip -o awscliv2.zip
unzip -q awscliv2.zip
./aws/install --install-dir ~/.local/share/aws-cli --bin-dir ~/.local/bin
aws --version
```

新しいバージョンにするときは、同じ手順で、`./aws/install` に `--update` を付けます。 [AWS CLI のインストール](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html)

### ログインする

アカウントによって方法が違います。 [AWS CLI の認証](https://docs.aws.amazon.com/cli/latest/userguide/cli-chap-authentication.html)から、使うものを選びます。
