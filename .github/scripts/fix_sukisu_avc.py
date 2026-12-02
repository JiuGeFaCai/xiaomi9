#!/usr/bin/env python3
"""Match the SukiSU AVC wrapper to a Linux 6.6 kernel's SELinux API."""

import argparse
from pathlib import Path
import re

from fix_susfs_priority_uid import read_if_exists, without_comments


KERNEL_VERSION_FIELD = re.compile(r"(?m)^(VERSION|PATCHLEVEL)[ \t]*=[ \t]*([0-9]+)[ \t]*$")
AVC_DECLARATION = re.compile(r"\bint\s+avc_has_perm\s*\(([^();{}]+)\)\s*;")
STATE_BASED_WRAPPER = """\
#if defined(KSU_COMPAT_HAS_SELINUX_STATE)
#define ksu_avc_has_perm_compat(...) avc_has_perm(&selinux_state, __VA_ARGS__)
#else
#define ksu_avc_has_perm_compat(...) avc_has_perm(__VA_ARGS__)
#endif
"""
FIVE_ARGUMENT_WRAPPER = "#define ksu_avc_has_perm_compat(...) avc_has_perm(__VA_ARGS__)\n"


def fix(kernel_root):
    version = dict(KERNEL_VERSION_FIELD.findall(read_if_exists(kernel_root / "Makefile")))
    if (version.get("VERSION"), version.get("PATCHLEVEL")) != ("6", "6"):
        return

    path = kernel_root / "drivers/kernelsu/include/util.h"
    source = read_if_exists(path)
    if STATE_BASED_WRAPPER not in source:
        return

    # Vendor kernels can retain selinux_state alongside the five-argument AVC API.
    avc_header = kernel_root / "security/selinux/include/avc.h"
    declarations = AVC_DECLARATION.findall(without_comments(read_if_exists(avc_header)))
    if len(declarations) != 1:
        return

    parameters = declarations[0].split(",")
    if len(parameters) != 5 or not re.match(r"\s*u32\b", parameters[0]):
        return

    path.write_text(source.replace(STATE_BASED_WRAPPER, FIVE_ARGUMENT_WRAPPER, 1))
    print("SukiSU AVC: matched the target kernel's five-argument avc_has_perm declaration")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel_root", type=Path)
    fix(parser.parse_args().kernel_root)
