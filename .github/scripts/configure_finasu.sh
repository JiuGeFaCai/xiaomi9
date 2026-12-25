#!/usr/bin/env bash
set -euo pipefail

# 在应用内核补丁后，从 common 的父目录更新机型原有的 defconfig。
config=${1:?Missing kernel defconfig}
driver=common/drivers/kernelsu
options=(--enable KSU --enable KPROBES --enable KALLSYMS_ALL --enable EXT4_FS --enable HEADERS_INSTALL)
backend=KSU_HOOK_TRACEPOINT
if [[ "$KSU_SUSFS_ENABLED" == true ]]; then
  options+=(--enable THREAD_INFO_IN_TASK)
  check_inline="$driver/tools/check_susfs_inline.sh"
  if grep -q '^config KSU_HOOK_SUSFS_INLINE' "$driver/Kconfig" &&
     [[ -f "$check_inline" ]] && chmod +x "$check_inline" &&
     env -u TOKEN "$check_inline" common; then
    backend=KSU_HOOK_SUSFS_INLINE
  else
    echo "::warning::当前内核未通过 FinaSU Inline 检查，编译时选择 Tracepoint"
  fi
fi

# 两个后端属于同一个 Kconfig choice，移除机型配置中可能残留的选择。
options+=(--undefine KSU_HOOK_TRACEPOINT --undefine KSU_HOOK_SUSFS_INLINE --enable "$backend")
./common/scripts/config --file "$config" "${options[@]}"
echo "FinaSU 后端 CONFIG_${backend}=y"
