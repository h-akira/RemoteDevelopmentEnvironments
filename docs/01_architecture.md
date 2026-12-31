# 01. アーキテクチャ

OCI の Ubuntu 24.04 VM 1 台に、プロジェクトごとの開発コンテナを配置する。ホストでプロジェクトを管理し、開発は対象コンテナ内で行う。

```mermaid
flowchart LR
  PC["ローカルの PC"]
  DATA["共有データ用ブロックボリューム"]
  BACKUP["OCI ボリュームバックアップ"]

  subgraph VM["OCI VM 1 台"]
    SSH["ホストの SSH :22"]
    OPS["dev-operator"]
    A["開発コンテナ A"]
    B["開発コンテナ B"]

    SSH --> OPS
    SSH -->|"プロジェクト別の SSH 転送"| A
    SSH -->|"プロジェクト別の SSH 転送"| B
  end

  PC -->|"自宅の IPv4 から SSH"| SSH
  DATA -->|"/srv/dev-data"| VM
  DATA --> BACKUP
```

## 接続

VM はパブリックサブネットに置き、公開 IPv4 を割り当てる。インターネットからの受信は、自宅の公開 IPv4 の `/32` からホストの TCP 22 だけを許可する。PC やスマホなど、接続する端末の公開鍵の一覧（`authorized_keys`）を、ホストと全開発コンテナで共通に使う。秘密鍵は各端末に置く。

| 操作 | 接続先 |
|---|---|
| プロジェクトを管理する | `ssh oci-dev` でホストに `dev-admin` として入り、`dev-operator` を実行する |
| プロジェクトを開発する | `ssh rde-sample-project` または VS Code の Remote - SSH で、対象コンテナの `/workspace` を開く |
| 開発アプリを確認する | VS Code のポート転送か、`make tunnel` が張る SSH トンネルで、コンテナ内の 8080 などをローカルへ転送する |
| 作業中のファイルをブラウザで見る | `make viewer` が張る SSH トンネルで、ホストの Caddy に接続する |

各コンテナの `sshd` には、ホストのループバックの `22001`〜`22999` のポートを1つずつ割り当てる。PC は `rde-<プロジェクト名>` という名前で接続し、`ProxyCommand` でホストの `dev-operator connect` を実行する。`dev-operator` が名前からポートを調べてつなぐので、PC の SSH 設定は、プロジェクトの数によらず1つで足りる（[ADR 015](adr/015_connect-by-project-name.md)）。コンテナごとに Docker の専用ブリッジネットワークを使う。プロジェクト同士の直接通信、コンテナからホストの TCP 22、OCI のインスタンスメタデータ、tailnet への通信を遮断する。

### 外出先からの接続（Tailscale）

外出先の PC やスマホなど、IP が変わる端末からは Tailscale の私設ネットワーク（tailnet）を経由して接続する。Tailscale は各端末から外向きに接続するので、VM の受信ポートを増やさない。

```mermaid
flowchart LR
  PHONE["スマホ・ローカルの PC<br/>Tailscale"]
  subgraph VM["OCI VM"]
    TS["tailscaled<br/>tag:dev-vm"]
    SSH["ホストの SSH :22"]
    A["開発コンテナ A<br/>127.0.0.1:22001"]
  end
  PHONE -->|"tailnet"| TS
  TS --> SSH
  TS -->|"tailscale serve --tcp=22001"| A
```

| 接続 | 方法 |
|---|---|
| ホストに入る | tailnet 名の 22 番。自宅からと同じ鍵で `dev-admin` として入る |
| PC から開発コンテナに入る | `rdet-<プロジェクト名>`。ホストに tailnet 名で入り、`dev-operator connect` でつなぐ |
| スマホから開発コンテナに入る、ファイルを SFTP で見る | tailnet 名の `22001`〜`22999`。ホストの SSH を通らずに、対象コンテナの `sshd` に届く |

