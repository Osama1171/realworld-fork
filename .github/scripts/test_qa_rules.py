#!/usr/bin/env python3
"""Self-test for qa_rules.py: each case builds a throwaway git repo, applies one
change on top of a base commit and checks whether the gate blocks it.

Run: python3 .github/scripts/test_qa_rules.py
"""
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qa_rules  # noqa: E402

BASE_SPEC = """import { test, expect } from '@playwright/test';
test('a', async () => {
  expect(1).toBe(1);
  expect(2).toBe(2);
});
"""


def sh(cwd, *cmd):
    subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True)


class Repo:
    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        sh(self.dir, "git", "init", "-q")
        sh(self.dir, "git", "config", "user.email", "qa@example.invalid")
        sh(self.dir, "git", "config", "user.name", "qa")
        self.write("tests/e2e/a.spec.ts", BASE_SPEC)
        self.write("templates/t.spec.ts", BASE_SPEC)
        self.commit("base")
        self.base = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=self.dir, check=True,
            capture_output=True, text=True,
        ).stdout.strip()
        self._cwd = os.getcwd()
        os.chdir(self.dir)
        return self

    def __exit__(self, *exc):
        os.chdir(self._cwd)
        self.tmp.cleanup()

    def path(self, rel):
        return os.path.join(self.dir, rel)

    def write(self, rel, text):
        os.makedirs(os.path.dirname(self.path(rel)), exist_ok=True)
        with open(self.path(rel), "w", encoding="utf-8") as fh:
            fh.write(text)

    def append(self, rel, text):
        with open(self.path(rel), "a", encoding="utf-8") as fh:
            fh.write(text)

    def replace(self, rel, old, new):
        with open(self.path(rel), encoding="utf-8") as fh:
            content = fh.read()
        self.write(rel, content.replace(old, new))

    def git(self, *args):
        sh(self.dir, "git", *args)

    def commit(self, msg):
        sh(self.dir, "git", "add", "-A")
        sh(self.dir, "git", "commit", "-q", "--allow-empty", "-m", msg)

    def run_gate(self, pr_body=""):
        self.commit("change")
        return qa_rules.check(self.base, "HEAD", pr_body)


SPEC = "tests/e2e/a.spec.ts"


