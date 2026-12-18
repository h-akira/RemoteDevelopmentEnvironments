# 02. Terraform 設計

OCI Resource Manager に、データを保持する `stateful` と開発環境を作り直せる `stateless` の 2 スタックを置く。それぞれが独立した Terraform の状態を持つ。 [Resource Manager と Terraform](https://docs.oracle.com/en-us/iaas/Content/ResourceManager/Concepts/resource-manager-and-terraform.htm)

## OCI 上の配置

```text
テナンシーのルートコンパートメント
├── stack-rde-stateful
├── stack-rde-stateless
├── dynamic-group-rde-vm（stateful が管理。子コンパートメント内の VM が対象）
└── compartment-rde-main（persistent_foundation が管理）
    ├── 共有データボリュームとバックアップ設定（stateful が管理）
    ├── 配布用バケットと VM の読み取りポリシー（stateful が管理）
    ├── バケット内の host/ と container/ のファイル（stateless が管理）
    └── VM、ネットワーク、ボリュームの接続（stateless が管理）
```

`persistent_foundation` は `tenancy_ocid` を親として `compartment-rde-main` を管理し、その中に共有ボリュームとバックアップ設定を置く。子の OCID を `compartment_ocid` として出力し、`dev_environment` は VM とネットワークをその子に配置する。子コンパートメントと共有データボリュームには `prevent_destroy` を設定する。 [OCI のコンパートメント](https://docs.oracle.com/en-us/iaas/tools/terraform-provider-oci/latest/docs/r/identity_compartment.html) [Terraform のライフサイクル設定](https://developer.hashicorp.com/terraform/language/meta-arguments/lifecycle#prevent_destroy)

OCI リソース名は `<リソースタイプ>-rde-<識別子>` とする。例として VM は `vm-rde-main`、VCN は `vcn-rde-main`、公開サブネットのルート表は `rt-rde-public`、共有ボリュームは `volume-rde-data` を使う。

## ルートと子モジュール

```text
terraform/
├── env/
│   └── personal/
│       ├── stateful/              # persistent_foundation を呼ぶ
│       └── stateless/             # dev_environment を呼ぶ
└── modules/
    ├── persistent_foundation/    # 子コンパートメントと永続データの保管先を作る
    └── dev_environment/          # SSH で使える開発環境を起動する
```

ルートの責務は、入力・プロバイダー設定・子モジュールの呼び出し・スタック出力に限る。OCI リソースを作成する `resource` ブロックは子モジュールに置く。`persistent_foundation` は VM の寿命から独立したコンパートメント、共有ボリューム、日次バックアップをまとめて管理する。`dev_environment` はネットワーク、SSH、VM、既存ボリュームの接続、ホストの初期設定をまとめて管理する。 [HashiCorp のモジュール設計](https://developer.hashicorp.com/terraform/language/modules/develop#when-to-write-a-module)

## モジュールの入力と出力

### `persistent_foundation`

| 入力 | 型 | 値の出どころ |
|---|---|---|
| `tenancy_ocid` | `string` | `stateful` スタックの変数。コンパートメントと両スタックを置くルートコンパートメントの OCID |
| `availability_domain` | `string` | `stateful` スタックの変数 |
| `data_volume_size_gb` | `number` | `stateful` スタックの変数。50 GB 以上 |
| `backup_retention_days` | `number` | `stateful` スタックの変数。日次バックアップの保持日数 |

| 出力 | 型 | 内容 |
|---|---|---|
| `compartment_ocid` | `string` | 作成した開発環境用の子コンパートメントの OCID |
| `data_volume_id` | `string` | 共有データボリュームの OCID |
| `availability_domain` | `string` | 作成したデータボリュームの可用性ドメイン |
| `source_namespace`、`source_bucket` | `string` | 配布用バケットの名前空間と名前 |

`stateful` のルートはこの 5 件をそのままスタック出力にする。

### `dev_environment`

| 入力 | 型 | 値の出どころ |
|---|---|---|
| `compartment_ocid` | `string` | `stateful` の出力。VM とネットワークを配置する子コンパートメント |
| `availability_domain` | `string` | `stateful` の出力。VM とボリュームを同じ可用性ドメインに置く |
| `data_volume_id` | `string` | `stateful` の出力。VM に接続する既存のボリューム |
| `source_namespace`、`source_bucket` | `string` | `stateful` の出力。`host/` と `container/` を登録し、VM が取得するバケット |
| `ssh_source_cidr` | `string` | `stateless` スタックの変数。自宅の公開 IPv4 の `/32` |
| `ssh_public_keys` | `list(string)` | `stateless` スタックの変数。PC やスマホの公開鍵を1要素につき1行で指定。1本だけを渡す `ssh_public_key`（`string`）も受け付け、両方を合わせて重複を除いた一覧を使う。合わせて1本以上が必要 |
| `initialize_data_volume` | `bool` | `stateless` スタックの変数。既定値は `false`。新規の空ボリュームを初期化する場合だけ `true` |
| `instance_image_id` | `string` | `stateless` スタックの変数。利用するシェイプに対応した Ubuntu 24.04 の OCI プラットフォームイメージ OCID |
| `instance_shape` | `string` | `stateless` スタックの変数。VM のシェイプ名 |
| `instance_ocpus`、`instance_memory_gbs` | `number`、`null` 可 | `stateless` スタックの変数。Flex シェイプでは両方を指定する |

| 出力 | 型 | 内容 |
|---|---|---|
| `public_ipv4` | `string` | ローカルの SSH 設定に使う VM の公開 IPv4 |

`stateless` のルートは `public_ipv4` をそのままスタック出力にする。`region` は永続側の `terraform.tfvars.json` で設定し、VM 側にも同じ値を渡す。

`dev_environment` は、VM の `user_data` にホスト管理ユーザー `dev-admin`、`ssh_authorized_keys`、配布用バケットから取得してインストールを始める処理を定義する。Docker や `dev-operator` の導入は、取得した `host/install.sh` が行う。`host/` と `container/` の各ファイルは `oci_objectstorage_object` として登録し、変更しても VM は置き換わらない。初期化の許可はインスタンスの `common_dev_initialize` メタデータに渡し、cloud-init の初回設定で読み取る。データボリュームはパラバーチャライズド接続で、OCI プラットフォームイメージの固定デバイスパス `/dev/oracleoci/oraclevdb` に割り当てる。 [cloud-init のユーザー設定](https://docs.cloud-init.io/en/latest/reference/yaml_examples/user_groups.html#add-users-to-the-system) [OCI の固定デバイスパス](https://docs.oracle.com/en-us/iaas/Content/Block/References/consistentdevicepaths.htm)

## Resource Manager での受け渡し

1. `make stateful-plan` と `make stateful-apply` で、永続側のスタックを計画・適用する。
2. `make plan` は永続側の状態から `compartment_ocid`、`availability_domain`、`data_volume_id`、`source_namespace`、`source_bucket` を読み、VM 側の同名の変数に渡す。
3. `make apply` で VM 側の確認済み計画を適用する。VM の `public_ipv4` は適用後と `make outputs` で確認できる。

Plan は `terraform/` の構成（VM 側では `host/` と `container/` も含む）と、対象スタックの作業ディレクトリにある `terraform.tfvars.json` をパッケージ化する。Resource Manager 上の Terraform 1.5.x がそのファイルを自動で読み込む。VM 側のリージョンと永続側の出力は Resource Manager のスタック変数として渡す。OCI CLI の認証は `OCI_CLI_PROFILE`、`OCI_CLI_AUTH` などの標準設定を使う。 [Resource Manager の構成ファイル要件](https://docs.oracle.com/en-us/iaas/Content/ResourceManager/Concepts/terraformconfigresourcemanager.htm) [OCI CLI の環境変数](https://docs.oracle.com/en-us/iaas/Content/API/SDKDocs/clienvironmentvariables.htm)

Apply は、`tmp/resource-manager/` に記録した成功済み Plan が直近のジョブであり、ローカルとスタックの構成・入力値が一致することを確認してから、その Plan ジョブを指定する。 [Apply ジョブ](https://docs.oracle.com/en-us/iaas/Content/ResourceManager/Tasks/create-job-apply.htm)

`make apply` は Plan に共有ボリューム接続の削除がある場合、接続先 VM が `STOPPED` であることを確認する。`make destroy` は `stack-rde-stateless` の管理リソースを表示し、名前の入力と VM の停止を確認してから、Resource Manager の Destroy ジョブを起動する。 [Destroy ジョブ](https://docs.oracle.com/en-us/iaas/Content/ResourceManager/Tasks/create-job-destroy.htm)

VM を作り直す場合は、VM 側だけを操作する。同じ `data_volume_id` を使い、`initialize_data_volume` は `false` にする。操作手順は [環境を作る](../usage/01_environment_setup.md) を参照。