- 接続の名前から経路がわかるようにする。ホストは、自宅から直接なら `oci-dev`、Tailscale を通るなら `ts-oci-dev`（tailnet での名前も同じ）とする。開発コンテナは、自宅から直接なら `rde-<プロジェクト名>`、Tailscale を通るなら `rdet-<プロジェクト名>` とする。慣習であり、`dev-operator` は `rde-` や `rdet-` で始まるプロジェクト名を拒まない。
- Tailscale はホストだけに入れる。tailnet に参加するための状態はホストの root だけが持ち、開発コンテナには置かない。
- ホストは人が一度 `tailscale up` でログインして参加させる。認証キーはリポジトリにも Object Storage にも置かない。
- SSH の認証は Tailscale SSH を使わず、今の `sshd` と鍵のままにする。tailnet に入れても、鍵がなければログインできない。
- `dev-operator` は、tailnet に参加済みのときだけ、プロジェクトを起動するたびにその SSH ポートを `tailscale serve --tcp` で tailnet の中に公開し、削除するときに公開をやめる。公開できなくてもプロジェクトは起動し、警告だけを出す。
- 開発コンテナから tailnet（`100.64.0.0/10`）への通信は、ホストの `raw` テーブルの PREROUTING で捨てる。tailscaled は起動のたびに FORWARD の先頭へ自分の許可ルールを入れるため、経路を決める前の段階で止める。
- 許可は Tailscale の管理画面のポリシーで絞る。自分の端末から `tag:dev-vm` の TCP 22 と `22001`〜`22999` と `23000` だけを許可し、`tag:dev-vm` からはどこへも許可しない。
- 自宅の `/32` からの TCP 22 の許可は、閉じずに恒久的に残す。自宅からは常に SSH で入り、Tailscale は外出先からの例外的な接続にだけ使う（[ADR 008](adr/008_keep-home-ssh-and-use-tailscale-outside.md)）。

### ファイルをブラウザで見る（Caddy）

VM に1つ置く Caddy のコンテナ `common-dev-viewer` が、全プロジェクトの `/workspace` の Markdown、HTML、画像、ソースコードを、読み取り専用で配る。スマホからは tailnet、ローカルの PC からは SSH トンネルを通って見る。 [ファイルをブラウザで見る仕組みの設計](05_viewer-design.md)

```mermaid
flowchart LR
  PHONE["スマホのブラウザ"]
  PC["ローカルの PC のブラウザ"]
  subgraph VM["OCI VM"]
    CADDY["common-dev-viewer<br/>127.0.0.1:23000"]
    W["各プロジェクトの workspace"]
  end
  PHONE -->|"tailnet"| CADDY
  PC -->|"SSH トンネル"| CADDY
  CADDY -->|"読み取り専用"| W
```

### 開発コンテナから GitHub への接続

`git` と `gh` は、VM に1つ置く nginx を通って GitHub につながる。nginx が、接続元のプロジェクトのトークンを付ける。トークンは開発コンテナに置かない。 [GitHub 設計](03_github-design.md)

## プロジェクト管理

開発コンテナは、公式の `ubuntu:24.04` を元にした共通イメージを使う。定義は `ansible/files/container/`、VM で動く管理処理（`dev-operator` など）は `ansible/files/host/` に置く。

| 分類 | イメージに含むもの |
|---|---|
| 接続と基本操作 | `openssh-server`、Git、`gh`、`sudo`、VS Code Remote - SSH に必要なツール |
| 開発ツール | Node.js 26、Python 3、Claude Code、Codex、Docker（Engine、Buildx、Compose） |
| シェルと端末 | zsh（ログインシェル）、tmux、vim |

シェル、エディタ、tmux の設定は `ansible/files/container/dotfiles/` で管理する。プラグインはイメージのビルド時に取得する。Claude Code と Codex は `developer` の `~/.local` に導入し、`sudo` なしで更新できる。
イメージは VM 上で Dockerfile からビルドし、VM と同じ CPU アーキテクチャで実行する。各コンテナの上限はメモリ 4 GiB、CPU 0.75 コア相当、PID 512 とする。VM のメモリは 6 GB なので、同時に重い作業をする開発コンテナは 1 つだけとする（[ADR 017](adr/017_raise-container-memory-limit.md)）。

