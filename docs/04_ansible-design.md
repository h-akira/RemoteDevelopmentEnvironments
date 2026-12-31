# 04. Ansible 基本設計

Ansible は、OCI 上の開発 VM の中で、管理用 SSH と開発コンテナ用の公開鍵、ホスト設定、共通イメージを反映する。初回起動と日常の更新で、同じ入口と同じ playbook を使う。

## 構成と責任分界

```mermaid
flowchart LR
  Local["ローカルの ansible/<br/>site.yml tasks/ files/"] -->|"make sync"| Bucket["bucket-rde-source<br/>ファイルをそのまま置く"]
  Cloud["初回: cloud-init"] --> Apply["common-dev-apply"]
  SSH["日常: 管理用 SSH から sudo"] --> Apply
  Bucket -->|"VM の権限で全部取得"| Apply
  Apply --> Playbook["ansible/site.yml"]
  Playbook --> Keys["管理用と開発コンテナ用の公開鍵"]
  Playbook --> Host["ホスト設定・共通イメージ"]
```

| 担当 | 管理対象と権限 |
|---|---|
| バケット `bucket-rde-source` | 配布物の正。`ansible/` を、ローカルと同じパスのファイルのまま置く。バージョニングを有効にし、前のバージョンを自動で消す設定は入れない。作成と VM の読み取り権限は Terraform の `stateful` が管理する |
| `make sync` | ローカルのファイルをバケットへ `oci os object sync --delete` で置く。ローカルに無いオブジェクトは削除する（前のバージョンはバケットに残る）。`ansible/files/authorized_keys` が無いか空なら、バケットに触らずに止まる。`make apply` は、最初に必ず `make sync` を実行する |
| Terraform の `stateless` | VM とネットワークを管理する。VM の `user_data` には cloud-init の設定だけを渡す。バケットの中身は管理しない |
| VM 内の cloud-init | 初回起動のときだけ、下の「cloud-init が置くもの」を置き、`common-dev-apply` を1回実行する |
| `common-dev-apply` | バケットの全部を取得し、`ansible/site.yml` を実行する |
| VM 内の Ansible | 公開鍵、ホストのパッケージ・ファイル・サービス、共通イメージ、データボリュームのマウント、GitHub 用の nginx と Caddy の起動を反映する。cloud-init が置いたものには触らない |

バケットへの書き込み権限は、VM の root 権限に等しい。VM が取得したファイルを root で実行するためである。

`ansible/` の中の責務は、次のとおり。

| 置き場 | 内容 | VM での配置先 |
|---|---|---|
| `site.yml`、`tasks/`、`requirements.txt` | 反映の手順と、Ansible のバージョン | 取得先の `/opt/common-dev-staging` から実行する |
| `files/host/` | `dev-operator`、ホストのスクリプト、systemd のユニット、nginx の設定 | `/opt/common-dev/host/` |
| `files/container/` | 共通イメージの定義 | `/opt/common-dev/container/` |
| `files/claude-code/` | AI 向けの共通の指示 `CLAUDE.md` と、Claude Code の共通の設定 `managed-settings.json` | `/etc/common-dev/claude-code/`。開発コンテナがこのディレクトリをマウントする |
| `files/viewer/` | ファイルをブラウザで見るための Caddy の設定と、Markdown のページの HTML・CSS・JavaScript | `/etc/common-dev/viewer/`。Caddy のコンテナがこのディレクトリをマウントする |
| `files/authorized_keys` | 接続する端末の公開鍵の一覧。Git に入れない | 下の「公開鍵の管理」 |

## cloud-init が置くもの

VM の作り直しまで変えられないので、最小限で汎用的な内容に保つ。

