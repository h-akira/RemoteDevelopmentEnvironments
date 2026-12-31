# プロジェクトで開発する

開発コンテナには、`rde-<プロジェクト名>` という名前で入ります。以下では `rde-sample-project` に接続します。外出先の PC から Tailscale を通るときは、`rdet-sample-project` に読み替えます。停止中の場合は、先に[ホストでプロジェクトを起動](03_project_management.md#プロジェクトを起動停止する)します。

## VS Code で開く

1. ローカルの VS Code に **Remote - SSH** 拡張機能を入れます。
2. コマンドパレットの `Remote-SSH: Connect to Host...` を選び、`rde-sample-project` と入力します。`Host rde-*` は1つずつの名前を持たないので、一覧には出ません。
3. 接続先でフォルダー `/workspace` を開きます。VS Code のターミナルも接続先の開発コンテナで開きます。

拡張機能は接続先の開発コンテナに入るので、プロジェクトごとに要ります。どのプロジェクトでも使うものは、ローカルの VS Code の設定に書いておくと、接続したときに自動で入ります。コマンドパレットの `Preferences: Open User Settings (JSON)` で開くファイルに、拡張機能の ID を書きます。

```json
"remote.SSH.defaultExtensions": [
  "anthropic.claude-code"
]
```

ID は、VS Code の拡張機能の詳細画面で確かめられます。この設定は PC ごとに要ります。開発コンテナを作り直すと拡張機能は消えますが、次に接続したときに入り直します。拡張機能が使うメモリも、[開発コンテナの上限](#docker-を使う)に含まれます。詳しくは [VS Code の公式文書](https://code.visualstudio.com/docs/remote/ssh#_always-installed-extensions)を見てください。

ターミナルだけで作業する場合は、ローカルで `ssh rde-sample-project` を実行します。接続後は `cd /workspace` で作業ディレクトリに移動します。

作業ファイルは `/workspace` に置きます。[GitHub を使う場合](05_github.md)も、作業ツリーを `/workspace` 配下に置きます。

## 最初から使えるツール

Node.js、npm、Python 3（`venv`、`pip`）、Claude Code、Codex、Docker、Git、`gh`、vim、tmux が入っています。ログインシェルは zsh です。

| 対象 | 設定の概要 |
|---|---|
| zsh | プロンプトは Powerlevel10k。`Ctrl-R` で履歴検索 |
| tmux | プレフィックスは `Ctrl-q`。`プレフィックス` → `\` / `-` で画面分割 |
| vim | `Ctrl-n` でファイルブラウザ、`Tab` でキーワード補完。補助的な編集向けで、LSP は含まない |

プロンプトの記号が崩れる場合は、**ローカルの端末**のフォントを Nerd Font（[Powerlevel10k の推奨フォント](https://github.com/romkatv/powerlevel10k#fonts)）にします。zsh の履歴はシェルを終了したときに保存され、コンテナや VM を停止・再開しても残ります。開いたままのシェルの履歴は停止時に失われることがあり、コンテナを作り直すとすべて消えます。

## OS パッケージを入れる

開発コンテナに `developer` で SSH 接続し、必要な Ubuntu パッケージをインストールします。`sudo` はパスワード入力なしで実行できます。

```sh
sudo apt update
sudo apt install tree hostname
```

導入したパッケージは、同じコンテナを停止・再開しても残ります。コンテナや VM を作り直すと共通イメージから起動するため、追加パッケージは入れ直します。再構築時にも使う導入手順は `/workspace` に保存します。どのプロジェクトでも使うものは、[共通イメージに追加](07_update_environment.md)します。

## Docker を使う

開発コンテナの中で、`docker` と `docker compose` を、いつもの PC と同じように使えます。`sudo` は要りません。動くのはこのプロジェクト専用の Docker なので、コンテナやイメージをまとめて消しても、ほかのプロジェクトには影響しません。

```sh
cd /workspace/<リポジトリ>
docker compose up -d
```

公開したポートは、[開発アプリと同じ方法](#開発アプリをローカルで開く)で、ローカルのブラウザから開けます。

- **消えるもの**：コンテナを作り直すと（`dev-operator recreate`、VM の作り直し）、中の Docker のイメージ、コンテナ、名前付きボリュームは消えます。停止と再開では残ります。データベースの中身などを残したいときは、名前付きボリュームではなく、`./data:/var/lib/postgresql/data` のように `/workspace` の下のディレクトリをマウントします。
- **使える量**：メモリ 4 GB、CPU 0.75 個分の上限に、VS Code、AI、Docker で動かすコンテナの分も含まれます。テストやデータベースなどの重い作業は、同時に 1 つのプロジェクトだけにします。VM のメモリは 6 GB で、2 つ分の上限には足りないためです。メモリが上限に近づくと、VM 全体の動きが遅くなり、ほかの開発コンテナも含めて SSH が切れることがあります。上限を超えると、コンテナの中のプログラムが強制的に終了することもあります。
- **動かないとき**：`docker info` でエラーが出たら、開発コンテナの `/var/log/dockerd.log` を見ます。それでもわからなければ、開発コンテナを[作り直します](03_project_management.md#コンテナを作り直す)。

## Claude Code と Codex を使う

`claude` と `codex` を `/workspace` で起動し、プロジェクトごとに初回ログインします。`~/.claude` と `~/.codex` は、それぞれプロジェクト専用の保存先です。ログイン後は、Claude Code なら `claude --resume`、Codex なら `codex resume` で過去の会話を選べます。

同じ共有ボリュームでコンテナや VM を再作成すると、会話履歴、設定、ファイルに保存した有効なログインを引き継げます。ログインが失効した場合は再認証します。認証ファイルは各ツールの保存先に置き、Git の作業ツリーは `/workspace` に置きます。

どちらのツールが実行するコマンドも、開発コンテナの中ならどこでも読み書きできます。ほかのプロジェクトと VM には届きません。Codex 自身のサンドボックスは開発コンテナの中では動かないので、使わない設定（`sandbox_mode = "danger-full-access"`）を既定にしています。`~/.codex/config.toml` に別の値を書くと、そちらが優先されます。

Claude Code は、コミットと PR に自分の署名（`Co-Authored-By` など）を付けません。全プロジェクト共通の設定で止めてあり、プロジェクトごとには変えられません。

どちらのツールも、GitHub の使い方や、作り直すと消える場所などを書いた共通の指示を、最初から読みます。自分で指示を足すときは、次の場所に書きます。

| 書きたいこと | 場所 |
|---|---|
| そのリポジトリでの決まり | リポジトリの `CLAUDE.md`（Claude Code）、`AGENTS.md`（Codex） |
| Claude Code への自分の好み | `~/.claude/CLAUDE.md` |
| すべてのプロジェクトに共通の指示 | [共通の指示を変える](07_update_environment.md) |

`~/.codex/AGENTS.md` は共通の指示へのリンクなので、書き換えません。`~/.codex/AGENTS.override.md` を作ると、Codex は共通の指示を読まなくなります。

## 開発アプリをローカルで開く

VS Code でも、ターミナルだけでも開けます。どちらも、アプリはコンテナの中だけで待ち受けていれば足ります。

### VS Code で開く

1. 開発コンテナでアプリを起動し、待ち受けポートを確認します。ここでは 8080 番を例にします。
2. VS Code の「ポート」ビューで、コンテナの 8080 番を転送します。
3. 「ポート」ビューに表示されたローカルの URL をブラウザで開きます。ローカルの 8080 番が使用中なら、VS Code が割り当てたポートを使います。

複数のプロジェクトを同時に開く場合も、各コンテナでは同じ 8080 番を使えます。ブラウザでは、各 VS Code ウィンドウに表示されたローカルの URL を開いてください。

### ターミナルだけで開く

開発コンテナでアプリを起動してから、ローカルの PC のリポジトリ直下で実行します。

```sh
make tunnel PROJECT=rde-sample-project PORT=8080
```

動いている間、ローカルのブラウザで `http://localhost:8080/` を開けます。終わるときは `Ctrl+C` を押します。裏では、次と同じ SSH トンネルを張っています。リポジトリの無い PC では、これを直接実行します。

```sh
ssh -N -L 8080:localhost:8080 rde-sample-project
```

`Address already in use` と表示されたら、ローカルの 8080 番が使用中です。2つのプロジェクトの 8080 番を同時に開くときも同じです。`-L` の最初の数字がローカルのポートなので、2つ目は別の番号にして、`http://localhost:8081/` を開きます。

```sh
ssh -N -L 8081:localhost:8080 rde-topic-project
```

## 作業中のファイルをブラウザで見る

全プロジェクトの `/workspace` の Markdown や HTML を、表示された形で見られます。ローカルの PC のリポジトリ直下で実行します。

```sh
make viewer
```

動いている間、ローカルのブラウザで `http://localhost:23000/` を開けます。終わるときは `Ctrl+C` を押します。PC に Tailscale は要りません。裏では、次と同じ SSH トンネルを張っています。

```sh
ssh -N -L 23000:127.0.0.1:23000 oci-dev
```

`Address already in use` と表示されたら、別のターミナルで `make viewer` が動いていないかを確かめます。見られるファイルの種類と、表示のしかたは、[スマホで見るとき](10_outside_phone.md#ブラウザでファイルを見る)と同じです。開けないときは、ホストで `dev-operator viewer` を実行します。