`dev-operator` はホスト上で動く Python の CLI で、サブコマンドの引数に `argparse` を使う。`/srv/dev-data/projects.yaml` をマスター YAML とし、プロジェクト名をキーに、固定のランダム ID、SSH ポート、一括起動の対象を示す `autostart` を記録する。`dev-operator create` は `autostart: true` で登録し、コンテナを起動して接続名を表示する。`dev-operator list` では YAML の設定と実際の稼働状態を確認できる。

| コマンド | 動作 |
|---|---|
| `dev-operator start <名前>` / `stop <名前>` | 指定した開発コンテナを起動または停止する |
| `dev-operator start --all` | `autostart: true` のプロジェクトを起動する |
| `dev-operator stop --all` | 手動起動したものを含め、すべての開発コンテナを停止する |
| `dev-operator recreate <名前>` / `--all` | 現在の共通イメージでコンテナを作り直す。稼働状態、作業データ、開発ツールの状態、SSH ホスト鍵は保つ |
| `dev-operator update` | バケットから取得し、Ansible で共通イメージとホストの設定を更新する。稼働中のコンテナはそのまま動く |
| `dev-operator autostart <名前> on` / `off` | `autostart` を変更する。設定は次回の一括起動と VM 起動で使う |
| `dev-operator connect <接続名>` | 標準入出力を、対象の開発コンテナの `sshd` につなぐ。PC の SSH 設定の `ProxyCommand` が使う |
| `dev-operator viewer` | ファイルをブラウザで見るための Caddy を、今のマスター YAML で作り直す |
| `dev-operator github-token <名前>` / `github-list` | プロジェクトが使う GitHub のトークンを登録する、確かめる。[GitHub 設計](03_github-design.md) |
| `dev-operator delete <名前>` | コンテナと専用ネットワークを削除し、YAML のレコードを削除済みにする。保存した GitHub のトークンも消す。作業データ、開発ツールの状態、バックアップは保持する |

`start` と `stop` は稼働状態だけを操作する。

YAML の直接編集で新規登録と `autostart` の変更ができる。新規登録で省略された ID と SSH ポートは初回起動時に割り当て、YAML に保存する。起動時は YAML を検証し、プロジェクト名、ID、SSH ポートの重複や不正な値があれば、プロジェクトを起動する前にエラーを出す。コマンドによる YAML の書き込みは、検証済みのファイルとの置き換えで行う。削除済みのレコードは起動対象から外す。

開発ユーザーはコンテナ内の非 root ユーザー `developer` とする。`developer` はパスワードなしの `sudo` でコンテナ内の root としてパッケージを導入できる。導入した OS パッケージはコンテナの書き込み層に保存する。開発データとプロジェクト別の SSH ホスト鍵を分けて格納し、必要な SSH 設定と対象の作業ディレクトリを各コンテナにマウントする。公開鍵は、フォルダ `/etc/common-dev/ssh-keys/` を `/run/dev-ssh/keys/` に読み取り専用でマウントして渡す。ホストのカーネルは共有する。

### 開発コンテナの中の Docker

開発コンテナの中では、`docker` と `docker compose` を `sudo` なしで使える。動くのは、その開発コンテナ専用の Docker で、VM の Docker とは別のものである（[ADR 014](adr/014_run-docker-inside-with-sysbox.md)）。

```mermaid
flowchart LR
  subgraph VM["OCI VM"]
    HOST["VM の Docker"]
    subgraph A["開発コンテナ A（sysbox-runc）"]
      DA["A 専用の Docker"] --> CA["アプリ、DB など"]
    end
    subgraph B["開発コンテナ B（sysbox-runc）"]
      DB["B 専用の Docker"] --> CB["アプリ、DB など"]
    end
    HOST --> A
    HOST --> B
  end
```

