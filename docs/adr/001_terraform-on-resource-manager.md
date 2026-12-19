# 001. Terraform を OCI Resource Manager で実行する

記録日: 2026-12-19

## 背景

この環境の OCI リソースは Terraform で作る。Terraform は実行のたびに、管理しているリソースの状態（state）を読み書きする。個人の開発環境なので、state を守る仕組みを別に運用したくない。

## 決定

Terraform を、ローカルの PC ではなく OCI Resource Manager で実行する。ローカルの `make plan` / `make apply` は、構成を Resource Manager のスタックに送り、ジョブを起動するだけである。

## 理由

- state をローカルに持たない。PC を替える、ファイルを消す、複数の場所で実行するといった事故で state が失われたり、食い違ったりしない。state は Resource Manager がスタックごとに保持する。
- 実行したジョブと結果を OCI のコンソールで見られる。何が適用されたかを、PC のターミナルの履歴に頼らず確かめられる。

## 採らなかった案

- **ローカルの PC で `terraform` を実行し、state ファイルを手元に置く。** 上の理由で、state をローカルに持ちたくなかった。

## 前提が変わったら

Resource Manager が使えなくなる、または Resource Manager の Terraform のバージョンに構成が縛られて困るようになったら、見直す。
