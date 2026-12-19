"""Exercise source selection and patch application with local Git repositories."""

import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "apply_ksu_susfs.py"
SPEC = importlib.util.spec_from_file_location("apply_ksu_susfs", SCRIPT)
ksu = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ksu)


def fixture_patch(line):
    return f"""diff --git a/kernel/file b/kernel/file
--- a/kernel/file
+++ b/kernel/file
@@ -1 +1 @@
-{line}
+patched
""".encode()


class ApplyTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo, self.susfs = (Path(temp.name) / name for name in ("ksu", "susfs"))
        for directory in (self.repo, self.susfs):
            directory.mkdir()
            self.git(directory, "init", "-q")
        self.source = self.repo / "kernel/file"
        self.source.parent.mkdir()
        self.source.write_text("stable\n")
        self.head = self.commit(self.repo)
        self.patch = self.susfs / ksu.PATCH_PATH
        self.header = self.susfs / ksu.HEADER_PATH
        for path in (self.patch, self.header):
            path.parent.mkdir(parents=True)

    def git(self, directory, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", *args],
            cwd=directory, text=True,
        ).strip()

    def commit(self, directory):
        self.git(directory, "add", ".")
        self.git(directory, "commit", "-qm", "fixture")
        return self.git(directory, "rev-parse", "HEAD")

    def add_patch(self, line, version="v2.4.0"):
        self.header.write_text(f'#define SUSFS_VERSION "{version}"\n')
        self.patch.write_bytes(fixture_patch(line))
        return self.commit(self.susfs)

    def test_current_patch_wins_even_when_pinned(self):
        self.add_patch("stable")
        with patch.object(ksu, "verified_patch") as fetch:
            ksu.apply_patch(self.repo, self.susfs, True)
            fetch.assert_not_called()
        self.assertEqual(self.source.read_text(), "patched\n")

    def test_stable_release_uses_verified_patch_without_moving_head(self):
        self.add_patch("old")
        with patch.object(ksu, "KSU_3_3_2", self.head), \
             patch.object(ksu, "verified_patch", return_value=fixture_patch("stable")):
            ksu.apply_patch(self.repo, self.susfs, False)
        self.assertEqual(self.source.read_text(), "patched\n")
        self.assertEqual(self.git(self.repo, "rev-parse", "HEAD"), self.head)

    def test_mismatch_never_overrides_a_pinned_susfs_commit(self):
        self.add_patch("stable")
        self.add_patch("old")
        with patch.object(ksu, "KSU_3_3_2", self.head), \
             patch.object(ksu, "verified_patch") as fetch, self.assertRaises(ValueError):
            ksu.apply_patch(self.repo, self.susfs, True)
        fetch.assert_not_called()
        self.assertEqual(self.git(self.repo, "status", "--porcelain"), "")

    def test_history_keeps_both_checkouts(self):
        self.add_patch("stable")
        latest = self.add_patch("newer")
        ksu.apply_patch(self.repo, self.susfs, False)
        self.assertEqual(self.git(self.repo, "rev-parse", "HEAD"), self.head)
        self.assertEqual(self.git(self.susfs, "rev-parse", "HEAD"), latest)
        self.assertEqual(self.source.read_text(), "patched\n")

    def test_cannot_cross_susfs_version_boundary(self):
        self.add_patch("stable", "v2.3.0")
        self.add_patch("newer")
        with self.assertRaises(ValueError):
            ksu.apply_patch(self.repo, self.susfs, False)
        self.assertEqual(self.git(self.repo, "status", "--porcelain"), "")

    def test_oki_can_use_a_new_release_patch_without_changing_branches(self):
        self.git(self.susfs, "branch", "-M", "oki-android15-6.6")
        original = self.add_patch("old")
        upstream = self.susfs.parent / "upstream"
        self.git(self.susfs, "clone", "-q", ".", str(upstream))
        self.git(upstream, "branch", "-M", "gki-android15-6.6")
        (upstream / ksu.PATCH_PATH).write_bytes(fixture_patch("stable"))
        self.commit(upstream)
        with patch.object(ksu, "UPSTREAM", upstream.as_uri()):
            ksu.apply_patch(self.repo, self.susfs, False)
        self.assertEqual(self.git(self.susfs, "rev-parse", "HEAD"), original)
        self.assertEqual(self.git(self.susfs, "status", "--porcelain"), "")
        self.assertEqual(self.git(self.repo, "rev-parse", "HEAD"), self.head)
        self.assertEqual(self.source.read_text(), "patched\n")

    def test_same_susfs_version_with_different_headers_is_rejected(self):
        self.add_patch("stable")
        self.header.with_name("susfs_def.h").write_text("changed interface\n")
        self.add_patch("newer")
        with self.assertRaises(ValueError):
            ksu.apply_patch(self.repo, self.susfs, False)
        self.assertEqual(self.git(self.repo, "status", "--porcelain"), "")

    def test_checksum_mismatch(self):
        with patch.object(subprocess, "check_output", return_value=b"unexpected"), \
             self.assertRaisesRegex(ValueError, "SHA-256"):
            ksu.verified_patch()

    def test_no_partial_application(self):
        self.add_patch("stable")
        with self.patch.open("ab") as out:
            out.write(fixture_patch("absent").replace(b"kernel/file", b"kernel/other"))
        with self.assertRaises(ValueError):
            ksu.apply_patch(self.repo, self.susfs, False)
        self.assertEqual(self.git(self.repo, "status", "--porcelain"), "")


if __name__ == "__main__":
    unittest.main()