- 開発コンテナは、VM に入れた Sysbox のランタイム `sysbox-runc` で動かす。中の root は、VM から見ると権限の無いユーザーになる。`--privileged` は付けず、VM の Docker のソケットも渡さない。
- 中の Docker は、開発コンテナの起動時に、エントリポイントが起動する。停止するときは、中のコンテナを先に停止する。そのために、停止を待つ時間を 30 秒にする。
- 開発コンテナの上限（メモリ、CPU、PID）には、中のコンテナの分も含まれる。
- 通信の遮断は、中のコンテナにも効く。中のコンテナの通信は、VM からは開発コンテナの通信として見える。
- 中の Docker のイメージ、コンテナ、名前付きボリュームは、ブートボリュームの `/var/lib/sysbox/` に置かれ、開発コンテナを作り直すと消える。残すデータは、`/workspace` の下のディレクトリをマウントして置く。

### AI 向けの共通の指示

どのプロジェクトの AI にも同じ指示を読ませる。書くのは、GitHub の使い方や、作り直すと消える場所など、開発環境の事実だけとする（[ADR 011](adr/011_share-one-instruction-file-with-agents.md)）。

| ツール | 読む場所 | 渡し方 |
|---|---|---|
| Claude Code | `/etc/claude-code/CLAUDE.md` | ホストの `/etc/common-dev/claude-code/` を、読み取り専用でマウントする |
| Codex | `~/.codex/AGENTS.md` | `/etc/claude-code/CLAUDE.md` へのシンボリックリンク |

Codex が自分で作るサンドボックスは使わない。共通イメージの `/etc/codex/config.toml` で、`sandbox_mode = "danger-full-access"` を既定にする。プロジェクトの `~/.codex/config.toml` があれば、そちらが優先される（[ADR 016](adr/016_disable-codex-sandbox.md)）。

Claude Code が、コミットと PR に自分の署名（`Co-Authored-By` など）を付けないようにする。設定は、指示と同じディレクトリの `/etc/claude-code/managed-settings.json` に置く。Claude Code の設定の中で最も優先されるので、プロジェクトごとには変えられない。

`~/.claude/CLAUDE.md` には何も置かず、利用者が自分の好みを書く場所として空けておく。

`dev-operator` は、コンテナを作るときにリンクを確かめる。無ければ作り、別のファイルか別の場所へのリンクがあれば、中身を残したままエラーで止まる。`recreate` では、今のコンテナを消す前に確かめる。指示の変更は、稼働中のコンテナにも届く。

## データと復旧

VM のブートボリュームは再作成できる構成とする。作業データとサービスの再開に必要な状態は、共有データ用ブロックボリュームにまとめる。

| 置き場所 | 内容 |
|---|---|
| ブートボリューム | OS、Docker、再生成できるイメージやキャッシュ、開発コンテナの中の Docker のデータ |
| `/srv/dev-data/projects/<ランダムID>/workspace/` | コンテナの `/workspace` にマウントする作業ツリー、未コミットの変更、必要な開発 DB |
| `/srv/dev-data/projects/<ランダムID>/claude/` | `/home/developer/.claude` にマウントする Claude Code の履歴、設定、認証情報 |
| `/srv/dev-data/projects/<ランダムID>/codex/` | `/home/developer/.codex` にマウントする Codex の履歴、設定、認証情報 |
| `/srv/dev-data/ssh-host-keys/<ランダムID>/` | 開発コンテナの SSH ホスト鍵 |
| `/srv/dev-data/github/` | プロジェクトごとの GitHub のトークン。[GitHub 設計](03_github-design.md) |
| `/srv/dev-data/projects.yaml` | プロジェクト名、ID、SSH ポート、一括起動の対象、削除済みのレコード |

`/srv/dev-data` はブートから独立した 1 個の OCI ブロックボリュームとする。プロジェクトの親ディレクトリはホストが管理し、各コンテナは自分の3つの子ディレクトリを個別に bind mount する。SSH セッションでは `CLAUDE_CONFIG_DIR` を Claude Code のマウント先に設定し、Codex の初期設定では認証情報をファイルに保存する。共有ボリュームの日次バックアップには、開発ツールの履歴と認証情報、GitHub のトークンも含まれる。データが破損した場合は別のボリュームへ復元し、必要なディレクトリを取り出す。

### VM の起動と再作成

