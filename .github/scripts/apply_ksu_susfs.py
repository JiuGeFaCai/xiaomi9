#!/usr/bin/env python3
"""Apply a compatible SUSFS patch in the selected official KernelSU checkout."""

import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys


# The OKI tree can lag behind the KernelSU side of upstream SUSFS.
# The same patch was published for Android 12–16 with SUSFS v2.4.0.
KSU_3_3_2 = "fdd2012b811825045f757d6dc502707558f140f7"
PATCH_REV = "d7351e7bafb92a4e4ada170c96311ddb7a9b1815"
PATCH_SHA256 = "c46d1f433d2faad127be0c2fe69c8ad902dbac612db47f5690ab955c83358336"
PATCH_URL = (
    "https://gitlab.com/api/v4/projects/simonpunk%2Fsusfs4ksu/repository/files/"
    f"kernel_patches%2FKernelSU%2F10_enable_susfs_for_ksu.patch/raw?ref={PATCH_REV}"
)
PATCH_PATH = "kernel_patches/KernelSU/10_enable_susfs_for_ksu.patch"
HEADER_PATH = "kernel_patches/include/linux/susfs.h"
UPSTREAM = "https://gitlab.com/simonpunk/susfs4ksu.git"


def verified_patch():
    data = subprocess.check_output([
        "curl", "-fsSL", "--retry", "3", "--max-time", "60", PATCH_URL,
    ])
    if hashlib.sha256(data).hexdigest() != PATCH_SHA256:
        raise ValueError("上游 KernelSU 适配补丁的 SHA-256 校验失败")
    return data


def version(header):
    match = re.search(rb'^#define\s+SUSFS_VERSION\s+"([^"]+)"', header, re.M)
    return match[1] if match else None


def candidates(susfs, head, pinned):
    yield "当前 SUSFS 源码", (susfs / PATCH_PATH).read_bytes()
    if pinned:
        return

    current = version((susfs / HEADER_PATH).read_bytes())
    if not current:
        return
    if current == b"v2.4.0" and head == KSU_3_3_2:
        yield f"上游 SUSFS {PATCH_REV} (SHA-256 已验证)", verified_patch()
        return

    def git(*args):
        return subprocess.check_output(["git", "-C", str(susfs), *args])

    # A release can trail the SUSFS branch. Compare all exported headers
    # before reusing the KernelSU-side patch from another revision.
    headers = git("rev-parse", "HEAD:kernel_patches/include/linux")

    def history(ref, skip):
        revisions = git("log", "-n", "16", "--format=%H", ref, "--", PATCH_PATH)
        for rev in revisions.decode().splitlines()[skip:]:
            if git("rev-parse", f"{rev}:kernel_patches/include/linux") != headers:
                continue
            yield f"SUSFS {rev}", git("show", f"{rev}:{PATCH_PATH}")

    yield from history("HEAD", 1)  # The bundled patch was checked first.

    # OKI sometimes ships an older adapter than upstream for the same kernel.
    # Fetch only the matching branch, keeping both working trees unchanged.
    branch = git("branch", "--show-current").decode().strip()
    match = re.fullmatch(r"oki-(android[0-9]+-[0-9]+\.[0-9]+)", branch)
    if match:
        ref = f"gki-{match[1]}"
        print(f"检查 SUSFS 上游 {ref} 的 KernelSU 补丁")
        git("fetch", "--quiet", "--no-tags", "--depth=64", UPSTREAM, f"refs/heads/{ref}")
        yield from history("FETCH_HEAD", 0)


def apply_patch(ksu, susfs, pinned):
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ksu, text=True).strip()
    command = ["git", "apply", "--whitespace=nowarn"]
    for source, patch in candidates(susfs, head, pinned):
        check = subprocess.run(
            [*command, "--check"], cwd=ksu, input=patch, stderr=subprocess.PIPE,
        )
        if check.returncode == 0:
            subprocess.run(command, cwd=ksu, input=patch, check=True)
            print(f"KernelSU {head} 已应用 {source} 的补丁")
            return
        reason = check.stderr.decode(errors="replace").partition("\n")[0]
        print(f"{source} 补丁不匹配 ({reason})")
    raise ValueError(f"没有匹配 KernelSU {head} 的 SUSFS 补丁，停止构建，不自动降级")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("susfs", type=Path)
    args = parser.parse_args()
    try:
        apply_patch(Path.cwd(), args.susfs, os.environ.get("SUSFS_PINNED", "").lower() == "true")
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"::error::{error}")
