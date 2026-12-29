# プロジェクト管理

`dev-operator` は VM 上でプロジェクトを管理するコマンドです。作業を始める前に、ローカルのターミナルから `ssh oci-dev` でホストに入ります。ホストへの接続方法は[初回の SSH 接続](02_ssh_connection.md)を参照してください。

| 操作 | ホストで実行するコマンド |
|---|---|
| 作成 | `dev-operator create <プロジェクト名>` |
| 一覧 | `dev-operator list` |
| 起動 | `dev-operator start <プロジェクト名>` |
| 停止 | `dev-operator stop <プロジェクト名>` |
| 一括起動 | `dev-operator start --all` |
| 一括停止 | `dev-operator stop --all` |
| コンテナを作り直す | `dev-operator recreate <プロジェクト名>` または `--all` |
| 共通イメージとホストの処理を更新 | `dev-operator update`（[手順](07_update_environment.md)） |
| 一括起動の対象を設定 | `dev-operator autostart <プロジェクト名> on` または `off` |
| GitHub のトークンを確かめる | `dev-operator github-list`（[登録の手順](05_github.md)） |
| ファイルをブラウザで見る Caddy を作り直す | `dev-operator viewer`（[見る手順](04_development.md#作業中のファイルをブラウザで見る)） |
| 削除 | `dev-operator delete <プロジェクト名>` |

## プロジェクトを作る

ホストで実行します。ここでは `sample-project` をプロジェクト名に使います。

```sh
dev-operator create sample-project
```

コマンドはプロジェクトを `/srv/dev-data/projects.yaml` に登録し、専用の作業ディレクトリ、Claude Code と Codex の状態を保存するディレクトリ、ネットワーク、開発コンテナを用意します。名前は小文字・数字・ハイフンの1〜63文字で、先頭と末尾に英数字を使います。作成したプロジェクトは一括起動の対象に入り、起動後に SSH 設定が表示されます。起動処理でエラーが出たときは、原因を解消して同じ `create` を実行すると保存済みの割り当てを使います。

1. 表示された `Host sample-project` の設定を**ローカルの PC** の `~/.ssh/config` に追加します。プロジェクトへの SSH にも、ホストと同じ既存の秘密鍵を使います。既定以外の鍵を使う場合は、この設定にも同じ `IdentityFile` と `IdentitiesOnly yes` を追加します。
2. ローカルで `ssh sample-project` を実行して接続を確認します。
3. 接続できたら、[ターミナルや VS Code で開発](04_development.md)を始めます。

## プロジェクトを確認する

ホストで実行すると、プロジェクト名、稼働状態、一括起動の対象かどうか、保存先に使うランダム ID、SSH ポートを確認できます。

```sh
dev-operator list
```

作業を始める前に対象の稼働状態を確認したり、使っていないプロジェクトを探したりするときに使います。

## プロジェクトを起動・停止する

停止中のプロジェクトで作業を再開するには、ホストで起動します。起動後はローカルの PC から既存の SSH 設定で接続できます。

```sh
dev-operator start sample-project
```

しばらく使わないプロジェクトは、`/workspace` に作業を保存してから、ホストで停止します。

```sh
dev-operator stop sample-project
```

停止すると対象プロジェクトの SSH 接続と開発アプリが終了します。作業データと SSH 設定はそのまま使えます。停止中のプロジェクトを次回の VM 起動からも外す場合は、[一括起動の対象を設定](#一括起動の対象を設定する)してください。

## プロジェクトをまとめて起動・停止する

一括起動の対象になっているプロジェクトをまとめて起動します。

```sh
dev-operator start --all
```

すべての開発コンテナを停止するときは、作業を保存してから実行します。一括起動の対象外で手動起動したコンテナも停止します。

```sh
dev-operator stop --all
```

一括停止したあとも、次の一括起動や VM 起動では同じ設定に従ってプロジェクトが起動します。

## コンテナを作り直す

[共通イメージを更新](07_update_environment.md)した後は、既存のプロジェクトを作り直して反映します。コンテナは作成時のイメージを使い続けるため、停止と起動だけでは反映されません。作業を `/workspace` に保存してから、ホストで実行します。

```sh
dev-operator recreate sample-project
```

`--all` を指定すると、削除済み以外のすべてのプロジェクトが対象です。稼働中のコンテナは作り直した後に起動します。停止中のコンテナは削除だけ行い、次の起動で新しいイメージから作ります。

| 残るもの | 消えるもの |
|---|---|
| `/workspace`、`~/.claude`、`~/.codex`、SSH 設定とホスト鍵 | `apt` などで追加したパッケージ、上記以外のホームディレクトリの内容（zsh の履歴、コンテナ内で更新したツールなど）、中の Docker のイメージ・コンテナ・名前付きボリューム |

`~/.codex/AGENTS.md が、共通の指示…へのリンクではありません` と表示されたときは、コンテナはそのまま残っています。そのファイルに書いた内容を `/workspace` の `AGENTS.md` などに移し、表示されたホスト側のファイルを `sudo rm` で消してから、同じコマンドを実行します。

## 一括起動の対象を設定する

次のコマンドで `sample-project` を対象から外します。対象に加えるときは `on` を指定します。設定は `start --all` と VM 起動時に共通で使います。設定を切り替えた時点では、稼働中のコンテナは動き続けます。

```sh
dev-operator autostart sample-project off
```

## マスター YAML を直接編集する

ホストで `sudoedit /srv/dev-data/projects.yaml` を実行すると、一括起動の対象を切り替えたり、新しいプロジェクトを登録したりできます。`autostart` を `true` にすると対象に入り、`false` にすると個別に起動できます。CLI 操作の合間に編集します。

```yaml
projects:
  sample-project:
    id: "a8d4c2e719f0"
    ssh_port: 22001
    autostart: true
  topic-project:
    autostart: false
```

新規登録の `topic-project` のように `id` と `ssh_port` を省略すると、初回起動時に割り当てられ、同じ YAML に保存されます。既存の `id` と `ssh_port` は作業ディレクトリと SSH 接続に使うため、そのままにします。編集した設定は次の個別起動、一括起動、VM 起動で読み込まれます。新規登録したプロジェクトの SSH 設定は `dev-operator start topic-project` で表示できます。ブラウザで見るファイルの一覧にも出すには、起動したあとに `dev-operator viewer` を実行します。

## プロジェクトを削除する

対象の開発を終えたら、ホストで一覧を確認してから、削除するプロジェクト名を指定します。

```sh
dev-operator list
dev-operator delete sample-project
```

コンテナと専用ネットワークが削除され、マスター YAML のレコードが削除済みとして記録されます。作業データ、Claude Code と Codex の履歴・設定・認証情報、バックアップは残ります。VM に登録した GitHub のトークンは消えます。GitHub 側では有効なままなので、[設定ページで削除](05_github.md#pat-を変えるやめる)します。別のプロジェクトを作成するときは新しい名前を指定します。不要になった接続名は、ローカルの `~/.ssh/config` から該当する `Host` 項目を整理できます。
