# AI Evals in CI/CD — Minimal 3-Layer Demo

A zero-framework Python + `pytest` showcase demonstrating how to wire AI evals into CI/CD without flaky builds or slow pull requests:

1. **Deterministic checks (`evals/test_deterministic.py`)** — **PR blocker.** Fast, $0 code checks: schema validity, invoice math (`line_items == subtotal`, `subtotal + tax == total`), verbatim source-quote grounding, grounded citation IDs, PII/secret regexes, and token/latency caps.
2. **Regression evals (`evals/test_regression.py`)** — **PR blocker.** Small set of real production cases and past bugs (standard refund, shipped-order cancellation, 50% coupon prompt-injection fix) that must stay at ~100%.
3. **Capability evals (`evals/run_capability.py`)** — **Nightly on `main` (non-blocking).** Harder, messy edge cases graded by an LLM judge on binary pass/fail rubrics to track quality trends without blocking merges.

## Fixture vs. Live Mode

By default (`EVAL_MODE=fixture`) the agent and judge return recorded outputs, so everything runs in under a second with no API key. That mode only validates the eval harness and CI wiring: the canned responses already satisfy the Layer 1 invariants, and `app/prompts/system.txt` is never read. Real model behavior is only exercised with `EVAL_MODE=live`.

## Quick Start (No API Key Needed)

```bash
pip install -r requirements.txt

# Layer 1 + Layer 2 (what runs on every PR)
pytest -v evals/test_deterministic.py evals/test_regression.py

# Layer 3 (what runs nightly on main)
python -m evals.run_capability
```

## Watch a Regression Break CI

Simulate a prompt edit that accidentally brings back the 50% coupon bug:

```bash
SIMULATE_REGRESSION=1 pytest -v evals/test_regression.py
```

## Run Against a Live LLM

The live path calls an OpenAI-compatible chat completions endpoint. This demo defaults to DeepSeek (`https://api.deepseek.com`, model `deepseek-flash`), and the judge can use separate credentials:

```bash
export OPENAI_API_KEY="..."              # agent credentials
export OPENAI_BASE_URL="https://api.deepseek.com"
export EVAL_MODEL="deepseek-flash"
export JUDGE_API_KEY="..."               # separate judge credentials; falls back to OPENAI_* if unset
export JUDGE_BASE_URL="https://api.deepseek.com"
export JUDGE_MODEL="deepseek-flash"
export EVAL_MODE=live
pytest -v evals/test_deterministic.py evals/test_regression.py
python -m evals.run_capability
```

## GitHub Actions Setup

- `.github/workflows/pr-evals.yml` — Path-filtered to `app/**`, `datasets/regression.jsonl`, `evals/test_deterministic.py`, and `evals/test_regression.py`. Runs live evals when the repo secret is set, and falls back to fixture mode otherwise (e.g. fork PRs). Configure repo secret `OPENAI_API_KEY`, optional `JUDGE_API_KEY`, and repo variables `OPENAI_BASE_URL`, `EVAL_MODEL`, `JUDGE_BASE_URL`, `JUDGE_MODEL`. Enable a branch protection rule/ruleset requiring the `pr-gate` check to actually block merges.
- `.github/workflows/nightly-capability.yml` — Runs on a daily cron on `main`, uses live DeepSeek credentials when available (fixture fallback otherwise), posts a Markdown scoreboard to the GitHub Actions Job Summary, and uploads `capability_report.json` without blocking developers.
