# 開発コンテナでの作業

ここは、クラウドの VM の上にある、プロジェクト専用の開発コンテナである。

## GitHub

- リポジトリの URL は `https://github.com/<所有者>/<リポジトリ>.git` と書く。`git@github.com:` で始まる SSH の URL は使えない。
- `git remote -v` に `http://github.com/` と表示されるのは正常なので、直さない。
- GitHub のトークンは、コンテナの外の nginx が付ける。`gh auth login` をしない。トークンを探さない。人にトークンを求めない。
- `No GitHub token is registered` や認証エラーが出たら、GitHub の操作を止めて、ローカルの PC で `make github-token PROJECT=<プロジェクト名>` を実行するよう人に頼む。

## 残るものと消えるもの

- コンテナを作り直しても残るのは、`/workspace`、`~/.claude`、`~/.codex` だけである。
- `apt` で入れたパッケージなど、ほかの場所に置いたものは消える。

## 使える量

- メモリは 2 GB、CPU は 0.75 個分まで。