- **停止した VM を起動する場合**。systemd は Docker と `/srv/dev-data` のマウントを待ち、GitHub 用の nginx を起動してから、`dev-operator start --all` で対象コンテナを起動する。
- **OS だけを入れ直す場合**。VM とその IP アドレス、データボリュームの接続は保ち、ブートボリュームだけを OS イメージから作ったものに置き換える。cloud-init が初回起動として動き、VM を作り直す場合と同じ構築をする。VM を作る空きが OCI に無くても行える。
- **VM を作り直す場合**。データボリュームと同じ可用性ドメインに VM を作り、ホストの設定と必要なイメージを定義から再現する。同じデータボリュームを付け直し、同じ規則でサービスを起動する。開発コンテナと専用ネットワークは、対象プロジェクトを起動する際に保存した ID と SSH ポートを使って復元する。Tailscale の参加状態はブートボリュームにあるので、人がもう一度 `tailscale up` で参加させ、`dev-operator start --all` で SSH ポートを公開し直す。

`dev-data.service` は OCI の固定デバイスパス `/dev/oracleoci/oraclevdb` に接続されたボリュームを `/srv/dev-data` にマウントする。初回の構築で明示的に許可されている場合に限り、対象が空であることを確認して ext4 で初期化する。初回のマウント成功後はホスト側の初期化許可を解除する。所定のボリュームを確認できない場合はサービスの起動を中断し、原因を記録する。

正常停止時は systemd が開発コンテナと GitHub 用の nginx を停止してから `/srv/dev-data` をアンマウントする。VM の削除や置き換えに伴うボリューム切り離しは、アンマウントを確認し、VM を正常停止してから行う。

## Terraform の管理範囲

OCI Resource Manager の `stateful` スタックが、コンパートメント、共有データボリューム、バックアップ設定を管理する。`stateless` スタックはネットワーク、VM、データボリュームのアタッチメントを管理する。Terraform の状態は Resource Manager がスタックごとに保持する。 [Terraform 設計](02_terraform-design.md)

VM の初回起動時に、Terraform が渡す `user_data` を使って cloud-init がホスト管理ユーザー `dev-admin`（公開鍵なし）と、バケットから取得して Ansible を実行する最小限の処理だけを置く。公開鍵、Docker、`dev-operator`、共通イメージなど、それ以外はすべて Ansible が反映する。

## 配布と更新

VM に置くファイルは、Object Storage の非公開バケット `bucket-rde-source` を経由して届ける。バケットには、ローカルの `ansible/` を、ファイルのまま置く。VM は自身の権限（インスタンスプリンシパル）で読み取る。設定を VM に届ける経路はこれだけで、SSH で直接送る経路は設けない。稼働中の VM と、バケットから作る新しい VM の内容をそろえるためである。開発コンテナからはインスタンスメタデータに接続できないため、この権限を使えない。

リポジトリでは、OCI 上に作るものを `terraform/`、VM の中に作るものを `ansible/` に置く。`ansible/` の中は、反映の手順（`site.yml`、`tasks/`）と、届ける中身（`files/`）に分ける。人が用意する公開鍵の一覧 `ansible/files/authorized_keys` は、Git に入れない。

```mermaid
flowchart LR
  REPO["ローカルの ansible/"] -->|"make sync"| BUCKET["bucket-rde-source"]
  BUCKET -->|"初回起動、dev-operator update"| APPLY["common-dev-apply"]
  APPLY -->|"ansible-playbook"| VM["/opt/common-dev"]
  VM -->|"docker build"| IMAGE["共通イメージ"]
  IMAGE -->|"create、recreate"| C["開発コンテナ"]
```

| 置き場所 | 内容 | 変更の反映 |
|---|---|---|
| `terraform/modules/dev_environment/bootstrap/` | cloud-init が置く `fetch.py` と `common-dev-apply`。`user_data` に入る | VM の置き換え |
| `ansible/` | 上記以外のすべて | `make sync` の後、`dev-operator update` |

`make apply` は、最初に必ず `make sync` を実行する。新しい VM が初回起動のときに、バケットの内容を取得できるようにするためである。仕組みの詳細は [Ansible 設計](04_ansible-design.md) にある。 [更新手順](../usage/07_update_environment.md)