| 置くもの | 内容 |
|---|---|
| `dev-admin` | 管理用ユーザー。パスワードなしの `sudo` を持つ。公開鍵は持たせない |
| `/etc/common-dev/source.env` | バケットの名前空間と名前 |
| `/usr/local/lib/common-dev/fetch.py` | インスタンスプリンシパルでバケットの全オブジェクトを取得する。権限の反映が済むまで、一定の回数まで再試行する |
| `/usr/local/sbin/common-dev-apply` | 下の3つの処理をする入口 |
| 初回に1回実行する指示 | `common-dev-apply` を呼ぶ |

公開鍵、ホスト設定、イメージの定義、Ansible のバージョンの更新は、すべてバケットから Ansible が置く。

## 反映の流れ

`common-dev-apply` がするのは、次の3つだけである。排他ロックを取り、別の更新処理が動いている間は実行しない。ロケールは `C.UTF-8` に固定する。SSH クライアントは端末のロケールを渡し、Ansible は、ホストに無いロケールでは起動しない。

1. 共通の venv `/usr/local/lib/common-dev/env` が無いときだけ、作って、固定のバージョンの `ansible-core` と OCI SDK を入れる。
2. バケットの全部を `/opt/common-dev-staging` に取得する。
3. `ansible-playbook` で `/opt/common-dev-staging/ansible/site.yml` をローカル接続で実行する。引数は、共通イメージの `docker build` に渡す。

`site.yml` は、次の順に実行する。

| 順 | 内容 |
|---|---|
| 1 | 公開鍵の検証と配置。新規 VM の管理用 SSH は、ここが成功してから使える |
| 2 | ホストのパッケージ、Docker とその設定、Sysbox と自動の再起動の除外、`dev-operator` の Python パッケージ、メタデータへの通信の遮断 |
| 3 | 共通イメージのビルド |
| 4 | `/opt/common-dev` の切り替え、systemd のユニットと `dev-operator` のラッパー、AI 向けの共通の指示、Caddy の設定、`tailscaled` の有効化 |
| 5 | データボリュームのマウント |
| 6 | GitHub 用の nginx の起動。ユニットか nginx の設定が変わったときは再起動する |
| 7 | プロジェクトの起動と、ファイルをブラウザで見るための Caddy の作り直し |
| 8 | `ansible/requirements.txt` に合わせた `ansible-core` と OCI SDK のバージョン。実行中の `ansible-core` を置き換えうるので、最後に行う |

- イメージのビルドに成功してから `/opt/common-dev` を切り替える。ビルドに失敗したときは、それまでのファイルとイメージが残る。切り替えは、`files/` の内容を別の名前にコピーしてから、名前を入れ替えて行う。`/opt/common-dev-staging` は実行中の playbook の置き場なので、移動も削除もしない。次の `common-dev-apply` が、取得の前に消す。
- 共通イメージが変わったかどうかは、イメージの ID ではなく、レイヤーの一覧で判定する。イメージの ID は、すべてのレイヤーがキャッシュされていても、ビルドのたびに変わりうる。
- 同じ内容で再実行しても、設定とサービスは変わらない。
- Docker の設定 `/etc/docker/daemon.json` は、Sysbox より先に置く。Sysbox のインストーラーは、足りない設定を自分で足す。その値は GitHub 用の nginx のネットワークと重なり、反映に Docker の再起動も要る。
- Sysbox は、バージョンとハッシュを固定して、VM に直接取得する。バージョンを変えると、稼働中の開発コンテナが止まる。
- Ubuntu の自動更新のあとにサービスを再起動する `needrestart` の対象から、Sysbox を外す（`/etc/needrestart/conf.d/common-dev.conf`）。Sysbox が再起動すると、稼働中の開発コンテナは作り直すまで正しく動かない。更新したライブラリは、VM を再起動したときに Sysbox に反映される。
- パッケージは、インストール済みのものを更新しない。`docker.io` の更新は稼働中の開発コンテナを再起動し、`tailscale` の更新は tailnet の接続を切るためである。
- Caddy のコンテナは、変更が無くても毎回作り直す。Caddy のページが使う Mermaid は、バケットを通さず、VM に直接取得する。 [ファイルをブラウザで見る仕組みの設計](05_viewer-design.md)
- データボリュームの初期化は、Terraform がインスタンスのメタデータで渡す許可に従う。許可は、初回のマウントの前にだけ読む。
- 初回の失敗が公開鍵の配置より前なら、管理用 SSH が使えない。起動ログ（`/var/log/cloud-init-output.log`）で原因を調べ、バケットを直して VM を作り直す。配置より後の失敗は、管理用 SSH から調べて `sudo common-dev-apply` をやり直す。

