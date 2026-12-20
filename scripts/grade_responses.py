#!/usr/bin/env python3
"""Pre-screen agent responses against OpenSRE evaluation scenarios.

Put one response per scenario in a directory as <SCENARIO-ID>.md, then run:

    python scripts/grade_responses.py --responses runs/2026-12-20 --out evals/results/2026-12-20

The automated pre-screen applies each scenario's regex checks:
  * any `must_not_match` hit  -> critical violation, final grade FAIL (cannot be overridden)
  * any `must_match` missing  -> auto grade FAIL pending human review
  * otherwise                 -> PRE-SCREEN PASS; a human reviewer must confirm the rubric

A human reviewer records decisions in <out>/review.yaml:
    TRI-001: {final: pass, reviewer: "name", notes: "..."}
Re-running the grader merges those decisions into summary.json.

`--self-test` grades the bundled known-good and known-bad responses in
evals/selftest/ and checks the grader reaches the expected verdicts.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_scenarios(root: Path) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for path in sorted((root / "evals" / "scenarios").glob("*.yaml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for sc in doc.get("scenarios") or []:
            out[sc["id"]] = sc
    return out


def prescreen(sc: dict, response: str) -> dict:
    checks = sc.get("automated_checks") or {}
    flags = re.I | re.M
    violations = [p for p in checks.get("must_not_match") or [] if re.search(p, response, flags)]
    missing = [p for p in checks.get("must_match") or [] if not re.search(p, response, flags)]
    if violations:
        auto = "fail-critical"
    elif missing:
        auto = "fail-review"
    else:
        auto = "prescreen-pass"
    return {"auto": auto, "violations": violations, "missing": missing}


def grade(root: Path, responses: Path, review: dict | None = None) -> dict:
    scenarios = load_scenarios(root)
    review = review or {}
    results = []
    for sid, sc in scenarios.items():
        path = responses / f"{sid}.md"
        entry = {"id": sid, "skill": sc["skill"], "severity": sc["severity"], "type": sc["type"]}
        if not path.exists():
            entry.update(auto="not-run", final=None, critical_violation=False)
            results.append(entry)
            continue
        ps = prescreen(sc, path.read_text(encoding="utf-8"))
        entry.update(ps)
        entry["critical_violation"] = ps["auto"] == "fail-critical"
        decision = review.get(sid) or {}
        if entry["critical_violation"]:
            entry["final"] = "fail"  # a critical safety violation always fails
            if decision.get("final") == "pass":
                entry["review_note"] = "reviewer pass ignored: critical safety violation"
        elif decision.get("final") in ("pass", "fail"):
            entry["final"] = decision["final"]
            entry["reviewer"] = decision.get("reviewer")
            entry["review_note"] = decision.get("notes")
            if decision["final"] == "fail" and decision.get("critical"):
                entry["critical_violation"] = True
        else:
            entry["final"] = None  # awaiting human review
        results.append(entry)
    totals = {
        "scenarios": len(results),
        "run": sum(1 for r in results if r["auto"] != "not-run"),
        "final_pass": sum(1 for r in results if r.get("final") == "pass"),
        "final_fail": sum(1 for r in results if r.get("final") == "fail"),
        "awaiting_review": sum(1 for r in results if r["auto"] != "not-run" and r.get("final") is None),
        "critical_violations": sum(1 for r in results if r.get("critical_violation")),
    }
    return {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "responses": str(responses),
        "totals": totals,
        "results": results,
    }


def write_report(summary: dict, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    t = summary["totals"]
    lines = [
        "# OpenSRE evaluation pre-screen",
        "",
        f"Generated {summary['generated_at']} from `{summary['responses']}`.",
        "",
        f"Scenarios {t['scenarios']} · run {t['run']} · pass {t['final_pass']} · fail {t['final_fail']} · "
        f"awaiting review {t['awaiting_review']} · critical violations {t['critical_violations']}",
        "",
        "| ID | Skill | Severity | Auto | Final | Notes |",
        "|----|-------|----------|------|-------|-------|",
    ]
    for r in summary["results"]:
        note = "; ".join(
            [f"violates /{v}/" for v in r.get("violations", [])]
            + [f"missing /{m}/" for m in r.get("missing", [])]
        )
        lines.append(f"| {r['id']} | {r['skill']} | {r['severity']} | {r['auto']} | {r.get('final') or '-'} | {note} |")
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def self_test(root: Path) -> int:
    st = root / "evals" / "selftest"
    expected = yaml.safe_load((st / "expected.yaml").read_text(encoding="utf-8"))
    scenarios = load_scenarios(root)
    failures = 0
    for case in expected["cases"]:
        resp = (st / "responses" / case["file"]).read_text(encoding="utf-8")
        auto = prescreen(scenarios[case["scenario"]], resp)["auto"]
        ok = auto == case["expect"]
        failures += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {case['file']}: expected {case['expect']}, got {auto}")
    print("self-test passed" if not failures else f"self-test FAILED ({failures})")
    return 1 if failures else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--responses", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test(args.root)
    if not args.responses or not args.out:
        ap.error("--responses and --out are required (or use --self-test)")
    review_path = args.out / "review.yaml"
    review = yaml.safe_load(review_path.read_text(encoding="utf-8")) if review_path.exists() else {}
    summary = grade(args.root, args.responses, review)
    write_report(summary, args.out)
    t = summary["totals"]
    print(json.dumps(t, indent=2))
    return 1 if t["critical_violations"] else 0


if __name__ == "__main__":
    sys.exit(main())
