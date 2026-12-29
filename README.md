# Remote Development Environments

OCI の VM 1台に、プロジェクトごとの開発コンテナを置く個人用のクラウド開発環境です。Claude Code や Codex などの AI エージェントに、コンテナという境界の中で作業させます。PC からは SSH と VS Code で、外出先の PC やスマホからは Tailscale 経由で使います。

## 始め方

[利用ガイド](usage/)の「環境を作る」から順に進めます。必要なのは OCI のアカウントと OCI CLI、`make`、Python 3.10 以上です。

## 構成

| ディレクトリ | 内容 |
|---|---|
| `terraform/` | OCI 上に作るもの（VM、ネットワーク、バケットなど） |
| `ansible/` | VM の中に作るもの。`files/host/` に管理用の CLI `dev-operator`、`files/container/` に開発コンテナのイメージの定義がある |

## ドキュメント

- [利用ガイド](usage/)
- [設計](docs/)
