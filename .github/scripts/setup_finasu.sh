#!/usr/bin/env bash
set -euo pipefail

# 从 common 的父目录调用。GKI 为 kernel_workspace，一加为 kernel_workspace/kernel_platform。
ksu_dir=${1:?Missing KernelSU directory}
ksu_ref=${2:?Missing FinaSU ref}
drivers=common/drivers
if [[ ! -f "$drivers/Makefile" || ! -f "$drivers/Kconfig" ]]; then
  echo "::error::未找到内核驱动目录 $PWD/$drivers"
  exit 1
fi

git clone https://github.com/LyraVoid/FinaSU.git "$ksu_dir"
git -C "$ksu_dir" checkout "$ksu_ref"
# setup.sh 会切换到 drivers，传入绝对路径以复用刚检出的分支、标签或提交。
env -u GH_TOKEN -u TOKEN sh "$ksu_dir/kernel/setup.sh" --dir "$(realpath "$ksu_dir")"
if [[ ! "$drivers/kernelsu" -ef "$ksu_dir/kernel" ]] ||
   ! grep -qF 'kernelsu/' "$drivers/Makefile" ||
   ! grep -qF 'source "drivers/kernelsu/Kconfig"' "$drivers/Kconfig"; then
  echo "::error::FinaSU 未正确接入 $PWD/$drivers"
  exit 1
fi

# 从官方 Release APK 提取管理器证书，保留上游默认签名并启用正式版第二信任槽。
tmp=$(mktemp -d "$RUNNER_TEMP/finasu.XXXXXX")
trap 'rm -rf "$tmp"' EXIT
curl -fLSs --retry 3 --max-time 60 \
  -H "Authorization: Bearer $GH_TOKEN" \
  -H "Accept: application/vnd.github+json" \
  https://api.github.com/repos/LyraVoid/FinaSU/releases/latest -o "$tmp/release.json"
apk_url=$(python3 -c '
import json, sys
assets = json.load(sys.stdin)["assets"]
print(next(a["browser_download_url"] for a in assets if a["name"].endswith(".apk")))
' < "$tmp/release.json")
curl -fLSs --retry 3 --max-time 300 -o "$tmp/manager.apk" "$apk_url"
cert=$(python3 "$GITHUB_WORKSPACE/.github/scripts/extract_finasu_manager_cert.py" "$tmp/manager.apk")
read -r size hash <<< "$cert"
if [[ ! "$size" =~ ^0x[0-9a-fA-F]+$ || ! "$hash" =~ ^[0-9a-fA-F]{64}$ ]]; then
  echo "::error::FinaSU 管理器签名提取失败"
  exit 1
fi

# Kleaf 和厂商构建脚本可能过滤外部 make 参数，在驱动 Kbuild 读取它们前统一赋值。
{
  echo "KSU_REQUIRE_PREINIT := 1"
  echo "KSU_EXPECTED_SIZE2 := $size"
  echo "KSU_EXPECTED_HASH2 := $hash"
  echo "KSU_SECOND_SIGNATURE_RELEASE := 1"
  cat <<'EOF'
$(info -- FinaSU: KSU=$(CONFIG_KSU) KPROBES=$(CONFIG_KPROBES) KALLSYMS_ALL=$(CONFIG_KALLSYMS_ALL) EXT4_FS=$(CONFIG_EXT4_FS) HEADERS_INSTALL=$(CONFIG_HEADERS_INSTALL))
$(info -- FinaSU: SUSFS=$(CONFIG_KSU_SUSFS) THREAD_INFO_IN_TASK=$(CONFIG_THREAD_INFO_IN_TASK) TRACEPOINT=$(CONFIG_KSU_HOOK_TRACEPOINT) INLINE=$(CONFIG_KSU_HOOK_SUSFS_INLINE))
EOF
  cat "$ksu_dir/kernel/Kbuild"
} > "$tmp/Kbuild"
mv "$tmp/Kbuild" "$ksu_dir/kernel/Kbuild"
echo "FinaSU 管理器签名: size=$size sha256=$hash"
