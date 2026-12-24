#!/usr/bin/env python3
"""Turn a Playwright run into a QA verdict (see qa/AGENT_QA.md, section 4).

Usage:
  qa_summary.py not-run "<reason>"  --mandatory <file>    nothing was executed
  qa_summary.py results <json-file> --mandatory <file>    Playwright JSON reporter output
      [--exit-code <n>]      what the Playwright process itself returned
      [--base-results <json-file>]  the same tests run against the app BEFORE the PR
      [--bug-fix]            require a test that failed before the PR and passes after it

--mandatory names the protected list of golden flows, one row per proving test:

    GF-<n> | <Playwright project> | <test title> | <expected result>

In CI it is read from the PR's BASE commit, so a PR cannot shorten it. Every row must
match a test tagged @GF-<n> in that project, and that test must run and pass. A list
that is missing, empty or malformed stops the verdict: with nothing listed there is
nothing to be complete against.

Verdicts:
  FAIL        failed or flaky tests, no JSON report, an error outside the tests, or a
              Playwright exit code that contradicts the report       -> exit 1
  FAIL        some non-mandatory tests skipped (NOT_RUN)             -> exit 1
  FAIL        --bug-fix without a proven red -> green test           -> exit 1
  INCOMPLETE  no usable mandatory list, a mandatory flow missing or
              skipped, or no test executed at all                    -> exit 1, always
  INCOMPLETE  some non-mandatory tests skipped, QA_ALLOW_NOT_RUN=true -> warning, exit 0
  PASS        every test ran and passed on the first try             -> exit 0

Skipped tests are never counted as PASS. A flaky test (passed only on retry) is a FAIL.
"""
import argparse
import json
import os
import re
import sys

GF_RE = re.compile(r"@?GF-(\d+)\b")
ROW_RE = re.compile(r"^GF-(\d+)$")
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


class ListError(Exception):
    """The mandatory flow list cannot be used."""


def write_summary(lines):
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))


def allow_not_run():
    return os.environ.get("QA_ALLOW_NOT_RUN", "").strip().lower() == "true"


def run_url():
    env = os.environ
    if env.get("GITHUB_SERVER_URL") and env.get("GITHUB_REPOSITORY") and env.get("GITHUB_RUN_ID"):
        return f"{env['GITHUB_SERVER_URL']}/{env['GITHUB_REPOSITORY']}/actions/runs/{env['GITHUB_RUN_ID']}"
    return ""


def evidence_rows():
    env = os.environ
    return [
        "| Evidence | Value |",
        "|---|---|",
        f"| Run | {run_url() or 'MISSING (not a CI run, not valid as evidence)'} |",
        f"| App version tested | `{env.get('QA_TESTED_SHA') or env.get('GITHUB_SHA') or 'unknown'}` |",
        f"| App version before the PR | `{env.get('QA_BASE_SHA') or 'not run'}` |",
        f"| BASE_URL | `{env.get('BASE_URL') or 'unset'}` |",
        f"| API_URL | `{env.get('API_URL') or 'unset'}` |",
        f"| QA_ALLOW_NOT_RUN | `{'true' if allow_not_run() else 'false'}` |",
    ]


def cell(text):
    """Text that is safe inside one Markdown table cell."""
    text = ANSI_RE.sub("", str(text)).replace("|", "\\|").replace("`", "'")
    return " ".join(text.split())[:200]


