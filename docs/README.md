# 設計書

| ファイル | 内容 |
|---|---|
| [01_architecture.md](01_architecture.md) | 全体構成、接続、プロジェクト管理、データと復旧、配布と更新 |
| [02_terraform-design.md](02_terraform-design.md) | OCI 上の配置、Terraform のルートとモジュール、Resource Manager での受け渡し |
| [03_github-design.md](03_github-design.md) | GitHub への経路、トークンを付ける nginx、トークンの管理とコマンド |
| [04_ansible-design.md](04_ansible-design.md) | バケットへのファイルの置き方、cloud-init と Ansible の境界、VM 内の反映の流れ、公開鍵の管理 |
| [05_viewer-design.md](05_viewer-design.md) | ファイルをブラウザで見る Caddy の構成、経路、ブラウザとの分担、作り直す場面、守り |
| [adr/](adr/) | アーキテクチャや方式の決定の記録。背景・決定・理由・採らなかった案 |
