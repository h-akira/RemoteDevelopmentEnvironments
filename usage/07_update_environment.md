# VM を入れ替えずに更新する

開発コンテナのツールや設定、ホストの設定、公開鍵は、VM を動かしたまま更新できます。ローカルのファイルをバケットに置き（`make sync`）、VM がバケットから取得して Ansible で反映します。

| 変えたいもの | 編集する場所 | 反映方法 |
|---|---|---|
| 開発コンテナのツール、zsh・vim・tmux の設定 | `ansible/files/container/` | このページの手順 |
| `dev-operator` などホストの処理、ホストの設定の Ansible | `ansible/files/host/`、`ansible/tasks/` | このページの手順 1〜3 |
| AI 向けの共通の指示 | `ansible/files/claude-code/CLAUDE.md` | このページの手順 2・3。稼働中の開発コンテナにも届き、AI は次に起動したときに読む |
| Claude Code の共通の設定（コミットと PR に署名を付けないなど） | `ansible/files/claude-code/managed-settings.json` | このページの手順 2・3。稼働中の開発コンテナにも届く |
| ブラウザでファイルを見るときの表示（Caddy の設定、Markdown の見た目） | `ansible/files/viewer/` | このページの手順 2・3 |
| SSH 公開鍵の追加と削除 | `ansible/files/authorized_keys` | [端末の公開鍵を登録する](08_tailscale.md#端末の公開鍵を登録する) |
| Claude Code、Codex などを新しいバージョンにする | なし | [ツールを最新バージョンにする](#ツールを最新バージョンにする) |
| VM の形状、OS イメージ、cloud-init（`bootstrap/`） | `terraform/` | [VM の置き換え](06_vm_operation.md#vm-を削除置き換えする) |

## 更新の手順

### 1. ローカルで編集して確認する

`ansible/` を編集し、リポジトリ直下でイメージを作れることを確認します。

```sh
docker build -t rde-workspace:preview ansible/files/container
```

### 2. 配布元に反映する

ローカルで実行します。[OCI へのログイン](01_environment_setup.md#1-oci-にログインして設定を用意する)が要ります。

```sh
make sync
```

`ansible/` を、バケット `bucket-rde-source` に置きます。公開鍵の一覧 `ansible/files/authorized_keys` が無いか空なら、何もせずに止まります。ローカルに無くなったファイルは、バケットからも消えます（前のバージョンはバケットに残ります）。この時点では、バケットのファイルが変わるだけです。VM と開発コンテナには影響しません。

### 3. ホストを更新する

`ssh oci-dev` でホストに入り、実行します。

```sh
dev-operator update
```

バケットのファイルをすべて取得し、Ansible で公開鍵、ホストの設定、共通イメージを反映します。同じ内容で実行し直しても、何も変わりません。動いている開発コンテナは、そのまま使えます。ブラウザでファイルを見る Caddy だけは毎回作り直すので、1秒ほど開けなくなります。ビルドに失敗した場合は、それまでのファイルとイメージが残ります。原因を直し、手順 2 からやり直します。

### 4. プロジェクトに反映する

既存のコンテナは作成時のイメージを使い続けます。作業を `/workspace` に保存し、都合のよいときにホストで作り直します。作り直す間、対象プロジェクトの SSH 接続と開発アプリは終了します。

```sh
dev-operator recreate sample-project
```

すべてのプロジェクトに反映するには `dev-operator recreate --all` を使います。残るものと消えるものは[コンテナを作り直す](03_project_management.md#コンテナを作り直す)を参照してください。新しく作るプロジェクトは、最初から更新後のイメージを使います。

## ツールを最新バージョンにする

通常の更新では、変わっていない部分のビルド結果を再利用します。Claude Code や Codex などを新しいバージョンで入れ直すには、ホストで次を実行します。ローカルでの編集と `make sync` は不要です。

```sh
dev-operator update --no-cache
```

すべて取得し直すため、通常の更新より時間がかかります。完了後に[プロジェクトに反映](#4-プロジェクトに反映する)します。

## 元に戻す

`ansible/` を Git で前の内容に戻し、同じ手順で更新します。

## うまくいかないとき

| 状況 | 対応 |
|---|---|
| `dev-operator` がない（初回設定が途中で失敗した） | ホストで `sudo common-dev-apply` を実行する。途中まで済んだ処理があっても再実行できる。原因は `/var/log/cloud-init-output.log` で調べる |
| `Waiting for access to the source bucket` が続く | VM の読み取り権限が有効になるのを待っている。環境を作った直後は時間がかかることがある |
| 開発コンテナで `Transport endpoint is not connected` と出る、`dev-operator` が `Docker の exec に失敗しました` と出す | 稼働中に Sysbox が再起動した可能性がある。ホストの `systemctl show -p ActiveEnterTimestamp sysbox-mgr` が、開発コンテナの起動より後なら当てはまる。`dev-operator recreate <プロジェクト名>` で作り直す。[消えるもの](03_project_management.md#コンテナを作り直す)がある。先に停止していた場合は、続けて `dev-operator start <プロジェクト名>` を実行する |
| ディスクの空きが足りない | `df -h /` と `sudo docker system df` で確認する。古いイメージは、それを使うコンテナを `recreate` した後、次の更新で削除される |
