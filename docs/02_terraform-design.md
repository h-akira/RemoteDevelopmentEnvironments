# 02. Terraform 設計

OCI Resource Manager に、データを保持する `stateful` と開発環境を作り直せる `stateless` の 2 スタックを置く。それぞれが独立した Terraform の状態を持つ。 [Resource Manager と Terraform](https://docs.oracle.com/en-us/iaas/Content/ResourceManager/Concepts/resource-manager-and-terraform.htm)

## OCI 上の配置

```text
既存の親コンパートメント
├── Resource Manager の stateful スタック
├── Resource Manager の stateless スタック
└── 開発環境用の子コンパートメント（persistent_foundation が作成）
    ├── 共有データボリュームとバックアップ設定（stateful が管理）
    └── VM、ネットワーク、ボリュームの接続（stateless が管理）
```

`persistent_foundation` が `parent_compartment_ocid` を使って子コンパートメントを作り、その中に共有ボリュームとバックアップ設定を置く。子の OCID を `compartment_ocid` として出力し、`dev_environment` は VM とネットワークをその子に配置する。子コンパートメントと共有データボリュームには `prevent_destroy` を設定する。 [OCI のコンパートメント](https://docs.oracle.com/en-us/iaas/tools/terraform-provider-oci/latest/docs/r/identity_compartment.html) [Terraform のライフサイクル設定](https://developer.hashicorp.com/terraform/language/meta-arguments/lifecycle#prevent_destroy)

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
| `parent_compartment_ocid` | `string` | `stateful` スタックの変数。Resource Manager のスタックを置く既存の親コンパートメント |
| `availability_domain` | `string` | `stateful` スタックの変数 |
| `data_volume_size_gb` | `number` | `stateful` スタックの変数。50 GB 以上 |
| `backup_retention_days` | `number` | `stateful` スタックの変数。日次バックアップの保持日数 |

| 出力 | 型 | 内容 |
|---|---|---|
| `compartment_ocid` | `string` | 作成した開発環境用の子コンパートメントの OCID |
| `data_volume_id` | `string` | 共有データボリュームの OCID |
| `availability_domain` | `string` | 作成したデータボリュームの可用性ドメイン |

`stateful` のルートはこの 3 件をそのままスタック出力にする。

### `dev_environment`

| 入力 | 型 | 値の出どころ |
|---|---|---|
| `compartment_ocid` | `string` | `stateful` の出力。VM とネットワークを配置する子コンパートメント |
| `availability_domain` | `string` | `stateful` の出力。VM とボリュームを同じ可用性ドメインに置く |
| `data_volume_id` | `string` | `stateful` の出力。VM に接続する既存のボリューム |
| `ssh_source_cidr` | `string` | `stateless` スタックの変数。自宅の公開 IPv4 の `/32` |
| `ssh_public_key` | `string` | `stateless` スタックの変数。手元の公開鍵 |
| `initialize_data_volume` | `bool` | `stateless` スタックの変数。既定値は `false`。新規の空ボリュームを初期化する場合だけ `true` |
| `instance_image_id` | `string` | `stateless` スタックの変数。cloud-init に対応した VM の Linux イメージの OCID |
| `instance_shape` | `string` | `stateless` スタックの変数。VM のシェイプ名 |
| `instance_ocpus`、`instance_memory_gbs` | `number`、`null` 可 | `stateless` スタックの変数。Flex シェイプでは両方を指定する |

| 出力 | 型 | 内容 |
|---|---|---|
| `public_ipv4` | `string` | 手元の SSH 設定に使う VM の公開 IPv4 |

`stateless` のルートは `public_ipv4` をそのままスタック出力にする。`region` は両ルートで同じ値を設定し、OCI プロバイダーに渡す。

`dev_environment` は、VM の `user_data` にホスト管理ユーザー `dev-admin` を定義し、`ssh_public_key` をそのユーザーの `ssh_authorized_keys` に渡す。 [cloud-init のユーザー設定](https://docs.cloud-init.io/en/latest/reference/yaml_examples/user_groups.html#add-users-to-the-system)

## Resource Manager での受け渡し

1. `make stateful-plan` と `make stateful-apply` で、永続側のスタックを計画・適用する。
2. `make plan` は永続側の状態から `compartment_ocid`、`availability_domain`、`data_volume_id` を読み、VM 側の同名の変数に渡す。
3. `make apply` で VM 側の確認済み計画を適用する。VM の `public_ipv4` は適用後と `make outputs` で確認できる。

Plan は `terraform/` の `env/` と `modules/` を一時的にパッケージ化し、OCI CLI で Resource Manager の対象スタックへ送る。スタックの作業ディレクトリは `env/personal/stateful` と `env/personal/stateless`。Apply は、スタックの直近の成功した Plan と、現在の構成・入力値が一致することを確認してから、その Plan ジョブを指定する。 [Resource Manager の構成ファイル要件](https://docs.oracle.com/en-us/iaas/Content/ResourceManager/Concepts/terraformconfigresourcemanager.htm) [Apply ジョブ](https://docs.oracle.com/en-us/iaas/Content/ResourceManager/Tasks/create-job-apply.htm)

VM を作り直す場合は、VM 側だけを操作する。同じ `data_volume_id` を使い、`initialize_data_volume` は `false` にする。操作手順は [環境を作る](../usage/01_environment_setup.md) を参照。
