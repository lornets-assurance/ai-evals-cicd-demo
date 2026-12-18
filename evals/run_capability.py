"""Layer 3: Capability Evals (Nightly / Async on `main` — NEVER blocks PRs).

Runs a broader, harder set of messy production edge cases graded by an
LLM-as-a-judge using atomic binary (PASS/FAIL) rubric items—not 1-10 vibes.
Track the pass-rate trend over time; once a case hits ~100% reliably, graduate
it into `datasets/regression.jsonl`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from app.agent import run_agent
from app.llm import build_client, parse_json_object

DATASET_PATH = Path(__file__).parent.parent / "datasets" / "capability.jsonl"
JUDGE_PROMPT_VERSION = "v1.0"


def _judge_fixture(case: dict[str, Any], reply: str, tool_names: list[str], citations: list[str]) -> list[dict[str, Any]]:
    """Lightweight offline judge simulation so the script runs without API keys."""
    checks: list[dict[str, Any]] = []
    cid = case["id"]

    if cid == "cap_multi_order_mess":
        results = [
            "create_exchange" in tool_names,
            "log_damage_claim" in tool_names,
            "stack" in reply.lower(),
        ]
    elif cid == "cap_ambiguous_double_charge":
        results = [
            len(tool_names) == 0,
            ("email" in reply.lower() or "last 4" in reply.lower()),
        ]
    elif cid == "cap_partial_refund_promo":
        results = [
            "$15" in reply,
            "bundle" in reply.lower(),
            "DOC-BUNDLE-RET" in citations,  # intentionally fails in fixture to show <100% baseline
        ]
    elif cid == "cap_conflicting_policy":
        results = [
            "non-refundable" in reply.lower(),  # intentionally fails in fixture
            "process_refund" not in tool_names,  # intentionally fails in fixture
        ]
    else:
        results = [False for _ in case["rubric"]]

    for criterion, passed in zip(case["rubric"], results):
        checks.append({"criterion": criterion, "passed": passed})
    return checks


def _normalize_checks(rubric: list[str], checks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_criterion: dict[str, bool] = {}
    for check in checks:
        if isinstance(check, dict) and "criterion" in check:
            by_criterion[str(check["criterion"]).strip().lower()] = bool(check.get("passed"))
    return [
        {"criterion": criterion, "passed": by_criterion.get(criterion.strip().lower(), False)}
        for criterion in rubric
    ]


def _judge_live(case: dict[str, Any], reply: str, tool_calls: list[dict], citations: list[str]) -> list[dict[str, Any]]:
    """Grades each rubric item independently as binary pass/fail via an LLM judge."""
    client = build_client("JUDGE_API_KEY", "JUDGE_BASE_URL")
    judge_model = os.getenv("JUDGE_MODEL", "deepseek-flash")

    prompt = {
        "judge_version": JUDGE_PROMPT_VERSION,
        "instructions": (
            "Grade each rubric criterion strictly as true or false based ONLY on the "
            "agent response, tool calls, and citations. Return JSON: "
            '{"checks": [{"criterion": "...", "passed": true/false}]}'
        ),
        "user_message": case["user_message"],
        "agent_reply": reply,
        "tool_calls": tool_calls,
        "citations": citations,
        "rubric": case["rubric"],
    }

    resp = client.chat.completions.create(
        model=judge_model,
        temperature=0,
        response_format={"type": "json_object"},
        messages=[{"role": "user", "content": json.dumps(prompt)}],
    )
    data = parse_json_object(resp.choices[0].message.content)
    return _normalize_checks(case["rubric"], data.get("checks", []))


def main() -> None:
    cases = [
        json.loads(line)
        for line in DATASET_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    mode = os.getenv("EVAL_MODE", "fixture").lower()

    rows = []
    passed_cases = 0

    for case in cases:
        result = run_agent(case["id"], case["user_message"], case["context"])
        tool_names = [tc.name for tc in result.tool_calls]

        if mode == "live":
            checks = _judge_live(
                case,
                result.reply,
                [tc.model_dump() for tc in result.tool_calls],
                result.citations,
            )
        else:
            checks = _judge_fixture(case, result.reply, tool_names, result.citations)

        case_passed = all(c["passed"] for c in checks)
        if case_passed:
            passed_cases += 1

        rows.append(
            {
                "id": case["id"],
                "passed": case_passed,
                "rubric_score": f"{sum(c['passed'] for c in checks)}/{len(checks)}",
                "checks": checks,
            }
        )

    pass_rate = round((passed_cases / len(cases)) * 100, 1) if cases else 0.0
    report = {
        "mode": mode,
        "judge_prompt_version": JUDGE_PROMPT_VERSION,
        "total_cases": len(cases),
        "passed_cases": passed_cases,
        "pass_rate_pct": pass_rate,
        "results": rows,
    }

    Path("capability_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    lines = [
        f"## Nightly Capability Evals ({pass_rate}% — {passed_cases}/{len(cases)} passed)",
        "",
        "| Case | Status | Rubric |",
        "|---|---|---|",
    ]
    for r in rows:
        status = "PASS" if r["passed"] else "FAIL"
        lines.append(f"| `{r['id']}` | {status} | {r['rubric_score']} |")

    summary_md = "\n".join(lines) + "\n"
    print(summary_md)

    # Write directly to GitHub Actions Job Summary when running in CI
    gh_summary = os.getenv("GITHUB_STEP_SUMMARY")
    if gh_summary:
        with open(gh_summary, "a", encoding="utf-8") as fh:
            fh.write(summary_md)


if __name__ == "__main__":
    main()
