# 初回の SSH 接続

[環境の作成](01_environment_setup.md)を済ませたら、自宅回線からローカルの PC で開発環境のホストに接続します。VM のログインユーザー名は `dev-admin` です。

## 接続先を確認する

`make apply` または `make outputs` で表示された `public_ipv4` をコピーします。`make` には[OCI へのログイン](01_environment_setup.md#1-oci-にログインして設定を用意する)が要ります。OCI コンソールの「コンピュート」→「インスタンス」→ 対象 VM の「インスタンス・アクセス」欄でも確認できます。 [OCI の接続手順](https://docs.oracle.com/en-us/iaas/Content/Compute/Tasks/connect-to-linux-instance.htm)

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

## 開発コンテナに入る設定を足す

開発コンテナには、`rde-<プロジェクト名>` という名前で入ります。ローカルの `~/.ssh/config` に、次を1回だけ追加します。`IdentityFile` には、`Host oci-dev` と同じ秘密鍵のパスを入れます。

```sshconfig
Host rde-*
  User developer
  ProxyCommand ssh oci-dev dev-operator connect %n
  IdentityFile <ローカルの秘密鍵ファイルのパス>
  IdentitiesOnly yes
```

プロジェクトを増やしても、この設定は直しません。どのコンテナにつなぐかは、ホストの `dev-operator` が名前から調べます。次は、[プロジェクトを作ります](03_project_management.md#プロジェクトを作る)。

自宅の外から接続するとき、ほかの PC やスマホを足すときは、[外出先から接続する準備](08_tailscale.md)に進みます。