def load_mandatory(path):
    """[{gf, project, title, expected}] from the protected list, or ListError."""
    if not path or not os.path.isfile(path):
        raise ListError(f"mandatory flow list '{path or '(none given)'}' not found")
    rows = []
    with open(path, encoding="utf-8") as fh:
        for number, line in enumerate(fh, 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = [p.strip() for p in line.split("|")]
            m = ROW_RE.match(parts[0])
            if not m or len(parts) != 4 or not all(parts):
                raise ListError(f"{path}:{number} is not 'GF-<n> | project | test title | expected result'")
            rows.append({"gf": int(m.group(1)), "project": parts[1], "title": parts[2], "expected": parts[3]})
    if not rows:
        raise ListError(f"mandatory flow list '{path}' is empty")
    return rows


def collect_tests(report):
    """One dict per test in a Playwright JSON report."""
    found = []

    def walk(suite, prefix, file):
        title = " ".join(t for t in (prefix, suite.get("title", "")) if t)
        file = suite.get("file") or file
        for spec in suite.get("specs", []):
            full = " ".join(t for t in (title, spec.get("title", ""), " ".join(spec.get("tags", []))) if t)
            for test in spec.get("tests", []):
                errors = []
                for res in test.get("results", []):
                    errors += [e.get("message", "") for e in (res.get("errors") or [res.get("error") or {}])]
                found.append({
                    "file": spec.get("file") or file, "title": spec.get("title", ""), "full": full,
                    "id": spec.get("id", ""), "project": test.get("projectName", ""),
                    "status": test.get("status", ""), "errors": [ANSI_RE.sub("", e) for e in errors if e],
                })
        for child in suite.get("suites", []):
            walk(child, title, file)

    for suite in report.get("suites", []):
        walk(suite, "", "")
    return found


def bare(title):
    return " ".join(GF_RE.sub("", title).split())


def mandatory_status(tests, mandatory):
    """Each mandatory row with its status: PASS | FAIL | NOT_RUN | MISSING, and the test id."""
    out = []
    for row in mandatory:
        hits = [t for t in tests if t["project"] == row["project"] and bare(t["title"]) == bare(row["title"])
                and row["gf"] in {int(n) for n in GF_RE.findall(t["full"])}]
        statuses = {t["status"] for t in hits}
        if not hits:
            status = "MISSING"
        elif statuses & {"unexpected", "flaky"}:
            status = "FAIL"
        elif statuses == {"expected"}:
            status = "PASS"
        else:
            status = "NOT_RUN"
        out.append({**row, "status": status, "id": ", ".join(t["id"] for t in hits if t["id"])})
    return out


def red_green(before, after):
    """Tests that failed an expect() on the old app and pass on the new one.

    A test that failed for another reason (app down, timeout in setup) proves nothing.
    """
    key = lambda t: (t["project"], t["file"], t["full"])  # noqa: E731
    now = {key(t): t for t in after}
    proven = []
    for t in before:
        failure = next((e for e in t["errors"] if "expect(" in e), "")
        if t["status"] == "unexpected" and failure and now.get(key(t), {}).get("status") == "expected":
            proven.append({**t, "failure": failure})
    return proven


def read_report(path):
    if not path or not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except ValueError:
        return None


def nothing_ran(reason, detail=""):
    write_summary([
        "## QA Gate: INCOMPLETE (NOT_RUN)",
        "",
        f"No verdict: {reason}",
        "Nothing was proven, so no PASS is claimed (AGENT_QA.md rule 6). QA_ALLOW_NOT_RUN does not apply here.",
        *([detail] if detail else []),
        "",
        *evidence_rows(),
    ])
    print(f"::error::QA INCOMPLETE: {reason}")
    return 1


def from_results(path, mandatory, exit_code=None, base_path="", bug_fix=False):
    report = read_report(path)
    if report is None:
        write_summary(["## QA Gate: FAIL", "",
                       f"Playwright produced no readable JSON report at `{path}` (the run itself failed).", "",
                       *evidence_rows()])
        print("::error::Playwright run produced no report")
        return 1
    tests = collect_tests(report)
    count = lambda s: sum(t["status"] == s for t in tests)  # noqa: E731
    passed, failed, flaky, skipped = (count(s) for s in ("expected", "unexpected", "flaky", "skipped"))
    flows = mandatory_status(tests, mandatory)
    open_flows = [f for f in flows if f["status"] != "PASS"]

    problems = []
    if failed:
        problems.append(f"{failed} test(s) failed")
    if flaky:
        problems.append(f"{flaky} flaky test(s) passed only on retry")
    if report.get("errors"):
        problems.append(f"{len(report['errors'])} error(s) outside the tests")
    if exit_code not in (None, 0) and not failed:
        problems.append(f"Playwright exited with {exit_code}, but its report shows no failed test")
    stats = report.get("stats", {})
    if any(int(stats.get(s, n)) != n for s, n in (("expected", passed), ("unexpected", failed), ("skipped", skipped))):
        problems.append("the report's totals do not match its own list of tests")

    before = read_report(base_path) if base_path else None
    proven = red_green(collect_tests(before), tests) if before else []
    if bug_fix and not proven:
        problems.append("this PR is labelled as a bug fix, but no test failed before it and passed after it")

    bypass = allow_not_run()
    if not problems and passed == 0:
        return nothing_ran(f"Playwright found {skipped} test(s), and none was executed")
    if problems:
        verdict = "FAIL"
    elif open_flows:
        verdict = "INCOMPLETE"
    elif skipped:
        verdict = "INCOMPLETE" if bypass else "FAIL"
        if not bypass:
            problems.append(f"{skipped} test(s) NOT_RUN (skipped). QA_ALLOW_NOT_RUN=true reports this as INCOMPLETE")
    else:
        verdict = "PASS"

    lines = [
        f"## QA Gate: {verdict}", "",
        "| Status | Count |", "|---|---|",
        f"| PASS | {passed} |",
        f"| FAIL | {failed} |",
        f"| FLAKY (passed only on retry, counts as FAIL) | {flaky} |",
        f"| NOT_RUN (skipped) | {skipped} |", "",
        "| Mandatory flow | Test | Where | Expected result | Status | Test id |", "|---|---|---|---|---|---|",
        *[f"| GF-{f['gf']:02d} | {cell(f['title'])} | {cell(f['project'])} | {cell(f['expected'])} | {f['status']} | {cell(f['id'] or '-')} |"
          for f in flows], "",
    ]
    if base_path:
        lines += ["### Before and after this PR", ""]
        if before is None:
            lines += ["The app before the PR could not be tested, so nothing is proven about it.", ""]
        elif proven:
            lines += ["These tests failed on the app before the PR and pass now:", "",
                      "| Test | Failure before the PR | Test id |", "|---|---|---|",
                      *[f"| {cell(t['full'])} | {cell(t['failure'])} | {cell(t['id'])} |" for t in proven], ""]
        else:
            lines += ["No test changed from failing to passing. That is normal for a PR that fixes no bug.", ""]
    write_summary(lines + evidence_rows() + ["", "Skipped tests are NOT_RUN, not PASS."])

    print(f"::notice::{verdict}: {passed} passed, {failed} failed, {flaky} flaky, {skipped} not run; "
          f"{len(flows) - len(open_flows)} of {len(flows)} mandatory tests passed")
    for t in proven:
        print(f"::notice::Failed before this PR and passes now: {cell(t['full'])} ({cell(t['failure'])})")
    for p in problems:
        print(f"::error::QA FAIL: {p}")
    for f in open_flows:
        print(f"::error::Mandatory flow GF-{f['gf']:02d} '{f['title']}' is {f['status']}")
    if verdict == "INCOMPLETE" and not open_flows:
        print(f"::warning::QA_ALLOW_NOT_RUN=true: {skipped} test(s) NOT_RUN. Verdict INCOMPLETE, not PASS.")
    return 1 if problems or open_flows else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("not-run", "results"))
    parser.add_argument("value")
    parser.add_argument("--mandatory", default="")
    parser.add_argument("--exit-code", default="")
    parser.add_argument("--base-results", default="")
    parser.add_argument("--bug-fix", action="store_true")
    args = parser.parse_args(argv)
    if args.mode == "not-run":
        return nothing_ran(args.value)
    try:
        mandatory = load_mandatory(args.mandatory)
    except ListError as err:
        return nothing_ran(str(err), "List the flows that must always work in qa/mandatory_flows.txt on the base branch.")
    # An empty or odd exit code means the test step never finished: treat it as a failure.
    exit_code = int(args.exit_code) if args.exit_code.isdigit() else 1
    return from_results(args.value, mandatory, exit_code, args.base_results, args.bug_fix)


if __name__ == "__main__":
    sys.exit(main())
