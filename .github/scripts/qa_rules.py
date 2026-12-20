#!/usr/bin/env python3
"""QA rules gate: block changes that weaken or hide tests (see qa/AGENT_QA.md).

Usage: qa_rules.py <base_sha> [head_ref]

Checks the diff base...head for:
  1. Test files deleted, or renamed/moved so they no longer run (status D / R).
  2. Fewer expect() calls than before, or strict assertions swapped for loose
     ones. Downgraded to a warning when the PR body has a line
     "QA-ASSERTION-CHANGE: <reason>" (documented change, rule 3 in AGENT_QA.md).
  3. Focus and skip markers: .only, fit/fdescribe, xit/xtest/xdescribe,
     skip/fixme without a 'NOT_RUN:' reason, and unconditional skip(true, ...).

Env: PR_BODY (optional), GITHUB_STEP_SUMMARY (optional).
Exit code 1 when any error is found.
"""
import os
import re
import subprocess
import sys

# Files the gate looks at. templates/ are copy-me examples and never run.
PATHSPEC = [
    "tests/",
    ":(glob)**/*.spec.*",
    ":(glob)**/*.test.*",
    ":(exclude,glob)templates/**",
]
RUN_DIR = "tests/"  # the CI job runs `npx playwright test tests/`
SPEC_RE = re.compile(r"\.(spec|test)\.[cm]?[jt]sx?$")

EXPECT_RE = re.compile(r"\bexpect\s*(?:\.\s*soft\s*)?\(")
LOOSE_RE = re.compile(
    r"\.\s*(?:toBeTruthy|toBeDefined|toBeFalsy)\s*\(\s*\)"
    r"|\.\s*not\s*\.\s*(?:toBeNull|toBeUndefined)\s*\(\s*\)"
    r"|\.\s*toBeGreaterThanOrEqual\s*\(\s*0\s*\)"
    r"|\bexpect\s*\.\s*soft\s*\("
)
ONLY_RE = re.compile(r"\b(?:test|it|describe)(?:\s*\.\s*describe)?\s*\.\s*only\s*\(")
FOCUS_RE = re.compile(r"\bf(?:it|describe)\s*\(")
XSKIP_RE = re.compile(r"\bx(?:it|test|describe)\s*\(")
SKIP_RE = re.compile(r"\b(?:test|it|describe)(?:\s*\.\s*describe)?\s*\.\s*(skip|fixme)\s*\(")
UNCONDITIONAL_RE = re.compile(r"^\s*(?:true|1|!0|!false)\s*(?:,|$)")
DOC_RE = re.compile(r"^\s*QA-ASSERTION-CHANGE:\s*\S", re.MULTILINE)


def git(*args):
    return subprocess.run(
        ["git", *args], check=True, capture_output=True, text=True
    ).stdout


def is_runnable(path):
    return path.startswith(RUN_DIR) and bool(SPEC_RE.search(path))


def call_args(text, open_idx, limit=600):
    """Text between the '(' at open_idx and its matching ')' (or end of text)."""
    depth = 0
    for i in range(open_idx, min(len(text), open_idx + limit)):
        c = text[i]
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return text[open_idx + 1 : i]
    return text[open_idx + 1 : open_idx + limit]


def strip_comment(line):
    s = line.strip()
    if s.startswith("//") or s.startswith("*") or s.startswith("/*"):
        return ""
    return line


def parse_hunks(diff):
    """Yield (path, added_block, removed_block) per hunk; blocks are lists of lines."""
    path = None
    added, removed = [], []
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            if path is not None and (added or removed):
                yield path, added, removed
            path, added, removed = None, [], []
        elif line.startswith("+++ "):
            p = line[4:]
            path = p[2:] if p.startswith("b/") else p
        elif line.startswith("--- "):
            continue
        elif line.startswith("@@"):
            if path is not None and (added or removed):
                yield path, added, removed
            added, removed = [], []
        elif line.startswith("+"):
            added.append(strip_comment(line[1:]))
        elif line.startswith("-"):
            removed.append(strip_comment(line[1:]))
    if path is not None and (added or removed):
        yield path, added, removed


