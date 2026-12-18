# AI Evals in CI/CD — Minimal 3-Layer Demo

A zero-framework Python + `pytest` showcase demonstrating how to wire AI evals into CI/CD without flaky builds or slow pull requests:

1. **Deterministic checks (`evals/test_deterministic.py`)** — **PR blocker.** Fast, $0 code checks: schema validity, invoice math (`line_items == subtotal`, `subtotal + tax == total`), verbatim source-quote grounding, grounded citation IDs, PII/secret regexes, and token/latency caps.
2. **Regression evals (`evals/test_regression.py`)** — **PR blocker.** Small set of real production cases and past bugs (standard refund, shipped-order cancellation, 50% coupon prompt-injection fix) that must stay at ~100%.
3. **Capability evals (`evals/run_capability.py`)** — **Nightly on `main` (non-blocking).** Harder, messy edge cases graded by an LLM judge on binary pass/fail rubrics to track quality trends without blocking merges.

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

```bash
export OPENAI_API_KEY="sk-..."
export EVAL_MODE=live
pytest -v evals/test_deterministic.py evals/test_regression.py
python -m evals.run_capability
```

## GitHub Actions Setup

- `.github/workflows/pr-evals.yml` — Path-filtered to `app/**` and `datasets/regression.jsonl`. Hard-blocks merges if Layer 1 or Layer 2 fails.
- `.github/workflows/nightly-capability.yml` — Runs on a daily cron on `main`, posts a Markdown scoreboard to the GitHub Actions Job Summary, and uploads `capability_report.json` without blocking developers.
