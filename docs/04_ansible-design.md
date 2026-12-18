# 04. Ansible 基本設計

Ansible は、OCI 上の開発 VM 内で管理用 SSH と開発コンテナ用の公開鍵、ホスト設定を反映する。初回起動と日常更新で、同じ配布先と同じ playbook を使う。

## 構成と責任分界

| 担当 | 管理対象と権限 |
|---|---|
| Terraform の `stateful` | 配布用の非公開バケット `bucket-rde-source` と VM の読み取り権限を管理し、バケット名と名前空間を `stateless` に渡す |
| Terraform の `stateless` | VM、ネットワーク、共有データボリュームの接続を管理する。OCI の `user_data` には配布物の取得先と初回の起動指示を渡す |
| 配布処理 | playbook、Ansible の設定、必要なファイルをまとめ、最初のアップロードから日常更新まで同じ配布先を管理する。新しい配布物の書き込み権限は配布の担当に限定する |
| `make apply` | 承認済みの `plan` に VM の新規作成または置き換えがある場合、適用者の OCI 権限で配布物を読み取り確認し、成功後に Resource Manager の apply ジョブを起動する |
| VM 内の cloud-init | Ubuntu イメージに含まれる cloud-init が初回起動時に `user_data` を読み、VM のインスタンス・プリンシパルで配布物を取得する処理と、VM 内の Ansible を起動する |
| VM 内の Ansible | 管理用と開発コンテナ用の公開鍵、ホストのファイルと権限、パッケージ、サービスをローカルで反映する |

Resource Manager 用の ZIP には Terraform の構成を収める。新しい配布物は、既存 VM が参照する Terraform 管理下の `host/` と `container/` のオブジェクトと異なる名前で配置する。既存 VM の配布経路は、計画的な切り替えまで従来の管理下に置く。

ホスト上の Ansible 管理対象は playbook で一元管理する。VM の Object Storage 権限は読み取りとし、ホスト設定として実行される配布物の更新は、管理を許可された配布処理に限定する。

## VM 作成・置き換えの起動前確認

`make apply` は、承認済みの `plan` で VM の作成操作を判定する。作成操作には、置き換えで新しい VM を作成する場合も含む。該当するときは、Resource Manager の apply ジョブを送る直前に、VM が取得する名前空間・バケット・オブジェクト名を使って `oci os object head` で存在を確認する。

存在を確認できた場合に限り、その `plan` の適用ジョブを起動する。配布物が見つからない場合や権限・通信の問題で確認できない場合、`make apply` はエラーで終了し、ジョブを送信しない。VM の作成を伴わない Terraform の変更にはこの検査を適用しない。配布物の内容だけを変更する場合は、配布処理と VM 内の反映で完結する。

## 初回と日常の反映

```mermaid
flowchart LR
  Config["Ansible の設定・playbook"] --> Publish["独立した配布処理"]
  Publish --> Storage["非公開 Object Storage"]
  Cloud["初回は VM 内の cloud-init"] --> Run["VM 内の反映処理"]
  SSH["日常は既存の管理用 SSH"] --> Run
  Storage -->|"VM の権限で取得"| Run
  Run --> Playbook["同じ playbook を VM 内で実行"]
  Playbook --> Keys["管理用 SSH と開発コンテナ用の公開鍵"]
  Playbook --> Host["ホスト設定"]
```

| 場面 | VM 内での処理と完了条件 |
|---|---|
| 初回起動 | cloud-init が取得・展開と Ansible の実行を起動する。新規 VM の管理用 SSH は、playbook の鍵配置タスクが成功してから利用できる。環境の準備完了は playbook 全体の終了結果で判定する |
| 日常更新 | 配布を更新した後、既存の管理用 SSH から VM の反映処理を起動する。VM が配布物を取得・展開し、初回と同じ playbook を実行する。同一の設定を再実行しても、設定とサービスは定義済みの状態を保つ |
| 初回の失敗 | 取得や鍵配置までの処理に失敗した場合は、VM の起動ログで原因を調べ、修正後に初回セットアップをやり直す。鍵配置より後の失敗は、確立済みの管理用 SSH からも調査できる |

## 公開鍵の管理

管理用 SSH と開発コンテナ用 SSH の公開鍵一覧は、Ansible の設定を管理元とする。公開鍵は playbook と一緒に配布し、Ansible が `dev-admin` と開発コンテナのそれぞれの配置先に反映する。Terraform が渡す初回起動指示には公開鍵を含めない。OCI の公開鍵欄と独自メタデータによる鍵の受け渡しは使用しない。

Ansible は反映前に鍵一覧全体を検証し、未設定・空・無効な一覧では現在の鍵を維持する。管理用の鍵を入れ替える際は新旧の鍵が使える状態を経由し、新鍵での新規接続を確認してから旧鍵を外す。開発コンテナには公開鍵専用ディレクトリを読み取り専用で共有する。

## 参考資料

- [OCI CLI のオブジェクト読み取り確認](https://docs.oracle.com/en-us/iaas/tools/oci-cli/latest/oci_cli_docs/cmdref/os/object/head.html)（2026-12-14 確認）
- [OCI Object Storage のポリシー](https://docs.oracle.com/en-us/iaas/Content/Identity/Reference/objectstoragepolicyreference.htm)（2026-12-14 確認）
- [cloud-init の初回処理](https://docs.cloud-init.io/en/latest/reference/modules.html#runcmd)（2026-12-14 確認）
- [Ansible のローカル実行](https://docs.ansible.com/projects/ansible/latest/collections/ansible/builtin/local_connection.html)（2026-12-14 確認）
- [Docker のバインドマウント](https://docs.docker.com/engine/storage/bind-mounts/)
