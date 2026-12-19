# 03. Forgejo 基本設計

Forgejo は、開発コンテナから作業ブランチとプルリクエスト（PR）を受け取り、人が変更の差分を確認する Git サービスとする。開発環境と同じ OCI VM 上に専用コンテナを配置する。

## 配置と接続

```mermaid
flowchart LR
  PC["自宅 PC"] -->|"SSH トンネル"| Web["VM の閲覧用 HTTP"]
  Mobile["スマホ"] -->|"Tailscale Serve"| Web
  Web --> Forgejo["Forgejo 専用コンテナ"]
  Dev["開発コンテナ"] -->|"プロジェクト内 HTTP"| Relay["プロジェクト専用中継"]
  Relay --> Forgejo
  Forgejo --> Store["共有ボリューム上の専用領域"]
```

| 接続元 | 入口 | 通信経路 | 提供機能 |
|---|---|---|---|
| 自宅 PC | `http://127.0.0.1:23080/` | 既存の管理用 SSH 接続のローカル転送を経由して VM の閲覧用 HTTP へ接続 | ブラウザ閲覧の標準経路。トップページからリポジトリ、PR 一覧、差分に進む |
| スマホ | `http://<VMのTailscale名>:23080/` | Tailscale Serve から同じ閲覧用 HTTP へ転送 | ブラウザでトップページを開き、画面をたどってリポジトリ、PR 一覧、差分に進む |
| 開発コンテナ | `http://forgejo/` | Docker のプロジェクト別ネットワークから専用中継を経由 | 担当リポジトリへの Git 操作と PR API |

自宅 PC の転送ポートはループバックに限定する。ポートの確保に失敗した場合は接続開始を失敗として扱う。自宅 PC の標準経路はループバック IP で完結する。スマホの名前解決は Tailscale が担う。ブラウザには HTTP を提供し、端末と VM 間の通信は SSH または Tailscale で暗号化する。スマホの閲覧用ポートは Tailscale の接続ポリシーで許可した端末に限定する。

## Forgejo が生成する URL

`ROOT_URL` の設定案は `http://forgejo/` とする。Forgejo が生成する絶対 URL の基準を、開発コンテナで使う内部入口に揃える。`forgejo` はプロジェクト別ネットワークで解決する中継の名前で、Git remote と PR API に共通して使う。

ブラウザ閲覧は端末ごとの入口から始める。ログインと PR 差分までの画面遷移が、その端末で使える入口の範囲で完結することを接続要件とする。

## 責任分界と権限

| 主体・構成要素 | 責任と権限 |
|---|---|
| Forgejo | リポジトリと PR を管理し、アカウント・リポジトリ権限・ブランチ保護を適用する。アカウントの公開登録は閉じる |
| 人 | 個別アカウントで閲覧・レビュー・マージを行う |
| プロジェクトの bot | 担当する非公開リポジトリに限り、作業ブランチへの push と PR の作成を行う |
| プロジェクト専用中継 | 担当リポジトリ向けの Git と PR API に認証情報を付ける。トークンの保持範囲は中継に限定する |
| VM と Docker | 開発コンテナのネットワークをプロジェクト単位で分離し、閲覧用入口とコンテナ用入口を管理する |

既定ブランチは直接 push と強制 push を禁止し、マージ権限を人に限定する。保護ルールは、プッシュ許可リストとマージ許可リストを人だけにし、管理者にも適用する。bot は担当リポジトリだけに書き込み権限を持つ協力者とし、トークンのスコープは `write:repository` に絞る。中継の認証情報は、プロジェクトと必要な操作の範囲に絞る。

保護ルールは、Forgejo が各リポジトリに置く git フックで実行される。次の2つが崩れると、ルールが効かない、または push がすべて失敗する。

| 前提 | 崩れたときの動作 |
|---|---|
| データ領域を、実行可能（`noexec` でない）にマウントする | フックが実行されず、エラーなしで保護が無効になる |
| `LOCAL_ROOT_URL` を、Forgejo コンテナの中から届く URL（例: `http://127.0.0.1:3000/`）にする。利用者に見せる `ROOT_URL` とは別に設定する | フックが Forgejo の内部 API に届かず、保護の有無にかかわらず push が拒否される |

## データの保存と復元

リポジトリ、SQLite データベース、設定、添付ファイルは共有データボリュームの Forgejo 専用領域に置く。この領域をマウントするのは Forgejo コンテナに限る。バックアップはこれらのデータの整合を保ち、VM 外に保管する。復元対象にはリポジトリ履歴、PR、ユーザーと権限を含める。

## 参考資料

- [Forgejo のサーバー設定](https://forgejo.org/docs/v15.0/admin/config-cheat-sheet/#server-server)（2026-12-14 確認）
- [OpenSSH のポート転送と転送の失敗時の設定](https://man.openbsd.org/ssh_config#ExitOnForwardFailure)
- [Tailscale Serve](https://tailscale.com/docs/reference/tailscale-cli/serve)（2026-12-14 確認）
- [Docker のブリッジネットワーク](https://docs.docker.com/engine/network/drivers/bridge/)
- [Forgejo のトークンの権限](https://forgejo.org/docs/latest/user/authentication/token-scope/)
- [Forgejo のブランチ保護](https://forgejo.org/docs/latest/user/repository/protection/)
- [Forgejo のバックアップと復元](https://forgejo.org/docs/latest/admin/setup/backup/)
