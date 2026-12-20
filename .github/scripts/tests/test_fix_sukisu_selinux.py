"""Exercise the SukiSU domain fix on a small, compilable policy dispatcher."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "fix_sukisu_selinux.py"
CREATIONS = "cmd == KSU_SEPOLICY_CMD_TYPE || cmd == KSU_SEPOLICY_CMD_ATTR"
UPDATES = "cmd == KSU_SEPOLICY_CMD_TYPE_ATTR || cmd == KSU_SEPOLICY_CMD_TYPE_STATE"
HEADER = """\
static void ksu_add_shit_to_list(u32 cmd, const char *args[])
{
    if (!args || !args[0])
        return;

    guarded_mutex_lock(&selinux_hide_list_mutex);
    int argc = sepol_expected_argc(cmd);

    if (cmd == KSU_SEPOLICY_CMD_TYPE ||
        cmd == KSU_SEPOLICY_CMD_TYPE_ATTR || cmd == KSU_SEPOLICY_CMD_TYPE_STATE ||
        cmd == KSU_SEPOLICY_CMD_ATTR) {
        types++;
    } else if (argc >= 2) {
        rules++;
    }
}
"""
PROGRAM = """\
#include <assert.h>
typedef unsigned int u32;
enum { KSU_SEPOLICY_CMD_TYPE, KSU_SEPOLICY_CMD_ATTR, KSU_SEPOLICY_CMD_TYPE_STATE,
       KSU_SEPOLICY_CMD_TYPE_ATTR, KSU_SEPOLICY_CMD_RULE };
#define guarded_mutex_lock(lock) ((void)0)
static int types, rules;
static int sepol_expected_argc(u32 cmd) { return cmd == KSU_SEPOLICY_CMD_TYPE_STATE ? 1 : 2; }
#include "selinux_hide.h"

int main(void)
{
    const char *args[] = {"platform_app", "domain"};
    ksu_add_shit_to_list(KSU_SEPOLICY_CMD_TYPE_STATE, args);
    ksu_add_shit_to_list(KSU_SEPOLICY_CMD_TYPE_ATTR, args);
    assert(types == 0 && rules == 0);
    ksu_add_shit_to_list(KSU_SEPOLICY_CMD_TYPE, args);
    ksu_add_shit_to_list(KSU_SEPOLICY_CMD_ATTR, args);
    ksu_add_shit_to_list(KSU_SEPOLICY_CMD_RULE, args);
    assert(types == 2 && rules == 1);
}
"""


class SukiSUSelinuxTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.header = self.root / "kernel/feature/selinux_hide.h"
        self.header.parent.mkdir(parents=True)

    def fix(self):
        return subprocess.run(
            [sys.executable, "-B", SCRIPT, self.root], check=True, capture_output=True, text=True
        ).stdout

    @unittest.skipUnless(shutil.which("cc"), "a C compiler is required")
    def test_existing_domains_do_not_enter_either_list(self):
        self.header.write_text(HEADER)
        self.fix()
        subprocess.run(["cc", "-std=c11", "-Wall", "-Werror", "-x", "c", "-", "-o", "test"],
                       input=PROGRAM, text=True, cwd=self.header.parent, check=True)
        subprocess.run([self.header.parent / "test"], check=True)

    def test_scoped_and_repeatable(self):
        prefix = "/*\n" + HEADER + "*/\n" + HEADER.replace("ksu_add_shit_to_list", "other")
        self.header.write_text(prefix + HEADER)
        self.fix()
        patched = self.header.read_text()
        self.assertTrue(patched.startswith(prefix))
        self.assertIn(f"if ({CREATIONS})", patched[len(prefix):])
        self.assertNotIn("::warning::", self.fix())
        self.assertEqual(self.header.read_text(), patched)

    def test_missing_main_and_already_fixed_sources_are_skipped(self):
        self.fix()
        self.assertFalse(self.header.exists())
        for source in ("void ksu_selinux_hide_init();\n", HEADER.replace(UPDATES + " ||", "")):
            self.header.write_text(source)
            self.assertNotIn("::warning::", self.fix())
            self.assertEqual(self.header.read_text(), source)

    def test_unknown_or_ambiguous_layout_warns_without_writing(self):
        for source in (HEADER.replace(UPDATES, "other_condition"),
                       HEADER.replace("guarded_mutex_lock", "changed_lock"),
                       HEADER + HEADER):
            self.header.write_text(source)
            self.assertIn("::warning::", self.fix())
            self.assertEqual(self.header.read_text(), source)


if __name__ == "__main__":
    unittest.main()
