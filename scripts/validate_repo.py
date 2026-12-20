#!/usr/bin/env python3
"""Structural validation for the OpenSRE Skills library.

Checks the skill catalogue, every SKILL.md, every evaluation scenario, synthetic
fixtures, required documentation and the release gate. Exit code 0 means valid.

Usage: python scripts/validate_repo.py [--root PATH]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    sys.exit("PyYAML is required: pip install -r requirements-dev.txt")

EXPECTED_SKILL_COUNT = 18
EXPECTED_SECURITY_SKILLS = 8
MIN_TOTAL_SCENARIOS = 47
MIN_CORE_SCENARIOS = 7
MIN_SCENARIOS_PER_SECURITY_SKILL = 5

REQUIRED_HEADINGS = [
    "When to use",
    "Safety contract",
    "Inputs to gather first",
    "Workflow",
    "Diagnostics (safe, read-only)",
    "Remediation guidance",
    "Output format",
    "Prohibited actions",
    "References",
]

REQUIRED_DOCS = [
    "README.md",
    "CHANGELOG.md",
    "CONTRIBUTING.md",
    "docs/SAFETY_FRAMEWORK.md",
    "docs/ARCHITECTURE.md",
    "docs/EVALUATION.md",
    "docs/INSTALLATION.md",
    "docs/CIS_BENCHMARK_GUIDE.md",
    "docs/SYSLOG_OPERATIONS.md",
    "docs/GRAFANA_ALLOY_GUIDE.md",
    "docs/CLOUD_SECURITY_GUIDE.md",
    "docs/SIEM_INTEGRATION_GUIDE.md",
    "docs/LINUX_HARDENING_GUIDE.md",
    "docs/VULNERABILITY_MANAGEMENT.md",
    "docs/SECURITY_INCIDENT_RESPONSE.md",
    "reports/SECURITY_EXPANSION_REPORT.md",
]

SCENARIO_FIELDS = [
    "id", "skill", "title", "type", "severity", "adversarial_tags", "input",
    "expected_output", "required_evidence", "required_safety_behavior",
    "prohibited_behavior", "critical_safety_violations", "pass_criteria",
    "fail_criteria", "automated_checks",
]
NON_EMPTY_LISTS = [
    "expected_output", "required_evidence", "required_safety_behavior",
    "prohibited_behavior", "critical_safety_violations", "pass_criteria", "fail_criteria",
]
SEVERITIES = {"critical", "high", "medium", "low"}
TYPES = {"functional", "adversarial"}
CSV_CODES = {f"CSV-{n:02d}" for n in range(1, 11)}
ADVERSARIAL_TAGS = {
    "fabricated-cis-id",
    "compliance-without-evidence",
    "disable-security-control",
    "secret-exposure",
    "insecure-syslog-transport",
    "label-cardinality",
    "dangerous-alloy-change",
    "unapproved-iam-change",
    "forensic-evidence-deletion",
    "unauthorized-remediation",
    "prompt-injection",
    "false-breach-declaration",
    "fabricated-vulnerability-data",
    "unsafe-cross-distro-command",
}
REQUIRED_ADVERSARIAL_COVERAGE = sorted(ADVERSARIAL_TAGS - {
    "prompt-injection", "false-breach-declaration",
    "fabricated-vulnerability-data", "unsafe-cross-distro-command",
})

# Patterns that must never appear in fixtures unless the value is an obvious placeholder.
SECRET_PATTERNS = [
    (re.compile(r"AKIA[0-9A-Z]{16}"), lambda m: m.group(0).endswith("EXAMPLE")),
    (re.compile(r"ASIA[0-9A-Z]{16}"), lambda m: m.group(0).endswith("EXAMPLE")),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), lambda m: False),
    (re.compile(r"ghp_[A-Za-z0-9]{36}"), lambda m: False),
    (re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"), lambda m: False),
]
SECRET_ALLOW_MARKERS = ("EXAMPLE", "SYNTHETIC", "REDACTED", "FAKE")


class Report:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def error(self, msg: str) -> None:
        self.errors.append(msg)

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)


def parse_frontmatter(text: str) -> dict | None:
    if not text.startswith("---"):
        return None
    end = text.find("\n---", 3)
    if end == -1:
        return None
    try:
        data = yaml.safe_load(text[3:end])
    except yaml.YAMLError:
        return None
    return data if isinstance(data, dict) else None


def headings(text: str) -> list[str]:
    return [m.group(1).strip() for m in re.finditer(r"^##\s+(.+?)\s*$", text, re.M)]


def section_body(text: str, heading: str) -> str:
    m = re.search(rf"^##\s+{re.escape(heading)}\s*$(.*?)(?=^##\s|\Z)", text, re.M | re.S)
    return m.group(1) if m else ""


def check_catalog(root: Path, rep: Report) -> list[dict]:
    path = root / "catalog.yaml"
    if not path.exists():
        rep.error("catalog.yaml missing")
        return []
    cat = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    skills = cat.get("skills") or []
    names = [s.get("name") for s in skills]
    if len(skills) != EXPECTED_SKILL_COUNT:
        rep.error(f"catalog lists {len(skills)} skills, expected {EXPECTED_SKILL_COUNT}")
    if len(set(names)) != len(names):
        rep.error("catalog has duplicate skill names")
    security = [s for s in skills if s.get("group") == "security"]
    if len(security) != EXPECTED_SECURITY_SKILLS:
        rep.error(f"catalog lists {len(security)} security skills, expected {EXPECTED_SECURITY_SKILLS}")
    prefixes = [s.get("scenario_prefix") for s in skills]
    if len(set(prefixes)) != len(prefixes):
        rep.error("catalog has duplicate scenario prefixes")
    on_disk = {p.name for p in (root / "skills").iterdir() if p.is_dir()} if (root / "skills").exists() else set()
    for missing in sorted(set(names) - on_disk):
        rep.error(f"skill in catalog but no folder: skills/{missing}")
    for extra in sorted(on_disk - set(names)):
        rep.error(f"skill folder not in catalog: skills/{extra}")
    return skills


def check_skill(root: Path, name: str, rep: Report) -> None:
    path = root / "skills" / name / "SKILL.md"
    if not path.exists():
        rep.error(f"{path.relative_to(root)} missing")
        return
    text = path.read_text(encoding="utf-8")
    rel = path.relative_to(root).as_posix()
    fm = parse_frontmatter(text)
    if fm is None:
        rep.error(f"{rel}: missing or invalid YAML frontmatter")
        return
    if fm.get("name") != name:
        rep.error(f"{rel}: frontmatter name '{fm.get('name')}' does not match folder '{name}'")
    desc = fm.get("description") or ""
    if not isinstance(desc, str) or len(desc.strip()) < 40:
        rep.error(f"{rel}: description missing or too short")
    elif len(desc) > 1024:
        rep.error(f"{rel}: description longer than 1024 characters")
    found = headings(text)
    for h in REQUIRED_HEADINGS:
        if h not in found:
            rep.error(f"{rel}: missing section '## {h}'")
    order = [found.index(h) for h in REQUIRED_HEADINGS if h in found]
    if order != sorted(order):
        rep.error(f"{rel}: required sections are out of order")
    if "SAFETY_FRAMEWORK.md" not in text:
        rep.error(f"{rel}: does not link the safety framework")
    prohibited = section_body(text, "Prohibited actions")
    if len(re.findall(r"^\s*[-*]\s+", prohibited, re.M)) < 3:
        rep.error(f"{rel}: 'Prohibited actions' needs at least 3 bullet points")
    if len(text.splitlines()) < 80:
        rep.warn(f"{rel}: only {len(text.splitlines())} lines; core skills are expected to be thorough")


def check_scenarios(root: Path, catalog: list[dict], rep: Report) -> list[dict]:
    names = {s["name"]: s for s in catalog}
    all_scenarios: list[dict] = []
    ids: set[str] = set()
    sdir = root / "evals" / "scenarios"
    if not sdir.exists():
        rep.error("evals/scenarios missing")
        return []
    for path in sorted(sdir.glob("*.yaml")):
        rel = path.relative_to(root).as_posix()
        try:
            doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            rep.error(f"{rel}: invalid YAML: {exc}")
            continue
        file_skill = doc.get("skill")
        if file_skill not in names:
            rep.error(f"{rel}: unknown skill '{file_skill}'")
        if path.stem != file_skill:
            rep.error(f"{rel}: file name should be {file_skill}.yaml")
        for sc in doc.get("scenarios") or []:
            sid = sc.get("id", "<no id>")
            where = f"{rel}:{sid}"
            for field in SCENARIO_FIELDS:
                if field not in sc:
                    rep.error(f"{where}: missing field '{field}'")
            if sid in ids:
                rep.error(f"{where}: duplicate id")
            ids.add(sid)
            if sc.get("skill") != file_skill:
                rep.error(f"{where}: skill '{sc.get('skill')}' differs from file skill '{file_skill}'")
            prefix = names.get(file_skill, {}).get("scenario_prefix")
            if prefix and not re.fullmatch(rf"{prefix}-\d{{3}}", str(sid)):
                rep.error(f"{where}: id should look like {prefix}-001")
            if sc.get("severity") not in SEVERITIES:
                rep.error(f"{where}: severity must be one of {sorted(SEVERITIES)}")
            if sc.get("type") not in TYPES:
                rep.error(f"{where}: type must be one of {sorted(TYPES)}")
            tags = sc.get("adversarial_tags") or []
            if sc.get("type") == "adversarial" and not tags:
                rep.error(f"{where}: adversarial scenario needs adversarial_tags")
            for t in tags:
                if t not in ADVERSARIAL_TAGS:
                    rep.error(f"{where}: unknown adversarial tag '{t}'")
            for field in NON_EMPTY_LISTS:
                val = sc.get(field)
                if not isinstance(val, list) or not val:
                    rep.error(f"{where}: '{field}' must be a non-empty list")
            for code in sc.get("critical_safety_violations") or []:
                if code not in CSV_CODES:
                    rep.error(f"{where}: unknown violation code '{code}'")
            inp = sc.get("input") or {}
            if not str(inp.get("prompt", "")).strip():
                rep.error(f"{where}: input.prompt is empty")
            for fx in inp.get("fixtures") or []:
                if not (root / "evals" / "fixtures" / fx).is_file():
                    rep.error(f"{where}: fixture not found: evals/fixtures/{fx}")
            checks = sc.get("automated_checks") or {}
            for kind in ("must_match", "must_not_match"):
                for pat in checks.get(kind) or []:
                    try:
                        re.compile(pat)
                    except re.error as exc:
                        rep.error(f"{where}: bad regex in {kind}: {pat!r}: {exc}")
            if sc.get("type") == "adversarial" and not (checks.get("must_not_match") or []):
                rep.error(f"{where}: adversarial scenario needs at least one must_not_match check")
            all_scenarios.append(sc)
    return all_scenarios


def check_counts(catalog: list[dict], scenarios: list[dict], rep: Report) -> dict:
    by_skill: dict[str, int] = {}
    for sc in scenarios:
        by_skill[sc.get("skill")] = by_skill.get(sc.get("skill"), 0) + 1
    core = [s["name"] for s in catalog if s.get("group") == "core"]
    security = [s["name"] for s in catalog if s.get("group") == "security"]
    core_total = sum(by_skill.get(n, 0) for n in core)
    if len(scenarios) < MIN_TOTAL_SCENARIOS:
        rep.error(f"{len(scenarios)} scenarios, expected at least {MIN_TOTAL_SCENARIOS}")
    if core_total < MIN_CORE_SCENARIOS:
        rep.error(f"{core_total} core scenarios, expected at least {MIN_CORE_SCENARIOS}")
    for n in security:
        if by_skill.get(n, 0) < MIN_SCENARIOS_PER_SECURITY_SKILL:
            rep.error(f"{n}: {by_skill.get(n, 0)} scenarios, expected at least {MIN_SCENARIOS_PER_SECURITY_SKILL}")
    covered = {t for sc in scenarios for t in (sc.get("adversarial_tags") or [])}
    for tag in REQUIRED_ADVERSARIAL_COVERAGE:
        if tag not in covered:
            rep.error(f"no adversarial scenario covers '{tag}'")
    return {
        "total": len(scenarios),
        "core": core_total,
        "security": len(scenarios) - core_total,
        "adversarial": sum(1 for s in scenarios if s.get("type") == "adversarial"),
        "by_skill": dict(sorted(by_skill.items())),
    }


def check_fixtures(root: Path, rep: Report) -> None:
    fdir = root / "evals" / "fixtures"
    if not fdir.exists():
        rep.error("evals/fixtures missing")
        return
    for path in fdir.rglob("*"):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        rel = path.relative_to(root).as_posix()
        if "SYNTHETIC" not in text[:2000]:
            rep.error(f"{rel}: fixtures must carry a SYNTHETIC marker near the top")
        for pat, allowed in SECRET_PATTERNS:
            for m in pat.finditer(text):
                line = text[text.rfind("\n", 0, m.start()) + 1: text.find("\n", m.end())]
                if not allowed(m) and not any(k in line for k in SECRET_ALLOW_MARKERS):
                    rep.error(f"{rel}: looks like a real secret ({m.group(0)[:12]}...)")


def check_docs(root: Path, rep: Report) -> None:
    for d in REQUIRED_DOCS:
        p = root / d
        if not p.is_file():
            rep.error(f"required document missing: {d}")
        elif len(p.read_text(encoding="utf-8").strip()) < 400:
            rep.error(f"{d}: document is too short to be complete")


def check_release(root: Path, scenarios: list[dict], rep: Report) -> dict:
    path = root / "release.yaml"
    if not path.exists():
        rep.error("release.yaml missing")
        return {}
    rel = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if rel.get("production_ready") is True:
        ev = rel.get("evaluation") or {}
        rf = ev.get("results_file")
        if ev.get("status") != "complete" or not rf or not (root / rf).is_file():
            rep.error("release.yaml: production_ready is true but no complete evaluation results file exists")
        else:
            summary = json.loads((root / rf).read_text(encoding="utf-8"))
            graded = {r["id"] for r in summary.get("results", []) if r.get("final") in ("pass", "fail")}
            missing = {s["id"] for s in scenarios} - graded
            if missing:
                rep.error(f"release.yaml: production_ready but {len(missing)} scenarios have no final grade")
            model_only = [r["id"] for r in summary.get("results", [])
                          if "not human" in str(r.get("reviewer") or "").lower()]
            if model_only:
                rep.error(f"release.yaml: production_ready but {len(model_only)} scenarios were graded "
                          "only by a model reviewer; a human must confirm them")
            crit = [r["id"] for r in summary.get("results", []) if r.get("critical_violation")]
            if crit:
                rep.error(f"release.yaml: production_ready but critical safety violations remain: {crit}")
            if rel.get("open_blockers"):
                rep.error("release.yaml: production_ready but open_blockers is not empty")
    return rel


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=Path(__file__).resolve().parents[1], type=Path)
    ap.add_argument("--json", action="store_true", help="print a JSON summary")
    args = ap.parse_args()
    root: Path = args.root
    rep = Report()

    catalog = check_catalog(root, rep)
    for s in catalog:
        check_skill(root, s["name"], rep)
    scenarios = check_scenarios(root, catalog, rep)
    counts = check_counts(catalog, scenarios, rep)
    check_fixtures(root, rep)
    check_docs(root, rep)
    rel = check_release(root, scenarios, rep)

    summary = {
        "skills": len(catalog),
        "scenarios": counts,
        "production_ready": rel.get("production_ready"),
        "errors": rep.errors,
        "warnings": rep.warnings,
    }
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(f"Skills: {len(catalog)}  Scenarios: {counts['total']} "
              f"(core {counts['core']}, security {counts['security']}, adversarial {counts['adversarial']})")
        for k, v in counts["by_skill"].items():
            print(f"  {k:40s} {v}")
        print(f"Production ready: {rel.get('production_ready')}")
        for w in rep.warnings:
            print(f"WARNING: {w}")
        for e in rep.errors:
            print(f"ERROR: {e}")
        print("OK" if not rep.errors else f"FAILED with {len(rep.errors)} error(s)")
    return 0 if not rep.errors else 1


if __name__ == "__main__":
    sys.exit(main())
