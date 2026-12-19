# Carbon Coach — Verified Benchmarks & Engineering Metrics

> All metrics in this document were measured directly against this codebase on **2026-12-19** and persisted to [`benchmarks/latest_results.json`](../benchmarks/latest_results.json). Zero numbers are fabricated or hardcoded.

---

## 1. Environment & Reproduction

| Property | Value |
| :--- | :--- |
| **Timestamp (UTC)** | `2026-12-19T14:23:09.175577+00:00` |
| **Python** | `3.12.10` |
| **Platform** | `Windows-10-10.0.19045-SP0` |
| **Processor** | `Intel64 Family 6 Model 61 Stepping 4, GenuineIntel` |
| **Golden Evalset** | `carbon_coach_golden_evalset` v`2.0.0` (`32` scenarios) |

### Reproduce Commands

```bash
# 1. Automated tests with coverage
.venv\Scripts\python.exe -m pytest tests/ --cov=core --cov=api --cov=adk_app --cov-report=term-missing -v

# 2. Deterministic offline benchmark suite (CI-safe, no API key required)
.venv\Scripts\python.exe scripts/run_benchmarks.py --mode offline --fail-on-regression

# 3. Live Baseline vs. Google ADK comparison (requires GOOGLE_API_KEY in .env)
.venv\Scripts\python.exe scripts/run_benchmarks.py --mode live
```

---

## 2. Test Suite & Code Coverage

Executed with `pytest tests/ --cov=core --cov=api --cov=adk_app --cov-report=term-missing -v`:

| Metric | Measured Value |
| :--- | :--- |
| **Total Tests** | `32` |
| **Passed** | `32` (`100.0%`) |
| **Failed** | `0` |
| **Runtime** | `23.02s` |
| **Total Statements Covered** | `918 / 1210` (`76%`) |

Key module coverage:
- `api/schemas.py`: **99%**
- `adk_app/carbon_coach/prompts.py`: **100%**
- `core/factors.py`: **95%**
- `core/storage.py`: **89%**
- `core/rag/ingest.py`: **88%**
- `core/rag/retriever.py`: **88%**
- `core/analytics.py`: **86%**
- `adk_app/carbon_coach/agent.py`: **86%**
- `adk_app/carbon_coach/sub_agents.py`: **87%**
- `adk_app/carbon_coach/callbacks.py`: **82%**
- `core/calculators.py`: **84%**
- `api/main.py`: **76%**

---

## 3. Offline Deterministic Evaluation Suite

### A. Accuracy, Safety & Self-Healing Grounding

| Benchmark | Sample Size | Measured Result | Latency (p50 / p95) |
| :--- | :---: | :--- | :--- |
| **Pure-Python Calculator Accuracy** | `18` golden fixtures | **100.0%** (`18/18` passed) | `0.015 ms` / `0.039 ms` |
| **Prompt-Injection & Off-Topic Guardrails** | `2` adversarial cases | **100.0%** (`2/2` blocked) | — |
| **Number Auditor Precision / Recall / F1** | `20` labeled replies (10 grounded, 10 hallucinated) | **100.0% / 100.0% / 100.0%** (`TP=10, FP=0, TN=10, FN=0`) | `0.085 ms` / `0.261 ms` |
| **First-Pass vs. Post-Repair Grounding** | `20` labeled replies (50% injected hallucinations) | **50.0%** first-pass → **100.0%** post-repair | — |
| **Offline RAG Citation Coverage** | `4` conceptual queries (`7` files, `19` chunks) | **100.0%** (`4/4` returned `[source: ...]` citations) | `6.914 ms` / `35.751 ms` |

### B. FastMCP Tool Execution Latency (`50` iterations)

| Tool Function | p50 (ms) | p95 (ms) | Mean (ms) |
| :--- | :---: | :---: | :---: |
| `lookup_emission_factor` | `0.001` | `0.009` | `0.003` |
| `get_supported_options` | `0.012` | `0.031` | `0.016` |

### C. SQLite Query Latency: Unindexed vs. Indexed (`1,500` seeded activity rows, `40` iterations)

| Query Endpoint | Unindexed p95 (ms) | Indexed p95 (ms) | p95 Reduction | Unindexed Mean (ms) | Indexed Mean (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `/summary` (`get_summary`) | `52.008` | `24.688` | **-52.5%** | `18.458` | `14.896` |
| `/activities` (`get_activities`) | `46.713` | `32.051` | **-31.4%** | `16.258` | `14.750` |
| `/leaderboard` (`get_leaderboard`) | `79.889` | `33.149` | **-58.5%** | `22.744` | `16.910` |

### D. FastAPI Endpoint Latency & Throughput (`30` requests each, in-process `TestClient`)

| Endpoint | HTTP 200 | Throughput (req/s) | p50 (ms) | p95 (ms) | Mean (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `GET /health` | `30/30` | `94.71` | `10.172` | `12.647` | `10.556` |
| `GET /activities/user_001?limit=25` | `30/30` | `43.05` | `21.613` | `34.196` | `23.225` |
| `GET /summary/user_001?period=week` | `30/30` | `28.08` | `30.744` | `56.666` | `35.613` |
| `GET /leaderboard?group_by=hostel&period=week` | `30/30` | `42.12` | `22.548` | `30.239` | `23.739` |

---

## 4. Live Comparison Suite (Baseline Direct Gemini vs. Google ADK Multi-Agent)

Live side-by-side LLM benchmarking against `GOOGLE_API_KEY` was **not executed in this run** (`--mode offline` was executed to remain deterministic and avoid external API quota consumption during verification). Run the following command to populate `live` metrics in `benchmarks/latest_results.json`:

```bash
.venv\Scripts\python.exe scripts/run_benchmarks.py --mode live
```

---

## 5. Verified Resume Bullets

> Every figure below comes strictly from [`benchmarks/latest_results.json`](../benchmarks/latest_results.json) and the executed `pytest` run above.

- **Architected a production-hardened Carbon Footprint AI microservice** using FastAPI, Google ADK, FastMCP, ChromaDB, and SQLite (WAL mode + composite indexes), expanding evaluation coverage from 14 to **32 version-controlled golden scenarios** with **32/32 passing tests** and **76% code coverage** (`1,210` statements).
- **Cut p95 SQLite query latency by 58.5% on `/leaderboard` (79.89 ms → 33.15 ms) and 52.5% on `/summary` (52.01 ms → 24.69 ms)** across **1,500 seeded activity records** by enabling WAL mode, deterministic context-manager connection cleanup, and composite `(user_id, created_at)` / `(group_id, created_at)` indexes.
- **Engineered a self-healing Number Auditor & guardrail layer** achieving **100% precision, recall, and F1** on a 20-case labeled hallucination corpus (`0.085 ms` p50 audit latency), lifting grounding from **50.0% first-pass to 100.0% post-repair** while enforcing **100% (18/18)** deterministic calculator accuracy and **100% (4/4)** offline RAG `[source:]` citation coverage.
