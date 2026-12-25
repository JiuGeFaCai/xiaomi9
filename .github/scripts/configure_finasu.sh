#!/usr/bin/env bash
set -euo pipefail

# 在应用内核补丁后，从 common 的父目录更新机型原有的 defconfig。
config=${1:?Missing kernel defconfig}
driver=common/drivers/kernelsu
options=(--enable KSU --enable KPROBES --enable KALLSYMS_ALL --enable EXT4_FS --enable HEADERS_INSTALL)
backend=KSU_HOOK_TRACEPOINT
if [[ "$KSU_SUSFS_ENABLED" == true ]]; then
  options+=(--enable THREAD_INFO_IN_TASK)

  # https://github.com/LyraVoid/FinaSU/issues/128
  # v2.2.0 的独立后端引用了 SUSFS 缺失的接口，6.6+ 还可能传入错误的参数。
  # 仅匹配该版文件。启用 SUS_PATH 时使用上游已有的“不支持”分支，保留 SUSFS 配置。
  path_source="$driver/feature/path_hide.c"
  if [[ -f "$path_source" && "$(git hash-object "$path_source")" == 58a75d6d5d309371fc6397da0a82c1547ddee8ec ]]; then
    sed -i 's/^#if defined(__aarch64__)$/& \&\& !defined(CONFIG_KSU_SUSFS_SUS_PATH)/' "$path_source"
    echo "::warning::FinaSU #128，启用 SUS_PATH 时禁用 v2.2.0 不兼容的独立路径隐藏后端"
  fi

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
