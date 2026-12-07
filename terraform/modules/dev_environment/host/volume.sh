#!/usr/bin/env bash
set -euo pipefail

device_link=${1:-}
initialize=${2:-false}
mountpoint=/srv/dev-data

if [[ "$device_link" == unmount ]]; then
  if findmnt --noheadings --mountpoint "$mountpoint" >/dev/null; then
    umount -- "$mountpoint"
  fi
  exit 0
fi

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

[[ "$device_link" == /dev/oracleoci/oraclevdb ]] || fail "共有ボリュームの固定デバイスパスが不正です。"
[[ "$initialize" == true || "$initialize" == false ]] || fail "初期化フラグが不正です。"

disk_type=
for ((attempt = 0; attempt < 60; attempt++)); do
  if disk_type=$(lsblk --nodeps --noheadings --raw --paths --output TYPE "$device_link" 2>/dev/null); then
    break
  fi
  sleep 5
done
[[ "$disk_type" == disk ]] || fail "共有ボリュームをディスクとして認識できません。"

device=$(readlink -f -- "$device_link")
root_source=$(findmnt --noheadings --raw --output SOURCE --mountpoint /)
root_source=${root_source%%\[*}
root_devices=$(lsblk --inverse --noheadings --raw --paths --output NAME "$root_source")
while IFS= read -r root_device; do
  [[ "$device" != "$root_device" ]] || fail "ルートファイルシステムのデバイスは共有ボリュームに使用できません。"
done <<< "$root_devices"

mounted_source=$(findmnt --noheadings --raw --output SOURCE --mountpoint "$mountpoint" || true)
if [[ -n "$mounted_source" && "$(readlink -f -- "$mounted_source")" != "$device" ]]; then
  fail "別のデバイスが共有ボリュームのマウント先を使用しています。"
fi

layout=$(lsblk --noheadings --raw --paths --output TYPE "$device")
[[ "$layout" == disk ]] || fail "共有ボリュームのパーティション構成を安全に処理できません。"
signatures=$(wipefs --no-act --noheadings --output TYPE "$device")
case "$signatures" in
  ext4) ;;
  "")
    [[ -z "$mounted_source" && "$initialize" == true ]] || fail "空の共有ボリュームを初期化するには明示的な許可が必要です。"
    mkfs.ext4 "$device"
    ;;
  *) fail "共有ボリュームのファイルシステムを安全に処理できません。" ;;
esac

if [[ -z "$mounted_source" ]]; then
  mkdir -p "$mountpoint"
  mount -t ext4 "$device" "$mountpoint"
fi
