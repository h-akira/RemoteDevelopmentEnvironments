# 03. GitHub 基本設計

開発コンテナの中の AI は、GitHub の非公開リポジトリに push し、プルリクエスト（PR）を作る。人は、GitHub の画面で差分を見る（[ADR 009](adr/009_use-github-private-repositories.md)）。

GitHub のトークン（リポジトリと権限を絞った fine-grained personal access token。以下 PAT）は VM の nginx が付け、開発コンテナには置かない（[ADR 010](adr/010_add-github-tokens-in-shared-nginx.md)）。

## 構成

```mermaid
flowchart LR
  subgraph VM["OCI VM"]
    A["開発コンテナ A<br/>git・gh"] -->|"A のネットワーク"| P["common-dev-github-proxy<br/>nginx"]
    B["開発コンテナ B<br/>git・gh"] -->|"B のネットワーク"| P
    T["/srv/dev-data/github/<br/>PAT（root だけが読める）"] --> P
    O["dev-operator"] --> T
  end
  P -->|"HTTPS。A には A の、B には B の PAT"| G["github.com<br/>api.github.com"]
```

| 構成要素 | 動かし方 |
|---|---|
| nginx のコンテナ `common-dev-github-proxy` | VM に1つ置く。ホストの systemd ユニット `dev-github-proxy.service` が起動する。イメージのバージョンはユニットに、振り分けは `ansible/files/host/github-proxy.conf` に書く。Docker の自動再起動は使わない。Docker は、データボリュームのマウントを待たずにコンテナを起動するためである |
| `dev-operator` | PAT を保存し、プロジェクトのネットワークと PAT の対応を nginx の設定に書く |

## 開発コンテナからの経路

| ツール | nginx までの経路 | 設定する場所 |
|---|---|---|
| `git` | `https://github.com/` を `http://github.com/` に読み替え、`http://github-proxy:80` を HTTP プロキシとして使う | `/etc/gitconfig`。PAT を登録したプロジェクトにだけ、`dev-operator` が起動のたびに書く |
| `gh` | Unix ソケット `/run/github-proxy.sock` に送る。コンテナの `socat` が `github-proxy:80` に渡す | 共通イメージの `gh` の設定 `http_unix_socket` と、エントリポイント |

- `gh` はトークンが無いと動かないので、SSH セッションの環境変数 `GH_TOKEN` に、PAT ではない文字列を入れる。nginx が PAT に置き換える。
- `git remote` のホスト名は `github.com` のままになる。`gh` は、今いるディレクトリのリポジトリを、このホスト名から見分ける。
- PAT を登録していないプロジェクトの `git` は、GitHub に直接つながる。公開リポジトリの clone に使える。`gh` は使えない。
- nginx を通すのは `github.com` への `git` と、`api.github.com` への `gh` だけである。ブラウザや `curl` などの通信は、GitHub に直接つながり、PAT は付かない。

## nginx の振り分け

nginx は、自分のネットワーク `common-dev-github-proxy` に加えて、すべてのプロジェクトのネットワークにつながる。`github-proxy` は、各プロジェクトのネットワークで付ける別名である。

| 接続元と宛先 | 動作 |
|---|---|
| PAT を登録したプロジェクトのネットワークから、`github.com` | `Authorization` ヘッダーを、そのプロジェクトの PAT（Basic 認証）に置き換えて送る |
| 同じく、`api.github.com` | `Authorization` ヘッダーを、そのプロジェクトの PAT（Bearer）に置き換えて送る |
| PAT を登録していないプロジェクトから | 403 を返す |
| ほかの宛先 | 403 を返す |

- 接続元のネットワークだけで PAT を選ぶ。URL のリポジトリ名では選ばない。触れるリポジトリは、GitHub が PAT の設定で判定する。
- 開発コンテナが付けた `Authorization` ヘッダーは、必ず置き換える。
- 開発コンテナから nginx までは、VM の中の Docker ネットワークを平文で通る。nginx から GitHub までは HTTPS である。
- ネットワークの IP アドレスの範囲は、作り直すと変わりうる。`dev-operator` は、対応を書き直して nginx に読み込ませてから、nginx をそのネットワークにつなぐ。
- nginx のコンテナの IP 転送は無効にする。プロジェクト同士は、nginx を通ってもつながらない。

## PAT

| 項目 | 内容 |
|---|---|
| 単位 | プロジェクトごとに1つ。使うリポジトリを必要なだけ選ぶ。選べるのは、同じ所有者のリポジトリだけである |
| 権限 | Contents と Pull requests の書き込み |
| 期限 | 推奨は 365 日 |
| 割り当てるリポジトリ | AI が自由に書き換えてよいものに限る。CI/CD で本番に反映するリポジトリは割り当てない |

AI は、割り当てたリポジトリの `main` への push や履歴の書き換えもできる。ブランチ保護には頼らず、割り当てるリポジトリを選ぶことで影響を抑える。

発行、リポジトリの追加と取り外し、失効は、人が GitHub の設定画面で行う。

| 置き場所 | 内容 |
|---|---|
| `/srv/dev-data/github/<プロジェクトのID>.token` | PAT |
| `/srv/dev-data/github/basic.conf`、`bearer.conf` | ネットワークと `Authorization` ヘッダーの対応。`dev-operator` が PAT から作る |

このディレクトリはホストの root だけが読め、nginx のコンテナだけが読み取り専用でマウントする。

## コマンド

| 実行する場所 | コマンド | 動作 |
|---|---|---|
| VM | `dev-operator github-token <プロジェクト名>` | PAT の入力を受け、受け取った文字数と末尾の4文字を表示する。触れる非公開リポジトリと期限を GitHub に問い合わせて表示し、`y` と答えたときだけ保存する |
| VM | `dev-operator github-list [プロジェクト名]` | プロジェクトごとの PAT の状態（有効・無効・未登録）、期限、触れる非公開リポジトリを、その場で GitHub に問い合わせて表示する。PAT は表示しない |
| ローカルの PC | `make github-token PROJECT=<プロジェクト名>` | 今の PAT の内容を表示し、項目を入力済みにした発行ページをブラウザで開き、SSH で `dev-operator github-token` を呼ぶ |
| ローカルの PC | `make github-list` | SSH で `dev-operator github-list` を呼ぶ |

- PAT は、SSH で直接 VM に入力する。ローカルの PC には保存しない。
- 登録済みのプロジェクトに `github-token` を実行すると、置き換えになる。GitHub に拒否された PAT、触れる非公開リポジトリが無い PAT、途中での中止では、前の PAT を残す。
- 稼働中のプロジェクトには、再起動せずに反映する。
- `dev-operator delete` は、保存した PAT も消す。GitHub 側の PAT は残る。
- nginx につなげなくても、プロジェクトは起動し、警告だけを出す。

## 参考資料

- [fine-grained PAT の作成と、入力済みの発行ページの URL](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens)（2026-12-26 確認）
- [認証中の利用者のリポジトリ一覧 API](https://docs.github.com/en/rest/repos/repos#list-repositories-for-the-authenticated-user)（2026-12-26 確認）
- [`gh` の Unix ソケットの実装](https://github.com/cli/go-gh/blob/trunk/pkg/api/http_client.go)（2026-12-26 確認）
- [nginx の `geo`](https://nginx.org/en/docs/http/ngx_http_geo_module.html)
- [Git の `url.<base>.insteadOf` と `http.<url>.proxy`](https://git-scm.com/docs/git-config)