## 実行環境

Ansible は、`dev-operator` と共通の venv `/usr/local/lib/common-dev/env` に pip で入れる。Ubuntu 24.04 の `apt` の `ansible-core` は 2.16.3 で古い。venv はホストの Python で作る。Ansible のモジュールは `/usr/bin/python3` で実行し、`apt` モジュールに必要な `python3-apt` を使う。

最初のバージョンは、cloud-init が置く `common-dev-apply` に固定する。以降は、バケットの `ansible/requirements.txt` を正として、Ansible が更新する。

## 公開鍵の管理

人が用意した `ansible/files/authorized_keys` を、バケットにそのまま置く。Git には入れない。管理用 SSH と全開発コンテナで、同じ一覧を使う。

| 配置先 | 内容 |
|---|---|
| `/home/dev-admin/.ssh/authorized_keys`（`0600`） | 管理用 SSH の公開鍵 |
| `/etc/common-dev/ssh-keys/authorized_keys`（`0644`） | 開発コンテナが読む公開鍵。ディレクトリは `0755` |

- 配置の前に、`ssh-keygen -l -f` でファイルを検証する。無い・空・不正なときは、そこで止まり、今の鍵を保つ。
- 開発コンテナは、ディレクトリ `/etc/common-dev/ssh-keys/` を、`/run/dev-ssh/keys/` に読み取り専用でマウントする。Ansible はファイルを新しいファイルに置き換える。ファイル単体のマウントは、置き換える前のファイルを見続けるので使わない。ディレクトリなら、稼働中のコンテナにも新しい内容が届く。マウントの数は変わらない。
- コンテナの `sshd` は、起動の指定 `AuthorizedKeysFile` で `/run/dev-ssh/keys/authorized_keys` だけを読む。`~/.ssh/authorized_keys` は読まない。この指定はイメージのエントリポイントにあり、コンテナを起動し直しても変わらない。コンテナの `~/.ssh` は、各コンテナ専用でマウントしない。
- 公開鍵は全コンテナ共通で、コンテナ単位で足す手段は無い。
- 鍵を入れ替えるときは、新旧の鍵を一緒に置き、新しい鍵で入れることを確かめてから、古い鍵を外す。

## 参考資料

- [OCI CLI の `oci os object sync`](https://docs.oracle.com/en-us/iaas/tools/oci-cli/latest/oci_cli_docs/cmdref/os/object/sync.html)（`--delete`、`--src-dir` を OCI CLI 3.97.1 のヘルプで確認、2026-12-19）
- [OCI の `oci_objectstorage_bucket` の `versioning`](https://github.com/oracle/terraform-provider-oci/blob/v9.15.0/website/docs/r/objectstorage_bucket.html.markdown)（プロバイダー 9.15.0、2026-12-19 確認）
- [OCI Object Storage のポリシー](https://docs.oracle.com/en-us/iaas/Content/Identity/Reference/objectstoragepolicyreference.htm)（2026-12-14 確認）
- [cloud-init の初回処理](https://docs.cloud-init.io/en/latest/reference/modules.html#runcmd)（2026-12-14 確認）
- [Ansible のローカル実行](https://docs.ansible.com/projects/ansible/latest/collections/ansible/builtin/local_connection.html)（2026-12-14 確認）
- [Ubuntu noble の `ansible-core`](https://packages.ubuntu.com/noble/ansible-core)（2026-12-17 確認）
- [Docker のバインドマウント](https://docs.docker.com/engine/storage/bind-mounts/)
