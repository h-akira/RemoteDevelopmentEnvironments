# 外出先から接続する準備（Tailscale）

自宅の外から開発環境に入るための、最初の準備です。Tailscale の私設ネットワーク（tailnet）を経由するので、端末の IP が変わっても接続できます。VM の受信ポートは増やしません。

ここにあるのは、どの端末でも要る準備です。1回だけ行い、済んだら端末ごとの手順に進みます。

| 使う端末 | 手順 |
|---|---|
| MacBook などの PC | [外出先の PC から使う](09_outside_pc.md) |
| Android スマホ | [外出先のスマホから使う](10_outside_phone.md) |

```mermaid
flowchart LR
  P["外出先の PC・スマホ<br/>Tailscale"] -->|"tailnet"| H["ホスト ts-oci-dev<br/>tailscaled"]
  H -->|"ポート 22"| S["ホストの SSH"]
  H -->|"ポート 22001 など"| C["開発コンテナの SSH"]
  H -->|"ポート 23000"| V["Caddy<br/>全プロジェクトの /workspace"]
```

自宅の PC からの `ssh oci-dev` は、Tailscale を通りません。この準備をしたあとも、そのまま使えます。

## 名前の付け方

Tailscale を通る接続の名前は、先頭に `ts-` を付けます。どちらの経路を通るかが、名前でわかります。

