# 環境を作る

手元の PC で Makefile を使い、OCI Resource Manager に開発環境を作ります。必要なのは OCI CLI、`make`、Python 3 と、対象の OCI リソースを作成する権限です。

## 1. OCI にログインして設定を用意する

手元のターミナルで OCI CLI のセッション認証を行い、ブラウザでログインします。 [OCI CLI のセッション認証](https://docs.oracle.com/en-us/iaas/Content/API/SDKDocs/clitoken.htm)

```sh
oci session authenticate --profile-name common-dev
```

リポジトリ直下の `oci.example.json` を `oci.local.json` にコピーし、自分の環境の値を設定します。

- OCI のリージョンと、スタックを置く既存の親コンパートメントの OCID を指定します。
- `stateful` に、可用性ドメイン、共有ボリュームの容量、バックアップの保持日数を設定します。
- `stateless` に、自宅の公開 IPv4 の `/32`、SSH 公開鍵ファイル、VM のイメージとシェイプを設定します。新規の空ボリュームを使う初回に限り `initialize_data_volume` を `true` にします。

## 2. 永続データの基盤を作る

リポジトリ直下で Plan を実行します。

```sh
make stateful-plan
```

子コンパートメント、共有ボリューム 1 個、バックアップ設定が作られる計画であることを確認し、適用します。

```sh
make stateful-apply
```

## 3. VM を作る

```sh
make plan
```

VM が 1 台であること、SSH の許可元が自宅の `/32` であること、共有ボリュームが接続されることを計画で確認し、適用します。

```sh
make apply
```

表示された `public_ipv4` を使って [初回の SSH 接続](02_ssh_connection.md)へ進みます。接続先をもう一度表示するには `make outputs` を実行します。新規ボリュームの初期化が完了したら、次の Plan を実行する前に `initialize_data_volume` を `false` に戻します。

Plan はローカルの Terraform 構成と入力を Resource Manager に送り、結果をターミナルに表示します。Apply は直近で成功した計画を使います。構成や入力を変更した場合は Plan からやり直します。VM の作り直しには VM 側の `make plan` と `make apply` を使います。
