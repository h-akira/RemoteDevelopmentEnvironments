# 開発コンテナでの作業

ここは、クラウドの VM の上にある、プロジェクト専用の開発コンテナである。

## GitHub

- リポジトリの URL は `https://github.com/<所有者>/<リポジトリ>.git` と書く。`git@github.com:` で始まる SSH の URL は使えない。
- `git remote -v` に `http://github.com/` と表示されるのは正常なので、直さない。
- GitHub のトークンは、コンテナの外の nginx が付ける。`gh auth login` をしない。トークンを探さない。人にトークンを求めない。
- `No GitHub token is registered` や認証エラーが出たら、GitHub の操作を止めて、ローカルの PC で `make github-token PROJECT=<プロジェクト名>` を実行するよう人に頼む。

## Docker

- `docker` と `docker compose` を、`sudo` なしで使える。このコンテナ専用の Docker で、ほかのプロジェクトには影響しない。
- 公開したポートには、このコンテナの中から `localhost` でつながる。
- 起動しないときは `/var/log/dockerd.log` を見る。

## 残るものと消えるもの

- コンテナを作り直しても残るのは、`/workspace`、`~/.claude`、`~/.codex` だけである。
- `apt` で入れたパッケージなど、ほかの場所に置いたものは消える。Docker のイメージ、コンテナ、名前付きボリュームも消える。残したいデータは、`/workspace` の下のディレクトリをマウントして置く。

## 使える量

- メモリは 4 GB、CPU は 0.75 個分まで。この範囲では自由に使ってよい。VS Code、AI、Docker で動かすコンテナの分も含む。
- メモリの上限は `/sys/fs/cgroup/memory.max`、使用量は `/sys/fs/cgroup/memory.stat` の `anon` で見る。`free` は VM 全体の量を表示するので、使わない。
- メモリが上限に近づくと、エラーにならずに VM 全体が遅くなり、人の SSH が切れることがある。
