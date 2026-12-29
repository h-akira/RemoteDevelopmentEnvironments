# 05. ファイルをブラウザで見る仕組みの設計

開発コンテナの `/workspace` にある Markdown、HTML、画像、ソースコードを、スマホと PC のブラウザで、表示された形で見る。Git で管理しないファイルも対象になる。できるのは見ることだけで、書き換えはできない。

## 構成

VM に1つ置く Caddy（Web サーバー）のコンテナ `common-dev-viewer` が、全プロジェクトのファイルを配る。

```mermaid
flowchart LR
  PHONE["スマホなど、tailnet の端末<br/>http://ts-oci-dev:23000/"]
  PC["ローカルの PC<br/>http://localhost:23000/"]
  subgraph VM["OCI VM"]
    TS["tailscaled"]
    SSH["ホストの SSH :22"]
    CADDY["common-dev-viewer（Caddy）<br/>127.0.0.1:23000"]
    CONF["/etc/common-dev/viewer/<br/>設定とページ"]
    WA["プロジェクト A の workspace"]
    WB["プロジェクト B の workspace"]
  end
  PHONE -->|"tailnet"| TS
  TS -->|"tailscale serve --tcp=23000"| CADDY
  PC -->|"SSH トンネル"| SSH
  SSH --> CADDY
  CADDY -->|"読み取り専用"| CONF
  CADDY -->|"読み取り専用"| WA
  CADDY -->|"読み取り専用"| WB
```

Caddy は、VM のループバック `127.0.0.1:23000` だけで待ち受ける。インターネットからは届かない。VM の受信ポートも増やさない。

| 経路 | URL | 仕組み | 使える端末 |
|---|---|---|---|
| Tailscale | `http://ts-oci-dev:23000/` | ホストの `tailscale serve --tcp=23000` が、tailnet の中にだけ公開する | tailnet に参加し、管理画面のポリシーで `tag:dev-vm` の TCP 23000 を許可した端末 |
| SSH トンネル | `http://localhost:23000/` | ローカルの PC の `make viewer` が、PC の 23000 をホストの `127.0.0.1:23000` に転送する | ホストに SSH で入れる PC。Tailscale は要らない |

どちらの経路も `http://` を使う。端末から VM までの通信は、Tailscale か SSH が暗号化する。

## Caddy とブラウザの分担

Caddy は、頼まれたファイルを渡す。Markdown だけは、HTML に変換してから渡す。JavaScript は実行せず、画像と同じただのファイルとして渡す。JavaScript を実行するのは、受け取ったブラウザである。

| すること | 担当 |
|---|---|
| プロジェクトとフォルダの一覧を作る | Caddy の機能（`file_server browse`） |
| Markdown の文章や表を HTML に変換する | Caddy の機能（`templates` の `markdown`） |
| 変換した結果を入れる枠と見た目 | このリポジトリの `markdown.html` と `style.css` |
| Markdown の中の図を描く | ブラウザ。Mermaid（`mermaid.min.js`）を実行する |
| HTML のファイルの中の JavaScript を動かす | ブラウザ |

図のある Markdown を開くと、次の順に動く。

```mermaid
sequenceDiagram
  participant B as ブラウザ
  participant C as Caddy（VM）
  B->>C: sample.md
  C->>C: Markdown を HTML に変換し、枠に入れる
  C-->>B: HTML（図はまだ文字）
  B->>C: style.css と markdown.js
  C-->>B: そのまま渡す
  B->>C: mermaid.min.js（図があるときだけ）
  C-->>B: そのまま渡す
  B->>B: Mermaid を実行し、文字を図に置き換える
```

### URL ごとの動作

| URL | 返すもの |
|---|---|
| `/` | プロジェクトの一覧 |
| `/<プロジェクト名>/…/`（フォルダ） | フォルダの一覧。`index.html` があっても一覧を出す |
| `*.md` | HTML に変換したページ |
| `*.md?raw=1` | 元の Markdown |
| ほかのファイル | そのまま。種類がわからないファイルは文字として返し、ダウンロードにしない |
| `/_viewer/…` | このページのための CSS と JavaScript |

ブラウザには、開くたびに変更の有無を確かめさせる（`Cache-Control: no-cache`）。AI が書き換えたファイルは、読み込み直せば最新になる。

### ファイル

