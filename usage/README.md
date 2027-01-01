# 利用ガイド

ローカルの PC から自分で OCI に開発環境を作り、使い始める手順です。初回は環境の作成から順に進めます。

| 番号 | ガイド | やりたいこと |
|---|---|---|
| 01 | [環境を作る](01_environment_setup.md) | Makefile を使って OCI Resource Manager で環境を作る |
| 02 | [初回の SSH 接続](02_ssh_connection.md) | ローカルの PC から初めてホストに接続する |
| 03 | [プロジェクト管理（dev-operator）](03_project_management.md) | プロジェクトを作成・起動・停止・削除する |
| 04 | [プロジェクトで開発する](04_development.md) | ターミナルや VS Code で作業する、開発アプリや Markdown をローカルのブラウザで開く |
| 05 | [開発コンテナで GitHub を使う](05_github.md) | 開発コンテナで push や PR の作成をする、GitHub のトークンを登録する |
| 06 | [VM を停止・再開・作り直す](06_vm_operation.md) | 開発を一時中断する、OCI の枠を空ける、OS を入れ直す、仕様変更で VM を作り直す |
| 07 | [VM を入れ替えずに更新する](07_update_environment.md) | 開発コンテナのツールや設定を更新する |
| 08 | [外出先から接続する準備（Tailscale）](08_tailscale.md) | 自宅の外から接続する準備をする、端末の公開鍵を足す・外す |
| 09 | [外出先の PC から使う](09_outside_pc.md) | 外出先の MacBook などの PC から開発する |
| 10 | [外出先のスマホから使う](10_outside_phone.md) | 外出先の Android スマホから操作する、Markdown や HTML をブラウザで見る |

## 付録

必要な人だけが読むものです。

| 番号 | ガイド | やりたいこと |
|---|---|---|
| 91 | [開発コンテナの初期設定をする](91_initial_settings.md) | git の名前とメールアドレスを設定する |
| 92 | [ツールを追加で入れる](92_install_tools.md) | 開発コンテナで OCI CLI や AWS CLI を使う |
