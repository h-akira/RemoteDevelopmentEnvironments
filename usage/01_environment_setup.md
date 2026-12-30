# 環境を作る

ローカルの PC で Makefile を使い、OCI Resource Manager に開発環境を作ります。必要なのは OCI CLI、`make`、Python 3.10 以上と、対象の OCI リソースを作成する権限です。

## 1. OCI にログインして設定を用意する

ローカルのターミナルで OCI CLI のセッション認証を行い、ブラウザでログインします。 [OCI CLI のセッション認証](https://docs.oracle.com/en-us/iaas/Content/API/SDKDocs/clitoken.htm)

```sh
oci session authenticate --profile-name common-dev
export OCI_CLI_PROFILE=common-dev
export OCI_CLI_AUTH=security_token
```

2つの `export` は、新しいターミナルを開くたびに実行します。無いと、OCI CLI は `DEFAULT` という別のプロファイルを使います。1回だけ指定するなら、`make` の後ろに書いても同じです。このガイドの、OCI を使う `make` のすべてで使えます。

```sh
make outputs OCI_CLI_PROFILE=common-dev OCI_CLI_AUTH=security_token
```

`make` が `This CLI session has expired` と表示して止まったら、ログインの期限が切れています。もう一度ログインしてから、同じ `make` を実行します。期限は `oci session validate --profile common-dev` で確かめられます。

```sh
oci session authenticate --profile-name common-dev
```

リポジトリ内の次の場所に、それぞれ Terraform 標準の `terraform.tfvars.json` を作ります。値は自分の環境に合わせます。 [Terraform の変数ファイル](https://developer.hashicorp.com/terraform/language/values/variables#variable-definition-files)

`terraform/env/personal/stateful/terraform.tfvars.json` にはリージョンと永続基盤の設定を入れます。`tenancy_ocid` には OCI のルートコンパートメントの OCID を指定します。以下は東京リージョンでの設定例です。`availability_domain` には、次のコマンドで表示される `name` のうち、使用する可用性ドメインの名前を接頭辞から末尾まで指定します。 [可用性ドメインの一覧](https://docs.oracle.com/en-us/iaas/tools/oci-cli/latest/oci_cli_docs/cmdref/iam/availability-domain/list.html)

```sh
oci iam availability-domain list --region ap-tokyo-1 --query 'data[].name'
```

```json
{
  "region": "ap-tokyo-1",
  "tenancy_ocid": "<テナンシーのOCID>",
  "availability_domain": "<可用性ドメイン名>",
  "data_volume_size_gb": 50,
  "backup_retention_days": 7
}
```

`terraform/env/personal/stateless/terraform.tfvars.json` には VM の設定を入れます。公開鍵はここには書きません（下の `ansible/files/authorized_keys`）。以前の `ssh_public_key` や `ssh_public_keys` が残っている場合は削除します。`ssh_source_cidr` は自宅の公開 IPv4 の `/32`、`instance_image_id` はシェイプに対応する Ubuntu 24.04 の OCI プラットフォームイメージの OCID を指定します。Flex シェイプでは OCPU 数とメモリ量も指定します。新規の空ボリュームを使う初回に限り `initialize_data_volume` を `true` にします。

以下の `instance_image_id` は東京リージョンの `VM.Standard.A1.Flex` で使った Ubuntu 24.04 ARM64 イメージの例です。利用するリージョンとシェイプに対応する Ubuntu 24.04 イメージの OCID に変更できます。

```json
{
  "ssh_source_cidr": "203.0.113.42/32",
  "instance_image_id": "ocid1.image.oc1.ap-tokyo-1.aaaaaaaaerqta5e3mscyrafjgrcufb6mhlblmlufktavpa6l7eh7p25cyevq",
  "instance_shape": "VM.Standard.A1.Flex",
  "instance_ocpus": 1,
  "instance_memory_gbs": 6,
  "initialize_data_volume": false
}
```

VM 側が使うリージョンと共有ボリューム情報は、永続側から Makefile の処理で受け渡します。

接続する端末の公開鍵の一覧 `ansible/files/authorized_keys` を作ります。1行に1つの OpenSSH 形式の公開鍵（`.pub` ファイルの1行）を書きます。このファイルは Git に入れません（`.gitignore` 済み）。ホストの `dev-admin` と全開発コンテナが、同じ一覧を使います。鍵の追加と削除は、[端末の公開鍵を登録する](08_tailscale.md#端末の公開鍵を登録する)のとおり、ファイルを直して反映します。

## 2. 永続データの基盤を作る

リポジトリ直下で Plan を実行します。

```sh
make stateful-plan
```

子コンパートメント、共有ボリューム 1 個、バックアップ設定、配布用のバケット（バージョニング有効）、VM の読み取り権限（動的グループとポリシー）が作られる計画であることを確認し、適用します。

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

`make apply` は、最初に `make sync` を実行し、`ansible/` を配布用のバケットに置きます。公開鍵の一覧が無いか空なら、何もせずに止まります。新しい VM は、初回起動のときにこのバケットの内容を取得して設定します。

表示された `public_ipv4` を使って [初回の SSH 接続](02_ssh_connection.md)へ進みます。接続先をもう一度表示するには `make outputs` を実行します。ホストで初回設定が完了したら、次の Plan を実行する前に `initialize_data_volume` を `false` に戻します。

Plan はローカルの Terraform 構成と入力を Resource Manager に送り、結果をターミナルに表示します。確認した Plan は同じチェックアウトで Apply します。構成や入力を変更した場合は Plan からやり直します。VM のイメージや cloud-init の構成を変更した場合は、Plan に表示される VM の置き換えを確認します。`ansible/`（公開鍵を含む）の変更は、[VM を入れ替えずに更新](07_update_environment.md)できます。

VM を作り直す場合は、永続側の出力を引き続き使い、VM 側の `make plan` と `make apply` を実行します。Plan に VM やボリューム接続の置き換えがある場合は [VM を削除・置き換えする手順](06_vm_operation.md#vm-を削除置き換えする)に沿って、Apply 前にボリュームをアンマウントして VM を正常停止します。公開 IPv4 が変わった場合は、[ローカルの SSH 接続先](02_ssh_connection.md#ローカルの-ssh-設定に追加する)を更新します。
