#!/usr/bin/env python3
"""Self-test for qa_summary.py verdicts.

Run: python3 .github/scripts/test_qa_summary.py
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qa_summary  # noqa: E402

LIST = "# protected list\nGF-01 | api | auth | 401 without a token\nGF-02 | api | update | new text is shown\n"
AUTH, UPDATE = ("auth @GF-01", "expected"), ("update @GF-2", "expected")


def report(*tests, project="api", errors=()):
    """tests: (title, status[, error message]) -> minimal Playwright JSON report."""
    stats = {k: 0 for k in ("expected", "unexpected", "flaky", "skipped")}
    specs = []
    for title, status, *msg in tests:
        stats[status] += 1
        specs.append({"title": title, "tags": [], "id": "id-" + title[:4], "tests": [
            {"status": status, "projectName": project, "results": [{"errors": [{"message": m} for m in msg]}]}]})
    return {"suites": [{"title": "user.spec.ts", "file": "user.spec.ts", "specs": specs, "suites": []}],
            "errors": list(errors), "stats": stats}


class SummaryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        for k in ("QA_ALLOW_NOT_RUN", "GITHUB_STEP_SUMMARY"):
            os.environ.pop(k, None)

    def tearDown(self):
        self.tmp.cleanup()
        os.environ.pop("QA_ALLOW_NOT_RUN", None)

    def file(self, name, content):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content if isinstance(content, str) else json.dumps(content))
        return path

    def verdict(self, rep, *extra, flows=LIST, bypass=False, exit_code="0"):
        """-> (exit code, verdict, full output)"""
        if bypass:
            os.environ["QA_ALLOW_NOT_RUN"] = "true"
        argv = ["results", self.file("r.json", rep) if rep is not None else "/nonexistent.json"]
        if flows is not None:
            argv += ["--mandatory", self.file("m.txt", flows)]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = qa_summary.main([*argv, "--exit-code", exit_code, *extra])
        text = out.getvalue()
        return code, text.splitlines()[0].replace("## QA Gate: ", ""), text

    def assertVerdict(self, got, code, verdict, needle=""):
        self.assertEqual(got[:2], (code, verdict), got[2])
        self.assertIn(needle, got[2])

    def test_all_mandatory_pass(self):
        self.assertVerdict(self.verdict(report(AUTH, UPDATE)), 0, "PASS", "401 without a token")

    # Fail closed
    def test_no_usable_list_never_passes(self):
        cases = {"none given": None, "empty": "", "comments only": "# GF-01 x\n", "old format": "GF-01 auth\n",
                 "blank column": "GF-01 | api | auth | \n"}
        for name, flows in cases.items():
            with self.subTest(name):
                self.assertVerdict(self.verdict(report(AUTH), flows=flows, bypass=True), 1, "INCOMPLETE (NOT_RUN)")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(qa_summary.main(["results", self.file("r.json", report(AUTH)), "--mandatory", "/nope"]), 1)

    def test_nothing_executed_never_green(self):
        for rep in (report(), report(("auth @GF-01", "skipped"))):
            self.assertVerdict(self.verdict(rep, bypass=True), 1, "INCOMPLETE (NOT_RUN)")
        os.environ["QA_ALLOW_NOT_RUN"] = "true"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(qa_summary.main(["not-run", "no tests"]), 1)

    def test_no_report_is_fail(self):
        self.assertVerdict(self.verdict(None), 1, "FAIL")
        self.assertVerdict(self.verdict("not json"), 1, "FAIL")

    # Mandatory flows
    def test_mandatory_missing_or_skipped_blocks_even_with_bypass(self):
        self.assertVerdict(self.verdict(report(AUTH, ("other", "expected")), bypass=True), 1, "INCOMPLETE", "'update' is MISSING")
        self.assertVerdict(self.verdict(report(AUTH, ("update @GF-02", "skipped")), bypass=True), 1, "INCOMPLETE", "is NOT_RUN")

    def test_mandatory_needs_the_listed_test_and_project(self):
        self.assertVerdict(self.verdict(report(AUTH, ("something else @GF-02", "expected"))), 1, "INCOMPLETE")
        self.assertVerdict(self.verdict(report(AUTH, UPDATE, project="e2e")), 1, "INCOMPLETE")
        self.assertVerdict(self.verdict(report(AUTH, ("update", "expected"))), 1, "INCOMPLETE")

    def test_tag_on_describe_counts(self):
        rep = report(UPDATE)
        rep["suites"][0]["suites"] = [{"title": "Permissions @GF-01", "specs": report(("auth", "expected"))["suites"][0]["specs"]}]
        rep["stats"]["expected"] = 2
        self.assertVerdict(self.verdict(rep), 0, "PASS")

    def test_flaky_is_fail(self):
        self.assertVerdict(self.verdict(report(("auth @GF-01", "flaky"), UPDATE)), 1, "FAIL")

    # Other skips
    def test_other_skips(self):
        rep = report(AUTH, UPDATE, ("c", "skipped"))
        self.assertVerdict(self.verdict(rep), 1, "FAIL")
        self.assertVerdict(self.verdict(rep, bypass=True), 0, "INCOMPLETE")

    # A report that contradicts the run
    def test_contradictions_are_fail(self):
        self.assertVerdict(self.verdict(report(AUTH, UPDATE), exit_code="1"), 1, "FAIL", "exited with 1")
        self.assertVerdict(self.verdict(report(AUTH, UPDATE), exit_code=""), 1, "FAIL")
        self.assertVerdict(self.verdict(report(AUTH, UPDATE, errors=[{"message": "x"}])), 1, "FAIL", "outside the tests")
        rep = report(AUTH, UPDATE)
        rep["stats"]["unexpected"] = 1
        self.assertVerdict(self.verdict(rep), 1, "FAIL", "do not match")

    # Before and after
    def test_red_then_green(self):
        now = report(AUTH, UPDATE)
        red = report(("auth @GF-01", "unexpected", "Error: \x1b[2mexpect(\x1b[22mreceived).toBe(expected)\n401 | 200"), UPDATE)
        infra = report(("auth @GF-01", "unexpected", "apiRequestContext.get: connect ECONNREFUSED"), UPDATE)
        green = report(AUTH, UPDATE)
        self.assertVerdict(self.verdict(now, "--bug-fix", "--base-results", self.file("b.json", red)), 0, "PASS", "401 \\| 200")
        for name, before in (("infra", infra), ("green", green)):
            with self.subTest(name):
                path = self.file("b.json", before)
                self.assertVerdict(self.verdict(now, "--bug-fix", "--base-results", path), 1, "FAIL", "no test failed before it")
                self.assertVerdict(self.verdict(now, "--base-results", path), 0, "PASS")
        self.assertVerdict(self.verdict(now, "--bug-fix", "--base-results", "/nope"), 1, "FAIL", "could not be tested")


if __name__ == "__main__":
    unittest.main(verbosity=2)
