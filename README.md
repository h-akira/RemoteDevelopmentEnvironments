# Remote Development Environments

OCI の VM 1台に、プロジェクトごとの開発コンテナを置く個人用のクラウド開発環境です。Claude Code や Codex などの AI エージェントに、コンテナという境界の中で作業させます。PC からは SSH と VS Code で、外出先のスマホからは Tailscale 経由で使います。

## 始め方

[利用ガイド](usage/)の「環境を作る」から順に進めます。必要なのは OCI のアカウントと OCI CLI、`make`、Python 3.10 以上です。

## ドキュメント

- [利用ガイド](usage/)
- [設計](docs/)