`ansible/files/viewer/` に置き、Ansible が VM の `/etc/common-dev/viewer/` に配る。

| ファイル | 使うもの | 役目 |
|---|---|---|
| `Caddyfile` | Caddy | Caddy の設定。上の URL ごとの動作と、応答ヘッダーを決める。プロジェクト名は書かない |
| `markdown.html` | Caddy | Markdown を変換した結果を入れる HTML の枠。一覧と原文へのリンクを持つ |
| `style.css` | ブラウザ | Markdown のページの見た目 |
| `markdown.js` | ブラウザ | 図があるときだけ Mermaid を読み込んで動かす。日本語の見出しへのリンクを効くようにする |
| `mermaid.min.js` | ブラウザ | Mermaid の配布ファイル。約 3 MB あるのでリポジトリには入れず、Ansible がバージョンとハッシュを固定して VM に直接取得する |

## マウント

| ホスト | コンテナ |
|---|---|
| `/srv/dev-data/projects/<ID>/workspace/` | `/srv/<プロジェクト名>`。削除済み以外の全プロジェクトの分 |
| `/etc/common-dev/viewer/` | `/etc/caddy` |

- すべて読み取り専用にする。
- マウントするのは `workspace` だけにする。隣の `claude/` と `codex/` には AI の認証情報があるので、親のディレクトリはマウントしない。
- プロジェクトのフォルダを直接マウントするので、停止中のプロジェクトのファイルも見られる。

## 作り直し

Caddy に対する操作は、「マスター YAML（`projects.yaml`）を読んで、コンテナを消し、作る」の1つだけである。Docker は動いているコンテナにマウントを足せないため、プロジェクトの増減は必ずこの操作で反映する。プロジェクトの一覧の正はマスター YAML だけで、Caddy の側には登録を持たない。

| 場面 | 動作 |
|---|---|
| `dev-operator create`、`delete` | 作り直す |
| VM の起動、`dev-operator start --all` | 作り直す |
| Ansible の反映（`dev-operator update` を含む） | 毎回作り直す。設定とイメージのバージョンもそろう |
| `dev-operator viewer` | 作り直す。マスター YAML を直接編集したあとや、開けないときに人が使う |
| `dev-operator start <名前>`、`stop`、`recreate` | 何もしない。マウントは変わらない |
| VM の停止 | コンテナを消す。データボリュームをアンマウントできるようにするため |

- 作り直すたびに、tailnet に参加していれば `tailscale serve` で公開する。
- `create`、`delete`、`start --all` の中で作り直しに失敗しても、警告だけを出し、プロジェクトの操作は続ける。
- コンテナは、Docker の起動では自動で起動しない。データボリュームのマウントより前に起動しないためである。VM の起動時は `dev-projects.service` が作り直す。動いている間に異常終了したときは、Docker が起動し直す。

## 守り

見るファイルは、利用者とその AI が書いたものである。他人が悪意のあるファイルを置くことは想定しない。

| 守り | 内容 |
|---|---|
| 見られる端末 | ログインの画面は無い。Tailscale のポリシーか、ホストの SSH の鍵で絞る。見られる端末からは、全プロジェクトの `workspace` が見える |
| 開発コンテナからの遮断 | 開発コンテナとは別の Docker ネットワークに置く。あるプロジェクトの AI が、Caddy を通してほかのプロジェクトのファイルを読むことはできない |
| 隠しファイル | `.` で始まる名前のファイルとフォルダ（`.env`、`.git` など）は見せない |
| ページの JavaScript | すべての応答に `Content-Security-Policy`（CSP）を付け、ページの中の JavaScript が、ほかのファイルを読むことや、裏で外部と通信することを止める |
| コンテナの権限 | root 以外のユーザーで動かし、ルートファイルシステムを読み取り専用にし、Linux の capability をすべて外す。メモリは 128 MiB まで |

CSP のため、インターネットの画像や JavaScript を読み込む HTML は、その部分が表示されない。ページごと別の URL に移動することは、CSP では止められない。

## 参考資料

- [Caddy の `file_server`](https://caddyserver.com/docs/caddyfile/directives/file_server)
- [Caddy の `templates`](https://caddyserver.com/docs/modules/http.handlers.templates)
- [Docker のバインドマウント](https://docs.docker.com/engine/storage/bind-mounts/)
- [`tailscale serve`](https://tailscale.com/kb/1242/tailscale-serve)