class GateTest(unittest.TestCase):
    def assertBlocked(self, result, needle):
        errors, _ = result
        self.assertTrue(any(needle in m for _, m in errors), f"expected '{needle}' in {errors}")

    def assertAllowed(self, result):
        errors, _ = result
        self.assertEqual(errors, [])

    # Behaviour kept from the old gate
    def test_new_test_allowed(self):
        with Repo() as r:
            r.append(SPEC, "test('b', async () => { expect(3).toBe(3); });\n")
            self.assertAllowed(r.run_gate())

    def test_delete_blocked(self):
        with Repo() as r:
            r.git("rm", "-q", SPEC)
            self.assertBlocked(r.run_gate(), "deleted")

    def test_only_blocked(self):
        with Repo() as r:
            r.append(SPEC, "test.only('x', async () => {});\n")
            self.assertBlocked(r.run_gate(), "Focused")

    def test_skip_without_reason_blocked(self):
        with Repo() as r:
            r.append(SPEC, "test.skip('x', async () => {});\n")
            self.assertBlocked(r.run_gate(), "NOT_RUN")

    def test_conditional_skip_with_reason_allowed(self):
        with Repo() as r:
            r.append(SPEC, "test.skip(!X, 'NOT_RUN: X not set');\n")
            self.assertAllowed(r.run_gate())

    def test_describe_skip_blocked(self):
        with Repo() as r:
            r.append(SPEC, "test.describe.skip('x', () => {});\n")
            self.assertBlocked(r.run_gate(), "NOT_RUN")

    # 1. Rename / move
    def test_rename_to_bak_blocked(self):
        with Repo() as r:
            r.git("mv", SPEC, SPEC + ".bak")
            self.assertBlocked(r.run_gate(), "no longer runs")

    def test_move_out_of_tests_blocked(self):
        with Repo() as r:
            os.makedirs(r.path("old"))
            r.git("mv", SPEC, "old/a.spec.ts")
            self.assertBlocked(r.run_gate(), "no longer runs")

    def test_move_inside_tests_allowed(self):
        with Repo() as r:
            os.makedirs(r.path("tests/smoke"))
            r.git("mv", SPEC, "tests/smoke/a.spec.ts")
            self.assertAllowed(r.run_gate())

    # 2. Assertions
    def test_removed_expect_blocked(self):
        with Repo() as r:
            r.replace(SPEC, "  expect(2).toBe(2);\n", "")
            self.assertBlocked(r.run_gate(), "expect() calls decreased")

    def test_loosened_assertion_blocked(self):
        with Repo() as r:
            r.replace(SPEC, "toBe(2)", "toBeTruthy()")
            self.assertBlocked(r.run_gate(), "loose assertion")

    def test_expect_soft_blocked(self):
        with Repo() as r:
            r.replace(SPEC, "expect(2).toBe(2)", "expect.soft(2).toBe(2)")
            self.assertBlocked(r.run_gate(), "loose assertion")

    def test_documented_assertion_change_is_warning(self):
        with Repo() as r:
            r.replace(SPEC, "  expect(2).toBe(2);\n", "")
            errors, warnings = r.run_gate("Fix\nQA-ASSERTION-CHANGE: duplicate check removed\n")
            self.assertEqual(errors, [])
            self.assertTrue(any("decreased" in m for _, m in warnings))

    def test_strengthened_assertion_allowed(self):
        with Repo() as r:
            r.replace(SPEC, "expect(2).toBe(2);", "expect(2).toBe(2);\n  expect(4).toBe(4);")
            self.assertAllowed(r.run_gate())

    # 3. Skip / focus patterns
    def test_skip_true_with_reason_blocked(self):
        with Repo() as r:
            r.append(SPEC, "test.skip(true, 'NOT_RUN: whatever');\n")
            self.assertBlocked(r.run_gate(), "Unconditional")

    def test_multiline_skip_with_reason_allowed(self):
        with Repo() as r:
            r.append(SPEC, "test.skip(\n  !X,\n  'NOT_RUN: X not set'\n);\n")
            self.assertAllowed(r.run_gate())

    def test_fixme_without_reason_blocked(self):
        with Repo() as r:
            r.append(SPEC, "test.fixme('x', async () => {});\n")
            self.assertBlocked(r.run_gate(), ".fixme() added without")

    def test_fixme_with_reason_allowed(self):
        with Repo() as r:
            r.append(SPEC, "test.fixme(!X, 'NOT_RUN: X not set');\n")
            self.assertAllowed(r.run_gate())

    def test_xit_blocked(self):
        with Repo() as r:
            r.append(SPEC, "xit('x', () => {});\n")
            self.assertBlocked(r.run_gate(), "xit")

    def test_only_with_space_blocked(self):
        with Repo() as r:
            r.append(SPEC, "test .only('x', () => {});\n")
            self.assertBlocked(r.run_gate(), "Focused")

    def test_skip_outside_tests_blocked(self):
        with Repo() as r:
            r.write("src/b.spec.ts", "test.skip('x', () => {});\n")
            self.assertBlocked(r.run_gate(), "NOT_RUN")

    def test_templates_ignored(self):
        with Repo() as r:
            r.append("templates/t.spec.ts", "test.only('x', () => {});\n")
            r.replace("templates/t.spec.ts", "  expect(2).toBe(2);\n", "")
            self.assertAllowed(r.run_gate())

    def test_commented_skip_ignored(self):
        with Repo() as r:
            r.append(SPEC, "// test.skip('x') is forbidden, see AGENT_QA.md\n")
            self.assertAllowed(r.run_gate())


if __name__ == "__main__":
    unittest.main(verbosity=2)
