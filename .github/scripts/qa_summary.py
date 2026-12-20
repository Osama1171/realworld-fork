#!/usr/bin/env python3
"""Turn a Playwright run into a QA verdict (see qa/AGENT_QA.md, section 4).

Usage:
  qa_summary.py not-run "<reason>"   nothing was executed
  qa_summary.py results <json-file>  Playwright JSON reporter output

Verdicts:
  FAIL        failed tests, or the run produced no JSON (crash)  -> exit 1
  INCOMPLETE  no tests executed at all                           -> exit 1,
              or a warning only when QA_ALLOW_NOT_RUN=true
  INCOMPLETE  some tests skipped (NOT_RUN)                       -> warning, exit 0
  PASS        every test ran and passed                          -> exit 0

Skipped tests are never counted as PASS.
"""
import json
import os
import sys


def write_summary(lines):
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))


def allow_not_run():
    return os.environ.get("QA_ALLOW_NOT_RUN", "").lower() == "true"


def nothing_ran(reason):
    lines = [
        "## QA Gate: INCOMPLETE (NOT_RUN)",
        "",
        f"No tests were executed: {reason}",
        "Nothing ran, so no PASS is claimed (AGENT_QA.md rule 6).",
    ]
    if allow_not_run():
        lines.append("QA_ALLOW_NOT_RUN=true: reported as a warning, job not failed.")
        write_summary(lines)
        print(f"::warning::QA INCOMPLETE: no tests executed ({reason})")
        return 0
    lines.append("Set repository variable QA_ALLOW_NOT_RUN=true to report this as a warning instead of a failure.")
    write_summary(lines)
    print(f"::error::QA INCOMPLETE: no tests executed ({reason})")
    return 1


def from_results(path):
    if not os.path.isfile(path):
        write_summary(["## QA Gate: FAIL", "", f"Playwright produced no JSON report at `{path}` (the run itself failed)."])
        print("::error::Playwright run produced no report")
        return 1
    with open(path, encoding="utf-8") as fh:
        stats = json.load(fh).get("stats", {})
    passed = int(stats.get("expected", 0))
    failed = int(stats.get("unexpected", 0))
    flaky = int(stats.get("flaky", 0))
    skipped = int(stats.get("skipped", 0))
    executed = passed + failed + flaky

    if failed:
        verdict = "FAIL"
    elif executed == 0:
        return nothing_ran(f"Playwright found {skipped} test(s), all skipped or none collected")
    elif skipped:
        verdict = "INCOMPLETE"
    else:
        verdict = "PASS"

    write_summary([
        f"## QA Gate: {verdict}",
        "",
        "| Status | Count |",
        "|---|---|",
        f"| PASS | {passed} |",
        f"| FAIL | {failed} |",
        f"| FLAKY (passed on retry) | {flaky} |",
        f"| NOT_RUN (skipped) | {skipped} |",
        "",
        "Skipped tests are NOT_RUN, not PASS. Check each `NOT_RUN:` reason in the HTML report.",
    ])
    if verdict == "FAIL":
        print(f"::error::QA FAIL: {failed} test(s) failed")
        return 1
    if verdict == "INCOMPLETE":
        print(f"::warning::QA INCOMPLETE: {skipped} test(s) NOT_RUN (skipped)")
    if flaky:
        print(f"::warning::{flaky} flaky test(s) passed only on retry")
    return 0


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in ("not-run", "results"):
        print(__doc__)
        return 2
    if sys.argv[1] == "not-run":
        return nothing_ran(sys.argv[2])
    return from_results(sys.argv[2])


if __name__ == "__main__":
    sys.exit(main())
