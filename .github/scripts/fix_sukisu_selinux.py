#!/usr/bin/env python3
"""Keep existing SELinux domains out of SukiSU Nova's type and rule lists."""

import argparse
from pathlib import Path
import re

from fix_susfs_unused_helpers import code_only


# Adapted from JiuGeFaCai/ak3_XHigh@c51b58b. Match the function entry through
# the first branch so another function's policy checks cannot be rewritten.
TRACKER = re.compile(
    r"\bvoid\s+ksu_add_shit_to_list\s*\(\s*u32\s+cmd\s*,\s*"
    r"const\s+char\s*\*\s*args\s*\[\s*\]\s*\)\s*\{\s*?\n"
    r"(?P<indent>[ \t]+)if\s*\(\s*!args\s*\|\|\s*!args\[0\]\s*\)\s*return\s*;[ \t]*\n"
    r"(?P<setup>[^{}]*?)\bif\s*\((?P<condition>[^(){};]+)\)\s*\{"
)
SETUP = re.compile(
    r"\s*guarded_mutex_lock\s*\(\s*&selinux_hide_list_mutex\s*\)\s*;\s*"
    r"int\s+argc\s*=\s*sepol_expected_argc\s*\(\s*cmd\s*\)\s*;\s*"
)
COMMAND = re.compile(r"\s*cmd\s*==\s*KSU_SEPOLICY_CMD_(\w+)\s*")
CREATIONS = {"TYPE", "ATTR"}
UPDATES = {"TYPE_STATE", "TYPE_ATTR"}
SKIP_UPDATES = (
    "\n\t/* Existing domain updates are neither new types nor rules. */\n"
    "\tif (cmd == KSU_SEPOLICY_CMD_TYPE_STATE || cmd == KSU_SEPOLICY_CMD_TYPE_ATTR)\n"
    "\t\treturn;\n"
)


def fix(ksu_dir):
    path = ksu_dir / "kernel/feature/selinux_hide.h"
    if not path.is_file():
        return
    source = path.read_text()
    code = code_only(source)
    if "ksu_add_shit_to_list" not in code:
        return
    matches = list(TRACKER.finditer(code))
    if len(matches) != 1:
        print("::warning::SukiSU SELinux 类型记录函数结构已变化，跳过修复")
        return

    match = matches[0]
    clauses = [COMMAND.fullmatch(term) for term in match["condition"].split("||")]
    commands = {clause[1] for clause in clauses if clause}
    if all(clauses) and commands == CREATIONS:
        return
    if (not all(clauses) or commands != CREATIONS | UPDATES
            or not SETUP.fullmatch(match["setup"])):
        print("::warning::SukiSU SELinux 类型记录条件未知，跳过修复")
        return

    start, end = match.span("condition")
    insert = match.start("setup")
    guard = SKIP_UPDATES.replace("\t", match["indent"])
    condition = "cmd == KSU_SEPOLICY_CMD_TYPE || cmd == KSU_SEPOLICY_CMD_ATTR"
    path.write_text(source[:insert] + guard + source[insert:start] + condition + source[end:])
    print("SukiSU SELinux 已修复，修改已有系统域的状态或属性不会再将其加入隐藏列表")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ksu_dir", type=Path)
    fix(parser.parse_args().ksu_dir)
