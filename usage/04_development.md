# プロジェクトで開発する

プロジェクトの作成時に追加した接続名を使います。以下では `sample-project` に接続します。停止中の場合は、先に[ホストでプロジェクトを起動](03_project_management.md#プロジェクトを起動停止する)します。

## VS Code で開く

1. ローカルの VS Code に **Remote - SSH** 拡張機能を入れます。
2. コマンドパレットの `Remote-SSH: Connect to Host...` で `sample-project` を選びます。
3. 接続先でフォルダー `/workspace` を開きます。VS Code のターミナルも接続先の開発コンテナで開きます。

ターミナルだけで作業する場合は、ローカルで `ssh sample-project` を実行します。接続後は `cd /workspace` で作業ディレクトリに移動します。

作業ファイルは `/workspace` に置きます。[GitHub を使う場合](05_github.md)も、作業ツリーを `/workspace` 配下に置きます。

## 最初から使えるツール

Node.js、npm、Python 3（`venv`、`pip`）、Claude Code、Codex、Git、`gh`、vim、tmux が入っています。ログインシェルは zsh です。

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

## Claude Code と Codex を使う

`claude` と `codex` を `/workspace` で起動し、プロジェクトごとに初回ログインします。`~/.claude` と `~/.codex` は、それぞれプロジェクト専用の保存先です。ログイン後は、Claude Code なら `claude --resume`、Codex なら `codex resume` で過去の会話を選べます。

同じ共有ボリュームでコンテナや VM を再作成すると、会話履歴、設定、ファイルに保存した有効なログインを引き継げます。ログインが失効した場合は再認証します。認証ファイルは各ツールの保存先に置き、Git の作業ツリーは `/workspace` に置きます。

どちらのツールも、GitHub の使い方や、作り直すと消える場所などを書いた共通の指示を、最初から読みます。自分で指示を足すときは、次の場所に書きます。

| 書きたいこと | 場所 |
|---|---|
| そのリポジトリでの決まり | リポジトリの `CLAUDE.md`（Claude Code）、`AGENTS.md`（Codex） |
| Claude Code への自分の好み | `~/.claude/CLAUDE.md` |
| すべてのプロジェクトに共通の指示 | [共通の指示を変える](07_update_environment.md) |

`~/.codex/AGENTS.md` は共通の指示へのリンクなので、書き換えません。`~/.codex/AGENTS.override.md` を作ると、Codex は共通の指示を読まなくなります。

## 開発アプリをローカルで開く

1. 開発コンテナでアプリを起動し、待ち受けポートを確認します。ここでは 8080 番を例にします。
2. VS Code の「ポート」ビューで、コンテナの 8080 番を転送します。
3. 「ポート」ビューに表示されたローカルの URL をブラウザで開きます。ローカルの 8080 番が使用中なら、VS Code が割り当てたポートを使います。

複数のプロジェクトを同時に開く場合も、各コンテナでは同じ 8080 番を使えます。ブラウザでは、各 VS Code ウィンドウに表示されたローカルの URL を開いてください。
