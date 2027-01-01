# 開発コンテナの初期設定をする

新しいプロジェクトの開発コンテナで、必要に応じて行う設定です。以下では `rde-sample-project` を例にします。

## git の名前とメールアドレス

コミットには、作った人の名前とメールアドレスが記録されます。開発コンテナには最初は入っていないので、設定するまでは `Author identity unknown` と表示され、コミットできません。次のどれかの方法で設定します。

| 方法 | 向いているとき | 開発コンテナを作り直すと |
|---|---|---|
| [開発コンテナで設定する](#開発コンテナで設定する) | 名前とメールアドレスだけで足りる | 消える |
| [PC の設定を送る](#pc-の設定を送る) | PC の git の設定をまとめて使いたい | 消える |
| [リポジトリごとに設定する](#リポジトリごとに設定する) | リポジトリごとに変えたい、作り直しても残したい | 残る |

複数の方法で設定したときは、リポジトリごとの設定が優先されます。今の値は、リポジトリの中で `git config user.name` と `git config user.email` を実行すると表示されます。

メールアドレスは、push すると、リポジトリを見られる人に見えます。公開したくないときは、GitHub の[メールの設定ページ](https://github.com/settings/emails)に表示される `@users.noreply.github.com` のアドレスを使います。

### 開発コンテナで設定する

開発コンテナで実行します。

```sh
git config --global user.name "Your Name"
git config --global user.email you@example.com
```

### PC の設定を送る

ローカルの PC で実行します。開発コンテナに `~/.gitconfig` があると、上書きされます。

```sh
scp ~/.gitconfig rde-sample-project:
```

PC にしか無いファイルやソフトを指す設定は、そのままでは効きません。たとえば `core.excludesfile` に `~/.gitignore` を指定しているなら、そのファイルも送ります。

```sh
scp ~/.gitignore rde-sample-project:
```

### リポジトリごとに設定する

開発コンテナの、リポジトリのディレクトリで実行します。`--global` を付けません。

```sh
git config user.name "Your Name"
git config user.email you@example.com
```