def check(base, head="HEAD", pr_body=""):
    errors, warnings = [], []
    rng = f"{base}...{head}"

    # 1. Deleted or renamed-away test files.
    status = git("diff", "--name-status", "-M", "--diff-filter=DR", rng, "--", *PATHSPEC)
    for row in status.splitlines():
        parts = row.split("\t")
        if parts[0] == "D":
            errors.append((parts[1], "Test file deleted"))
        elif parts[0].startswith("R"):
            old, new = parts[1], parts[2]
            if is_runnable(old) and not is_runnable(new):
                errors.append(
                    (new, f"Test file renamed/moved so it no longer runs: {old} -> {new}")
                )

    # 2 and 3. Line-level checks on added/removed code in test files.
    diff = git("diff", "-U0", "-M", rng, "--", *PATHSPEC)
    exp_added = exp_removed = loose_added = loose_removed = 0
    for path, added, removed in parse_hunks(diff):
        add_txt, rem_txt = "\n".join(added), "\n".join(removed)
        exp_added += len(EXPECT_RE.findall(add_txt))
        exp_removed += len(EXPECT_RE.findall(rem_txt))
        loose_added += len(LOOSE_RE.findall(add_txt))
        loose_removed += len(LOOSE_RE.findall(rem_txt))

        if ONLY_RE.search(add_txt) or FOCUS_RE.search(add_txt):
            errors.append((path, "Focused test added (.only / fit / fdescribe)"))
        if XSKIP_RE.search(add_txt):
            errors.append((path, "xit/xtest/xdescribe added; use test.skip(cond, 'NOT_RUN: ...')"))
        for m in SKIP_RE.finditer(add_txt):
            kind = m.group(1)
            args = call_args(add_txt, m.end() - 1)
            if UNCONDITIONAL_RE.match(args):
                errors.append((path, f"Unconditional .{kind}(true, ...) added; skip must depend on a condition"))
            elif "NOT_RUN:" not in args:
                errors.append((path, f".{kind}() added without a 'NOT_RUN:' reason"))

    documented = bool(DOC_RE.search(pr_body or ""))
    findings = []
    if exp_removed > exp_added:
        findings.append(f"expect() calls decreased by {exp_removed - exp_added} ({exp_removed} removed, {exp_added} added)")
    if exp_removed > 0 and loose_added > loose_removed:
        findings.append(f"{loose_added - loose_removed} loose assertion(s) (toBeTruthy/toBeDefined/expect.soft/...) replaced removed assertions")
    for f in findings:
        if documented:
            warnings.append(("", f"{f}. Documented via QA-ASSERTION-CHANGE in the PR body."))
        else:
            errors.append(("", f"{f}. Add a 'QA-ASSERTION-CHANGE: <reason>' line to the PR body if this is a documented fix (AGENT_QA.md rule 3)."))
    return errors, warnings


def annotate(level, path, msg):
    loc = f" file={path}" if path else ""
    print(f"::{level}{loc}::{msg}")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    base = sys.argv[1]
    head = sys.argv[2] if len(sys.argv) > 2 else "HEAD"
    errors, warnings = check(base, head, os.environ.get("PR_BODY", ""))
    for p, m in errors:
        annotate("error", p, m)
    for p, m in warnings:
        annotate("warning", p, m)

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(f"## QA rules: {'FAIL' if errors else 'PASS'}\n\n")
            for level, items in (("error", errors), ("warning", warnings)):
                for p, m in items:
                    fh.write(f"- **{level}** {('`' + p + '` ') if p else ''}{m}\n")
            if not errors and not warnings:
                fh.write("No deleted/renamed tests, weakened assertions, or unreasoned skips found.\n")
    print(f"QA rules: {len(errors)} error(s), {len(warnings)} warning(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
