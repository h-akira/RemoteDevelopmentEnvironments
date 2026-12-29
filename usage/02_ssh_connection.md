# 初回の SSH 接続

[環境の作成](01_environment_setup.md)を済ませたら、自宅回線からローカルの PC で開発環境のホストに接続します。VM のログインユーザー名は `dev-admin` です。

## 接続先を確認する

`make apply` または `make outputs` で表示された `public_ipv4` をコピーします。OCI コンソールの「コンピュート」→「インスタンス」→ 対象 VM の「インスタンス・アクセス」欄でも確認できます。 [OCI の接続手順](https://docs.oracle.com/en-us/iaas/Content/Compute/Tasks/connect-to-linux-instance.htm)

## ローカルの SSH 設定に追加する

ローカルの `~/.ssh/config` に以下を追加します。`HostName` に `public_ipv4`、`IdentityFile` に環境作成時に指定した公開鍵に対応する秘密鍵のパスを入れます。既存の `Host oci-dev` がある場合は、その項目を編集します。

```sshconfig
Host oci-dev
  HostName <VMのパブリックIPv4アドレス>
  User dev-admin
  IdentityFile <ローカルの秘密鍵ファイルのパス>
  IdentitiesOnly yes
```

## 接続を確かめる

ローカルのターミナルで実行します。

```sh
ssh oci-dev
```

初回接続では、表示されたホスト鍵の指紋を、OCI コンソールの VM のコンソール履歴に出力された指紋と照合します。OCI CLI で履歴を取得する場合は、`oci compute console-history get-content` の `--length 1048576` を指定すると、起動時のホスト鍵の記録まで確認できます。 [OCI のコンソール履歴](https://docs.oracle.com/en-us/iaas/Content/Compute/Tasks/displayingconsole.htm)

接続した直後は、ホスト上で `cloud-init status --wait` を実行して初回設定の完了を確認します。`findmnt /srv/dev-data` でデータボリュームのマウントを確認したあと、[プロジェクトを作成](03_project_management.md#プロジェクトを作る)できます。初回設定では共通イメージも作るため、完了まで時間がかかります。エラーが出た場合は、ホストで `sudo journalctl -u cloud-final -u dev-data.service` を確認し、原因を解消してから[初回設定を再実行](07_update_environment.md#うまくいかないとき)します。

## 別の PC を足す

2台目の PC からも、ホストと開発コンテナに接続できるようにします。Tailscale を通すので、自宅の外からも同じ設定で接続できます。ホストの Tailscale は、先に[準備](08_mobile_access.md#1-tailscale-を準備する初回だけ)しておきます。

1. **足す PC** に [Tailscale](https://tailscale.com/download) を入れ、ホストと同じアカウントでログインします。端末の一覧に `oci-dev` が出れば、つながっています。
2. **足す PC** のターミナルで、公開鍵を表示します。`No such file or directory` と出たら、`ssh-keygen -t ed25519` で鍵を作ってから、もう一度実行します。

   ```sh
   cat ~/.ssh/id_ed25519.pub
   ```

3. 表示された1行を、**いつもの PC** に送ります。`.pub` の付かない `id_ed25519` は秘密鍵なので、送りません。
4. **いつもの PC** で、リポジトリの `ansible/files/authorized_keys` の最後に、受け取った1行を足します。すでにある行は消しません。
5. **いつもの PC** の、リポジトリ直下から反映します。`make sync` には [OCI へのログイン](01_environment_setup.md#1-oci-にログインして設定を用意する)が要ります。いつもの PC に Tailscale を入れていなければ、`ssh oci-dev` が届く自宅で行います。

   ```sh
   make sync
   ssh oci-dev dev-operator update
   ```

   最後の表示に `failed=0` とあれば、登録できています。足した鍵で、ホストと**すべてのプロジェクト**に入れるようになります。

6. **足す PC** の `~/.ssh/config` に、次を追加します。`HostName` は、公開 IPv4 ではなく、Tailscale での名前です。

   ```sshconfig
   Host oci-dev
     HostName oci-dev
     User dev-admin
     IdentityFile ~/.ssh/id_ed25519
     IdentitiesOnly yes
   ```

7. 続けて、使うプロジェクトの設定を追加します。いつもの PC の `~/.ssh/config` にある `Host <プロジェクト名>` の項目を写し、`IdentityFile` を `~/.ssh/id_ed25519` にします。
8. **足す PC** で `ssh oci-dev` を実行します。ホスト鍵の指紋を、[初回の接続](#接続を確かめる)で照合したものと比べます。入れたら `exit` で抜けて、`ssh <プロジェクト名>` も確かめます。

`Could not resolve hostname oci-dev` と出たら、`Host oci-dev` の `HostName` を、Tailscale のアプリで `oci-dev` に表示される `100.` で始まる IP アドレスに変えます。

作業中のファイルは、Tailscale をオンにしたブラウザで `http://oci-dev:23000/` を開くと見られます。PC を使わなくなったら、[スマホを失くしたとき](08_mobile_access.md#2-スマホを準備する初回だけ)と同じように、Tailscale の端末と公開鍵の行を消します。
