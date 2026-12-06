# 01. アーキテクチャ

OCI の Linux VM 1 台に、Forgejo とプロジェクトごとの開発コンテナを配置する。ホストでプロジェクトを管理し、開発は対象コンテナ内で行う。

```mermaid
flowchart LR
  PC["手元の PC"]
  DATA["共有データ用ブロックボリューム"]
  BACKUP["OCI ボリュームバックアップ"]

  subgraph VM["OCI VM 1 台"]
    SSH["ホストの SSH :22"]
    OPS["dev-operator"]
    A["開発コンテナ A"]
    B["開発コンテナ B"]
    GIT["Forgejo :3000"]

    SSH --> OPS
    SSH -->|"プロジェクト別の SSH 転送"| A
    SSH -->|"プロジェクト別の SSH 転送"| B
    SSH -->|"VM の 127.0.0.1:3000"| GIT
    A -->|"A の専用ネットワーク"| GIT
    B -->|"B の専用ネットワーク"| GIT
  end

  PC -->|"自宅の IPv4 から SSH"| SSH
  DATA -->|"/srv/dev-data"| VM
  DATA --> BACKUP
```

## 接続

VM はパブリックサブネットに置き、公開 IPv4 を割り当てる。インターネットからの受信は、自宅の公開 IPv4 の `/32` からホストの TCP 22 だけを許可する。手元の既存の公開鍵をホストと各開発コンテナに登録する。秘密鍵は手元に置く。

| 操作 | 接続先 |
|---|---|
| プロジェクトを管理する | `ssh oci-dev` でホストに `dev-admin` として入り、`dev-operator` を実行する |
| プロジェクトを開発する | `ssh hoge-project` または VS Code の Remote - SSH で、対象コンテナの `/workspace` を開く |
| 開発アプリを確認する | VS Code のポート転送で、コンテナ内の 8080 などを手元へ転送する |
| 手元で Forgejo を開く | SSH トンネルで手元の 9300 番を VM の `127.0.0.1:3000` へ転送し、`http://localhost:9300` を開く |
| コンテナから Forgejo を使う | プロジェクト専用の Docker ネットワーク内で `http://git-service:3000` に接続する |

開発用 SSH は、ホストを `ProxyJump` に指定し、ホストのループバックに割り当てたプロジェクト別のポートから各コンテナの `sshd` に接続する。Forgejo は各プロジェクトの専用ネットワークに参加し、Docker のネットワーク別名 `git-service` で解決する。プロジェクト同士の直接通信は遮断する。手元で固定する基盤サービスの転送ポートは 9000 番台を使う。

## プロジェクト管理

開発コンテナは、公式の `ubuntu:24.04` に `openssh-server`、Git、VS Code Remote - SSH に必要なツールを加えた共通イメージを使う。イメージは VM 上で Dockerfile からビルドし、VM と同じ CPU アーキテクチャで実行する。

`/srv/dev-data/projects.yaml` をマスター YAML とする。プロジェクト名をキーに、固定のランダム ID、SSH ポート、一括起動の対象を示す `autostart` を記録する。`dev-operator create` は `autostart: true` で登録し、コンテナを起動して SSH 設定を表示する。`dev-operator list` では YAML の設定と実際の稼働状態を確認できる。

| コマンド | 動作 |
|---|---|
| `dev-operator start <名前>` / `stop <名前>` | 指定した開発コンテナを起動または停止する |
| `dev-operator start --all` | `autostart: true` のプロジェクトを起動する |
| `dev-operator stop --all` | 手動起動したものを含め、すべての開発コンテナを停止する |
| `dev-operator autostart <名前> on` / `off` | `autostart` を変更する。設定は次回の一括起動と VM 起動で使う |
| `dev-operator delete <名前>` | コンテナと専用ネットワークを削除し、YAML のレコードを削除済みにする。作業データとバックアップは保持する |

`start` と `stop` は稼働状態だけを操作する。Forgejo は VM の稼働中は独立して動作する。

YAML の直接編集で新規登録と `autostart` の変更ができる。新規登録で省略された ID と SSH ポートは初回起動時に割り当て、YAML に保存する。起動時は YAML を検証し、プロジェクト名、ID、SSH ポートの重複や不正な値があれば、プロジェクトを起動する前にエラーを出す。コマンドによる YAML の書き込みは、検証済みのファイルとの置き換えで行う。削除済みのレコードは起動対象から外す。

開発ユーザーはコンテナ内の非 root ユーザーとする。各コンテナには自分の作業ディレクトリだけをマウントし、ホストの Docker ソケットや認証情報を渡さない。Forgejo の権限はプロジェクトごとに絞る。ホストのカーネルは共有する。

## データと復旧

VM のブートボリュームは再作成できる構成とする。作業データとサービスの再開に必要な状態は、共有データ用ブロックボリュームにまとめる。

| 置き場所 | 内容 |
|---|---|
| ブートボリューム | OS、Docker、再生成できるイメージやキャッシュ |
| `/srv/dev-data/projects/<ランダムID>/` | プロジェクトの作業ツリー、未コミットの変更、必要な開発 DB |
| `/srv/dev-data/git-service/` | Forgejo のリポジトリ、設定、SQLite、添付ファイル |
| `/srv/dev-data/projects.yaml` | プロジェクト名、ID、SSH ポート、一括起動の対象、削除済みのレコード |

`/srv/dev-data` はブートから独立した 1 個の OCI ブロックボリュームとする。各コンテナは割り当てられたディレクトリを bind mount する。データボリュームは OCI で定期バックアップする。データが破損した場合は別のボリュームへ復元し、必要なディレクトリを取り出す。Git を戻すときはリポジトリと DB の復元時点をそろえる。

### VM の起動と再作成

- **停止した VM を起動する場合**。systemd が Docker と `/srv/dev-data` のマウントを待ち、Forgejo を起動する。開発コンテナには `dev-operator start --all` と同じ起動処理を使う。
- **VM を作り直す場合**。データボリュームと同じ可用性ドメインに VM を作り、ホストの設定と必要なイメージを定義から再現する。同じデータボリュームを付け直し、同じ規則でサービスを起動する。開発コンテナと専用ネットワークは、対象プロジェクトを起動する際に保存した ID と SSH ポートを使って復元する。

起動処理は繰り返し実行できるようにする。新規のデータボリュームは、初回の構築で明示的に許可したときだけ、指定したボリュームが空であることを確認して初期化する。所定のデータボリュームがマウントされていなければ、サービスの起動を中断して原因を記録する。

## Terraform の管理範囲

OCI Resource Manager の `stateful` スタックが、コンパートメント、共有データボリューム、バックアップ設定を管理する。`stateless` スタックはネットワーク、VM、データボリュームのアタッチメントを管理する。Terraform の状態は Resource Manager がスタックごとに保持する。 [Terraform 設計](02_terraform-design.md)

VM の初回起動時に、Terraform が渡す `user_data` を使って cloud-init でホスト管理ユーザー `dev-admin` を作成し、手元の公開鍵を登録する。同じ初期化処理で Docker と systemd の起動処理を用意する。
