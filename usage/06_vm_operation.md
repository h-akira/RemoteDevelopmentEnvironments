# VM を停止・再開・作り直す

この手順の `make` と `oci` には、[OCI へのログイン](01_environment_setup.md#1-oci-にログインして設定を用意する)が要ります。

VM の操作は、開発を一時中断するときや、OCI のコンピュート枠を別の用途に回すときに行います。VM の仕様変更によっては、Terraform の Plan に置き換えが出ることもあります。

| 目的 | 選ぶ操作 |
|---|---|
| 開発を一時中断し、同じ VM で後から再開したい | OCI コンソールで正常停止し、再開時に起動する |
| OCI の無料枠やサービス上限のうち、コンピュートの割り当てを別の用途に使いたい | 作業データを保存してから `make destroy` で VM 側を削除する |
| OS イメージや cloud-init（`terraform/modules/dev_environment/`）の変更で、Plan に VM の置き換えが出た | 共有ボリュームをアンマウントして旧 VM を正常停止し、確認済みの `make apply` で置き換える |

停止中の標準シェイプの VM も、OCI のサービス上限には引き続き数えられます。削除で解放する対象は VM 側のリソースです。保持する共有ボリュームとバックアップは、引き続きストレージの使用量に含まれます。 [停止中のインスタンスの課金と上限](https://docs.oracle.com/en-us/iaas/Content/Compute/Tasks/resource-billing-stopped-instances.htm) [OCI の Always Free リソース](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)

このガイドの構成で作成したプロジェクトでは、コンテナの `/workspace`、`~/.claude`、`~/.codex` は、VM と独立した共有ボリュームにあります。再開後も必要な作業ファイルは `/workspace` に保存します。VM の削除や置き換え前は、書き込みを止めて共有ボリュームをアンマウントし、保存済みのデータを安全に切り離します。

## 停止する

開発中のファイルをコンテナの `/workspace` に保存し、OCI コンソールで対象 VM を正常停止します。systemd がすべての開発コンテナを停止し、共有ボリュームをアンマウントします。作業ディレクトリは永続ボリュームに残ります。

## 作業を再開する

1. OCI コンソールで対象 VM を起動します。[一括起動の対象](03_project_management.md#一括起動の対象を設定する)のプロジェクトが起動します。
2. 一括起動の対象外のプロジェクトを使う場合は、[ホストで起動](03_project_management.md#プロジェクトを起動停止する)します。[プロジェクトへ接続](04_development.md)し、`/workspace` で作業を続けます。必要な開発アプリはコンテナ内で起動し直します。

ホストに接続できてプロジェクトに接続できない場合は、[プロジェクト管理](03_project_management.md#プロジェクトを確認する)の手順で状態を確認します。

## VM を削除・置き換えする

先に、同じシェイプの VM を作る空きが OCI にあるかを確かめます。古い VM を消してから新しい VM を作るので、空きが無いと、空くまで VM の無い状態になります。共有ボリュームのデータは残ります。`<可用性ドメイン名>` は、OCI コンソールの VM の詳細画面にあります。`ocpus` と `memoryInGBs` は、`terraform.tfvars.json` の値に合わせます。

```sh
oci compute compute-capacity-report create --compartment-id <テナンシの OCID> --availability-domain <可用性ドメイン名> \
  --shape-availabilities '[{"instanceShape": "VM.Standard.A1.Flex", "instanceShapeConfig": {"ocpus": 1, "memoryInGBs": 6}}]'
```

`availability-status` が `AVAILABLE` なら空きがあります。`OUT_OF_HOST_CAPACITY` のときは、急がなければ消しません。

作業を `/workspace` に保存し、編集やビルドを終えます。VM を置き換える場合は、ローカルの `make plan` で置き換えの対象を確認します。ホストに接続した状態で、次の順に実行します。いずれかが失敗した場合は原因を確認してから進みます。

```sh
sudo systemctl stop dev-projects.service
dev-operator stop --all
sudo systemctl stop dev-data.service
if findmnt --mountpoint /srv/dev-data; then
  sudo umount /srv/dev-data
fi
```

`findmnt --mountpoint /srv/dev-data` でマウントが解除されたことを確認し、OCI コンソールで VM を正常停止します。状態が `STOPPED` になったら、目的に合うコマンドをローカルで実行します。OCI コンソールで Resource Manager の Apply や Destroy を実行する場合も、同じ手順で先に VM を停止します。

- **既存 VM を置き換える場合**は、確認済みの `make apply` を実行します。
- **VM 側を削除しておく場合**は、`make destroy` を実行します。表示された `stack-rde-stateless` のリソース名を確認し、`stack-rde-stateless` と入力すると削除が始まります。共有ボリューム、プロジェクトの登録情報、バックアップは永続側に残ります。

## 削除した環境を再構築する

`initialize_data_volume` を `false` にして、ローカルで `make plan` と `make apply` を実行します。`make apply` は先に `make sync` でバケットを最新にするので、新しい VM はバケットの内容（公開鍵を含む）で設定されます。新しい VM に同じ共有ボリュームが接続されます。`make outputs` で公開 IPv4 を確認し、[ローカルの SSH 設定](02_ssh_connection.md#ローカルの-ssh-設定に追加する)を更新します。ホストに接続して `dev-operator list` でプロジェクトの状態を確認します。このガイドの構成で作成したプロジェクトでは、開発コンテナの `/workspace` に作業が残っていることを確かめます。コンテナに追加していた OS パッケージは[開発コンテナ内で入れ直します](04_development.md#os-パッケージを入れる)。[Claude Code と Codex](04_development.md#claude-code-と-codex-を使う) は共通イメージに入っているので、保存済みの履歴から再開できます。

## 永続側を削除する前にバケットを空にする

配布用のバケット `bucket-rde-source` は、上書きや削除をしたファイルの前のバージョンも残します。バージョンが1つでも残っていると、バケットは削除できません（`BucketNotEmpty`）。`stateful` のバケットを削除するときは、先に全バージョンを削除します。**この操作は取り消せません。** VM がある間に実行すると、`make sync` をやり直すまで `dev-operator update` が失敗します。

```sh
oci os object bulk-delete-versions --bucket-name bucket-rde-source
```

確認に答えると、すべてのファイルの全バージョンが削除されます。次のコマンドの結果に、ファイルの `name` が1つも出なければ、空になっています。

```sh
oci os object list-object-versions --bucket-name bucket-rde-source --all
```

共有ボリュームは、Terraform の `prevent_destroy` で削除から保護しています。バケットを空にしても、作業データには影響しません。

[OCI CLI の `bulk-delete-versions`](https://docs.oracle.com/en-us/iaas/tools/oci-cli/latest/oci_cli_docs/cmdref/os/object/bulk-delete-versions.html)（OCI CLI 3.99.0 で動作を確認、2026-12-25）
