# 開発コンテナで GitHub を使う

開発コンテナの中の AI は、GitHub の非公開リポジトリに push し、PR を作れます。人は、PC やスマホのブラウザで、いつもの GitHub の画面から差分を見ます。

使うには、プロジェクトごとに、リポジトリと権限を絞ったトークン（fine-grained personal access token。以下 PAT）を1つ登録します。PAT は VM の nginx が付けるので、AI には見えません。

> **AI が自由に書き換えてよいリポジトリだけを割り当ててください。** AI は、`main` への push や履歴の書き換えもできます。CI/CD で本番に反映するリポジトリは割り当てず、AI 用の別のリポジトリで作業し、人が本番用に反映します。

## PAT を登録する

使うリポジトリを、先に GitHub に作っておきます。既存の非公開リポジトリも使えます。プロジェクトは、先に [`dev-operator create`](03_project_management.md#プロジェクトを作る) で作っておきます。

1. ローカルの PC で、リポジトリ直下から実行します。

   ```sh
   make github-token PROJECT=sample-project
   ```

2. ブラウザで開いた発行ページで、**Repository access** の **Only select repositories** を選び、このプロジェクトで使うリポジトリを選びます。名前、期限（365 日）、権限（Contents と Pull requests の書き込み）は入力済みです。organization のリポジトリを使うときは、**Resource owner** も選びます。
3. **Generate token** を押し、表示された `github_pat_` で始まる文字列をコピーします。
4. ターミナルに戻って貼り付け、Enter を押します。貼り付けた文字は表示されません。代わりに、受け取った文字数と末尾の4文字が表示されるので、コピーした PAT と見比べます。
5. この PAT で触れる非公開リポジトリが表示されます。選んだものだけが並んでいれば、`y` と答えます。

稼働中のプロジェクトにも、すぐに反映されます。1つの PAT で選べるのは、同じ所有者のリポジトリだけです。

## 開発コンテナから使う

[対象コンテナへ接続](04_development.md)し、いつもの `https://github.com/` の URL をそのまま使います。ログインは要りません。

```sh
cd /workspace
git clone https://github.com/<所有者>/<リポジトリ>.git
```

PR は、リポジトリのディレクトリで `gh pr create` を実行して作ります。複数のリポジトリがあるときも、`gh` は今いるディレクトリのリポジトリを使います。

コミットの名前とメールアドレスは、プロジェクトごとに `git config --global user.name` と `user.email` で設定します。コンテナを作り直すと消えるので、残したいときは `--global` を付けずに、リポジトリごとに設定します。

`git remote -v` には `http://github.com/` と表示されます。`http` なのは VM の中の nginx までで、GitHub までは HTTPS で送られます。`git@github.com:` で始まる SSH の URL は使えません。

## 登録した PAT を確かめる

プロジェクトごとに、状態、期限、触れる非公開リポジトリを表示します。

| 実行する場所 | コマンド |
|---|---|
| ローカルの PC | `make github-list` |
| ホスト | `dev-operator github-list` |

## PAT を変える、やめる

| やりたいこと | 方法 |
|---|---|
| 使うリポジトリを足す、外す | GitHub の [PAT の設定ページ](https://github.com/settings/personal-access-tokens)で、対象の PAT のリポジトリを選び直す。登録し直さなくてよい |
| 期限が切れる前に、新しい PAT に替える | `make github-token PROJECT=<プロジェクト名>` をもう一度実行する。`y` と答えるまで、前の PAT が残る。替えたあと、前の PAT を GitHub の設定ページで削除する |
| すぐに使えなくする | GitHub の設定ページで PAT を削除する |
| プロジェクトを削除する | `dev-operator delete` が、VM の PAT も消す。GitHub の PAT は残るので、設定ページで削除する |

## うまくいかないとき

| 状況 | 対応 |
|---|---|
| `gh` が `No GitHub token is registered for this project` と表示する | PAT を登録する。登録済みなら、ホストで `dev-operator start <プロジェクト名>` を実行する |
| `Repository not found`、`Not Found`（404） | PAT で選んだリポジトリに入っていない。`make github-list` で確かめる |
| `Bad credentials`（401）、`Authentication failed` | PAT の期限切れか、GitHub で削除されている。登録し直す。この間は、公開リポジトリの clone も失敗する |
| `gh` が `/run/github-proxy.sock` に接続できない | ホストで `dev-operator stop <プロジェクト名>` のあと、`dev-operator start <プロジェクト名>` を実行する |
| `dev-operator` が「GitHub 用の nginx につなげませんでした」と警告する | プロジェクト自体は使える。ホストで `systemctl status dev-github-proxy` と `sudo journalctl -u dev-github-proxy` を確認し、直したら `dev-operator start <プロジェクト名>` を実行する |