| 経路 | ホスト | 開発コンテナ | ブラウザ |
|---|---|---|---|
| 自宅から直接 | `oci-dev` | `sample-project` | [`make viewer`](04_development.md#作業中のファイルをブラウザで見る) |
| Tailscale | `ts-oci-dev` | `ts-sample-project` | `http://ts-oci-dev:23000/` |

紛れないように、`ts-` で始まるプロジェクトは作りません。

## アカウントと許可の設定

1. [Tailscale](https://tailscale.com/) に、Google や GitHub などのアカウントでサインアップします。個人の非商用の利用なら無料です。
2. 管理画面の [Users](https://console.tailscale.com/admin/users) で、自分のログイン用メールアドレスを確認します。Google でログインした場合は、その Google アカウントのメールアドレスです。
3. 管理画面の [Access controls](https://console.tailscale.com/admin/acls) で **JSON editor** を開き、ポリシーを次の内容に置き換えて **Save** を押します。`you@example.com` の2か所には、手順2で確認したメールアドレスを入れます。新しい tailnet の既定のポリシーはすべての通信を許可するので、必ず置き換えてください。ほかの用途のルールがある tailnet では、置き換えずに必要な行を足します。

```json
{
  "tagOwners": {
    "tag:dev-vm": ["you@example.com"]
  },
  "grants": [
    {
      "src": ["you@example.com"],
      "dst": ["tag:dev-vm"],
      "ip": ["tcp:22", "tcp:22001-22999", "tcp:23000"]
    }
  ]
}
```

`tagOwners` は、自分のアカウントでホストを `tag:dev-vm` 付きで参加させるための設定です。`grants` は、同じアカウントで参加した PC やスマホから、ホストの SSH（22）と開発コンテナの SSH（22001〜22999）、ファイルを見る Caddy（23000）にだけ接続を許可します。Caddy にはログインの画面が無いので、この許可がある端末は、全プロジェクトの `/workspace` を見られます。`tag:dev-vm` を送信元にする許可はないので、VM から PC やスマホには接続できません。 [grants の書き方](https://tailscale.com/docs/reference/syntax/grants.md) [タグ](https://tailscale.com/kb/1068/tags)

## ホストを tailnet に参加させる

自宅の PC から `ssh oci-dev` でホストに入り、次を実行します。

```sh
sudo tailscale up --advertise-tags=tag:dev-vm --hostname=ts-oci-dev
```

表示された URL をブラウザで開き、ポリシーを設定したアカウントでログインします。タグ付きで参加した端末は、ログインの期限が切れません。`--ssh` は付けません。付けると、tailnet からの SSH を Tailscale が引き受けて、今の鍵の認証を通らなくなります。

参加できたら、プロジェクトの SSH ポートと Caddy を tailnet に公開します。

```sh
dev-operator start --all
sudo tailscale serve status
```

`tcp://127.0.0.1:22001` のような行がプロジェクトごとに、`tcp://127.0.0.1:23000` の行が1つ表示されれば公開できています。以後は `dev-operator create` と `start` が自動で公開し、`delete` で公開をやめます。tailnet に参加していないときは何もしません。手動で起動したプロジェクト（`autostart` が `off`）は、`dev-operator start <プロジェクト名>` で公開されます。 [tailscale serve](https://tailscale.com/kb/1242/tailscale-serve)

## 端末の公開鍵を登録する

外出先で使う端末ごとに、SSH の公開鍵を登録します。

1. 使う端末で鍵を作り、公開鍵の1行を自宅の PC に送ります。作り方は、上の端末ごとの手順にあります。秘密鍵は送りません。
2. 自宅の PC で、リポジトリの `ansible/files/authorized_keys` の最後に、受け取った1行を足します。すでにある行は消しません。
3. リポジトリ直下から反映します。`make sync` には [OCI へのログイン](01_environment_setup.md#1-oci-にログインして設定を用意する)が要ります。

   ```sh
   make sync
   ssh oci-dev dev-operator update
   ```

最後の表示に `failed=0` とあれば、登録できています。VM は作り直しません。稼働中の開発コンテナにも、再起動せずに届きます。鍵が空・不正・無いときは、更新が失敗し、今の鍵が残ります。

> **重大な注意：公開鍵は、ホストと全開発コンテナで共通です。コンテナごとに鍵を足す手段はありません。**
>
> - 一覧にある鍵を持つ端末は、すべてのプロジェクトのコンテナとホストに入れます。「このスマホはプロジェクト A だけ」といった絞り込みはできません。
> - 鍵を失くしたり、漏らしたりしたときの影響は、全プロジェクトに及びます。下のとおり、すぐに一覧から外してください。
> - コンテナの中の `~/.ssh/authorized_keys` に鍵を足しても、`sshd` は読まないので、入れるようになりません。AI がコンテナの中から、自分で入れる鍵を増やすこともできません。

端末を失くしたら、先に Tailscale の管理画面の「Machines」でその端末を削除します。次に、`ansible/files/authorized_keys` からその端末の行を消し、`make sync` と `dev-operator update` で反映します。反映するまで、その鍵は使えます。

## つながらないとき

上から順に確かめます。

1. 使う端末の Tailscale がオンになっているか。
2. `ts-oci-dev` という名前で届かないときは、代わりに、Tailscale の端末の一覧で `ts-oci-dev` に出る `100.` で始まる IP アドレスを使ってみます。これで届けば、名前の解決だけの問題です。
3. 管理画面の [Access controls](https://console.tailscale.com/admin/acls) の `ip` に、使うポートがあるか。[ポリシーの例](#アカウントと許可の設定)と見比べます。足して保存すれば、ホストでの操作は要りません。
4. ホストで次を実行し、直前に試した時刻の行に `no rules matched` と出るか。出れば、3の許可が足りません。

   ```sh
   sudo journalctl -u tailscaled | grep Drop
   ```

5. ブラウザで `http://ts-oci-dev:23000/` だけが開けないときは、ホストで `dev-operator viewer` を実行します。Caddy を作り直して tailnet に公開し、失敗したときは原因を表示します。

## Tailscale を新しいバージョンにする

`dev-operator update` は、使っている接続を切らないように、入っている Tailscale を新しいバージョンにしません。新しいバージョンにするときは、ホストで次を実行します。実行中は、tailnet を通る接続（スマホからの SSH など）が一度切れます。

```sh
sudo apt-get update && sudo apt-get install --only-upgrade tailscale
```
