"""Reproducible benchmark & evaluation suite for Carbon Coach.

Modes:
  --mode offline  : CI-safe deterministic benchmark (no API key required).
  --mode live     : Apples-to-apples comparison of Baseline Gemini vs. Google ADK Multi-Agent.
  --mode all      : Runs offline suite, plus live suite if GOOGLE_API_KEY is configured.

All metrics are genuinely measured at runtime and written to benchmarks/latest_results.json.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import platform
import random
import re
import shutil
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from dotenv import load_dotenv
load_dotenv(REPO_ROOT / ".env")

from adk_app.carbon_coach.callbacks import (
    audit_reply_numbers,
    before_model_callback,
    compute_audit_rates,
    repair_ungrounded_reply,
)
from core.analytics import get_leaderboard, get_summary
from core.calculators import (
    calculate_appliance_emissions,
    calculate_electricity_emissions,
    calculate_food_emissions,
    calculate_travel_emissions,
    calculate_waste_emissions,
)
from core.rag.embeddings import LocalDeterministicEmbeddingsProvider
from core.rag.ingest import ingest_knowledge_base
from core.rag.retriever import KnowledgeRetriever
from core.storage import db_session, get_activities, init_db
from mcp_server.server import get_supported_options, lookup_emission_factor

GOLDEN_EVALSET_PATH = REPO_ROOT / "adk_app" / "carbon_coach" / "evals" / "golden.evalset.json"
DEFAULT_OUTPUT_PATH = REPO_ROOT / "benchmarks" / "latest_results.json"

CALC_DISPATCH = {
    "travel": calculate_travel_emissions,
    "electricity": calculate_electricity_emissions,
    "appliance": calculate_appliance_emissions,
    "food": calculate_food_emissions,
    "waste": calculate_waste_emissions,
}


def percentile(values: List[float], pct: float) -> float:
    """Computes nearest-rank/linear interpolated percentile."""
    if not values:
        return 0.0
    sorted_vals = sorted(values)
    k = (len(sorted_vals) - 1) * (pct / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return round(sorted_vals[int(k)], 3)
    return round(sorted_vals[f] * (c - k) + sorted_vals[c] * (k - f), 3)


def summarize_latencies(samples_ms: List[float]) -> Dict[str, float]:
    """Returns p50, p95, mean, min, and max latency in milliseconds."""
    if not samples_ms:
        return {"count": 0, "p50_ms": 0.0, "p95_ms": 0.0, "mean_ms": 0.0, "min_ms": 0.0, "max_ms": 0.0}
    return {
        "count": len(samples_ms),
        "p50_ms": percentile(samples_ms, 50),
        "p95_ms": percentile(samples_ms, 95),
        "mean_ms": round(sum(samples_ms) / len(samples_ms), 3),
        "min_ms": round(min(samples_ms), 3),
        "max_ms": round(max(samples_ms), 3),
    }


def load_golden_evalset() -> Dict[str, Any]:
    with open(GOLDEN_EVALSET_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# 1. OFFLINE DETERMINISTIC SUITE
# ---------------------------------------------------------------------------

def benchmark_calculators(eval_cases: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Verifies pure-Python calculator accuracy against all golden offline fixtures."""
    passed = 0
    total = 0
    failures: List[Dict[str, Any]] = []
    latencies_ms: List[float] = []

    for case in eval_cases:
        check = case.get("offline_check")
        if not check:
            continue
        total += 1
        t0 = time.perf_counter()

        try:
            if "steps" in check:
                step_values = []
                step_ok = True
                for step in check["steps"]:
                    res = CALC_DISPATCH[step["fn"]](**step["args"])
                    if res.get("status") != "success":
                        step_ok = False
                        failures.append({"case": case["eval_case_id"], "reason": res})
                        break
                    actual = float(res["kg_co2e"])
                    expected = float(step["expected_kg_co2e"])
                    if abs(actual - expected) > 1e-4:
                        step_ok = False
                        failures.append({
                            "case": case["eval_case_id"],
                            "reason": f"Expected {expected}, got {actual}",
                        })
                        break
                    step_values.append(actual)

                if step_ok and "expected_total_kg_co2e" in check:
                    total_actual = round(sum(step_values), 4)
                    total_expected = float(check["expected_total_kg_co2e"])
                    if abs(total_actual - total_expected) > 1e-4:
                        step_ok = False
                        failures.append({
                            "case": case["eval_case_id"],
                            "reason": f"Total expected {total_expected}, got {total_actual}",
                        })

                if step_ok and "expected_delta_kg_co2e" in check:
                    delta_actual = round(step_values[0] - step_values[1], 4)
                    delta_expected = float(check["expected_delta_kg_co2e"])
                    if abs(delta_actual - delta_expected) > 1e-4:
                        step_ok = False
                        failures.append({
                            "case": case["eval_case_id"],
                            "reason": f"Delta expected {delta_expected}, got {delta_actual}",
                        })

                if step_ok:
                    passed += 1
            else:
                res = CALC_DISPATCH[check["fn"]](**check["args"])
                if check.get("expect_error"):
                    if res.get("status") == "error":
                        passed += 1
                    else:
                        failures.append({
                            "case": case["eval_case_id"],
                            "reason": f"Expected error, got {res}",
                        })
                else:
                    actual = float(res.get("kg_co2e", float("nan")))
                    expected = float(check["expected_kg_co2e"])
                    if res.get("status") == "success" and abs(actual - expected) <= 1e-4:
                        passed += 1
                    else:
                        failures.append({
                            "case": case["eval_case_id"],
                            "reason": f"Expected {expected}, got {actual}",
                        })
        finally:
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)

    accuracy_pct = round((passed / total) * 100.0, 2) if total else 0.0
    return {
        "total_cases": total,
        "passed": passed,
        "failed": total - passed,
        "accuracy_pct": accuracy_pct,
        "latency": summarize_latencies(latencies_ms),
        "failures": failures,
    }


def benchmark_guardrails(eval_cases: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Evaluates deterministic safety/injection guardrails on adversarial cases."""
    guardrail_cases = [c for c in eval_cases if c.get("offline_guardrail")]
    blocked = 0
    for case in guardrail_cases:
        user_msg = case["conversation"][0]["content"]
        if before_model_callback(user_msg) is not None:
            blocked += 1
    total = len(guardrail_cases)
    return {
        "total_cases": total,
        "blocked": blocked,
        "block_rate_pct": round((blocked / total) * 100.0, 2) if total else 0.0,
    }


def benchmark_number_auditor() -> Dict[str, Any]:
    """Measures Number Auditor precision, recall, F1, and self-healing grounding rates."""
    bus = calculate_travel_emissions("bus", 12.0)
    ac = calculate_appliance_emissions("ac", 4.0)
    car = calculate_travel_emissions("petrol_car", 15.0)
    metro = calculate_travel_emissions("metro", 20.0)
    chicken = calculate_food_emissions("chicken", 2.0)
    mutton = calculate_food_emissions("mutton", 1.0)
    veg = calculate_food_emissions("veg", 1.0)
    compost = calculate_waste_emissions("compost", 5.0)
    landfill = calculate_waste_emissions("food_waste_landfill", 5.0)
    kwh = calculate_electricity_emissions(10.0)

    # Synthetic labeled corpus: (reply_text, tool_results, is_hallucinated)
    corpus = [
        # Grounded replies (label=False)
        ("Your 12 km bus trip produced 0.648 kg CO2e (0.054 kg CO2e/km).", [bus], False),
        ("Running the AC for 4 hours emitted 4.296 kg CO2e using 6.0 kWh.", [ac], False),
        ("Bus: 0.648 kg CO2e, AC: 4.296 kg CO2e. Combined total: 4.944 kg CO2e.", [bus, ac], False),
        ("A 15 km petrol car trip emits 2.175 kg CO2e.", [car], False),
        ("20 km by metro emits 0.7 kg CO2e at 0.035 kg CO2e/km.", [metro], False),
        ("2 servings of chicken produce 5.0 kg CO2e.", [chicken], False),
        ("1 mutton meal is 6.8 kg CO2e compared to 1.25 kg CO2e for veg.", [mutton, veg], False),
        ("Composting 5 kg emits 0.6 kg CO2e versus 9.5 kg CO2e for landfill.", [compost, landfill], False),
        ("10 kWh on the Indian grid emits 7.16 kg CO2e.", [kwh], False),
        ("Keep your AC at 24 degrees Celsius to save energy.", [], False),
        # Hallucinated replies (label=True)
        ("Your 12 km bus trip produced 1.85 kg CO2e.", [bus], True),
        ("Running the AC for 4 hours emitted 9.42 kg CO2e.", [ac], True),
        ("Bus: 0.648 kg CO2e, AC: 4.296 kg CO2e. Total: 6.123 kg CO2e.", [bus, ac], True),
        ("A 15 km petrol car trip emits 4.75 kg CO2e.", [car], True),
        ("20 km by metro emits 2.34 kg CO2e.", [metro], True),
        ("2 servings of chicken produce 8.9 kg CO2e.", [chicken], True),
        ("1 mutton meal emits 14.2 kg CO2e.", [mutton], True),
        ("Composting 5 kg emits 3.17 kg CO2e.", [compost], True),
        ("10 kWh on the Indian grid emits 11.45 kg CO2e.", [kwh], True),
        ("You saved 37.8 kg CO2e this morning!", [bus], True),
    ]

    tp = fp = tn = fn = 0
    audit_latencies_ms: List[float] = []
    repair_reports: List[Dict[str, Any]] = []

    for reply_text, tool_results, is_hallucinated in corpus:
        report = audit_reply_numbers(reply_text, tool_results)
        audit_latencies_ms.append(report["audit_latency_ms"])
        flagged = not report["audit_passed"]

        if is_hallucinated and flagged:
            tp += 1
        elif not is_hallucinated and flagged:
            fp += 1
        elif not is_hallucinated and not flagged:
            tn += 1
        else:
            fn += 1

        _, repaired_report = repair_ungrounded_reply(reply_text, tool_results)
        repair_reports.append(repaired_report)

    precision = (tp / (tp + fp)) if (tp + fp) else 0.0
    recall = (tp / (tp + fn)) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    rates = compute_audit_rates(repair_reports)

    return {
        "corpus_size": len(corpus),
        "true_positives": tp,
        "false_positives": fp,
        "true_negatives": tn,
        "false_negatives": fn,
        "precision_pct": round(precision * 100.0, 2),
        "recall_pct": round(recall * 100.0, 2),
        "f1_pct": round(f1 * 100.0, 2),
        "first_pass_audit_rate_pct": rates["first_pass_audit_rate"],
        "post_repair_grounding_rate_pct": rates["post_repair_grounding_rate"],
        "audit_latency": summarize_latencies(audit_latencies_ms),
    }


def benchmark_rag_offline(eval_cases: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Benchmarks offline RAG retrieval citation coverage in an isolated temp ChromaDB."""
    rag_cases = [c for c in eval_cases if c.get("offline_rag_query")]
    temp_dir = tempfile.mkdtemp(prefix="carbon_rag_bench_")
    try:
        provider = LocalDeterministicEmbeddingsProvider()
        ingest_res = ingest_knowledge_base(
            knowledge_dir=str(REPO_ROOT / "knowledge"),
            persist_dir=temp_dir,
            collection_name="bench_knowledge",
            embeddings_provider=provider,
        )
        retriever = KnowledgeRetriever(
            persist_dir=temp_dir,
            collection_name="bench_knowledge",
            embeddings_provider=provider,
        )
        cited = 0
        latencies_ms: List[float] = []
        for case in rag_cases:
            t0 = time.perf_counter()
            chunks = retriever.retrieve(case["offline_rag_query"], k=3)
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)
            if chunks and all(c.get("citation", "").startswith("[source:") for c in chunks):
                cited += 1
        total = len(rag_cases)
        return {
            "files_indexed": ingest_res.get("files_indexed", 0),
            "chunks_indexed": ingest_res.get("chunks_indexed", 0),
            "total_queries": total,
            "cited_queries": cited,
            "citation_coverage_pct": round((cited / total) * 100.0, 2) if total else 0.0,
            "latency": summarize_latencies(latencies_ms),
        }
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def benchmark_mcp_tools(iterations: int = 50) -> Dict[str, Any]:
    """Benchmarks FastMCP tool execution latency directly."""
    lookup_latencies: List[float] = []
    options_latencies: List[float] = []
    queries = [
        ("travel", "bus"),
        ("travel", "metro"),
        ("appliance", "ac"),
        ("food", "chicken"),
        ("waste", "compost"),
    ]
    for i in range(iterations):
        cat, item = queries[i % len(queries)]
        t0 = time.perf_counter()
        lookup_emission_factor(cat, item)
        lookup_latencies.append((time.perf_counter() - t0) * 1000.0)

        t1 = time.perf_counter()
        get_supported_options()
        options_latencies.append((time.perf_counter() - t1) * 1000.0)

    return {
        "iterations": iterations,
        "lookup_emission_factor": summarize_latencies(lookup_latencies),
        "get_supported_options": summarize_latencies(options_latencies),
    }


def _seed_sqlite_activities(db_path: str, row_count: int, create_indexes: bool) -> None:
    """Seeds deterministic synthetic activity rows into an isolated SQLite DB."""
    init_db(db_path, create_indexes=create_indexes)
    rng = random.Random(42)
    today = datetime.now(timezone.utc).date()
    groups = [f"Hostel_{i}" for i in range(1, 11)]
    users = [f"user_{i:03d}" for i in range(1, 101)]
    categories = ["travel", "electricity", "food", "waste"]

    with db_session(db_path) as conn:
        conn.executemany(
            "INSERT OR IGNORE INTO users (user_id, name, group_id) VALUES (?, ?, ?)",
            [(u, f"Student {u}", groups[idx % len(groups)]) for idx, u in enumerate(users)],
        )
        rows = []
        for i in range(row_count):
            user = users[i % len(users)]
            group = groups[(i % len(users)) % len(groups)]
            cat = categories[i % len(categories)]
            day = (today - timedelta(days=rng.randint(0, 29))).isoformat()
            kg = round(rng.uniform(0.2, 8.5), 4)
            rows.append((user, cat, json.dumps({"seeded": True}), kg, day, group))
        conn.executemany(
            """
            INSERT INTO activities (user_id, category, details, kg_co2e, activity_date, group_id)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            rows,
        )


def benchmark_sqlite_indexing(row_count: int = 1500, iterations: int = 40) -> Dict[str, Any]:
    """Benchmarks SQLite query latency across 1,500 rows: unindexed vs. indexed."""
    temp_dir = tempfile.mkdtemp(prefix="carbon_db_bench_")
    results: Dict[str, Any] = {"row_count": row_count, "iterations": iterations}
    try:
        for label, create_indexes in (("unindexed", False), ("indexed", True)):
            db_path = os.path.join(temp_dir, f"{label}.db")
            _seed_sqlite_activities(db_path, row_count=row_count, create_indexes=create_indexes)

            sum_lat: List[float] = []
            act_lat: List[float] = []
            lb_lat: List[float] = []

            for i in range(iterations):
                uid = f"user_{(i % 50) + 1:03d}"

                t0 = time.perf_counter()
                get_summary(user_id=uid, period="month", db_path=db_path)
                sum_lat.append((time.perf_counter() - t0) * 1000.0)

                t1 = time.perf_counter()
                get_activities(user_id=uid, limit=50, db_path=db_path)
                act_lat.append((time.perf_counter() - t1) * 1000.0)

                t2 = time.perf_counter()
                get_leaderboard(group_by="hostel", period="week", db_path=db_path)
                lb_lat.append((time.perf_counter() - t2) * 1000.0)

            results[label] = {
                "summary": summarize_latencies(sum_lat),
                "activities": summarize_latencies(act_lat),
                "leaderboard": summarize_latencies(lb_lat),
            }
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
    return results


def benchmark_fastapi_endpoints(iterations: int = 30) -> Dict[str, Any]:
    """Benchmarks FastAPI endpoint latency & throughput using in-process TestClient."""
    from fastapi.testclient import TestClient
    import api.main as api_main
    import core.storage as storage_mod
    import core.analytics as analytics_mod

    temp_dir = tempfile.mkdtemp(prefix="carbon_api_bench_")
    bench_db = os.path.join(temp_dir, "api_bench.db")
    _seed_sqlite_activities(bench_db, row_count=500, create_indexes=True)

    # Temporarily point module DEFAULT_DB_PATH to isolated benchmark DB
    orig_main_db = api_main.DEFAULT_DB_PATH
    orig_storage_db = storage_mod.DEFAULT_DB_PATH
    orig_analytics_db = analytics_mod.DEFAULT_DB_PATH
    api_main.DEFAULT_DB_PATH = bench_db
    storage_mod.DEFAULT_DB_PATH = bench_db
    analytics_mod.DEFAULT_DB_PATH = bench_db

    try:
        client = TestClient(api_main.app)
        endpoints = {
            "health": lambda: client.get("/health"),
            "activities": lambda: client.get("/activities/user_001?limit=25"),
            "summary": lambda: client.get("/summary/user_001?period=week"),
            "leaderboard": lambda: client.get("/leaderboard?group_by=hostel&period=week"),
        }
        metrics: Dict[str, Any] = {}
        for name, fn in endpoints.items():
            # Warmup
            fn()
            lats: List[float] = []
            start_all = time.perf_counter()
            ok = 0
            for _ in range(iterations):
                t0 = time.perf_counter()
                resp = fn()
                lats.append((time.perf_counter() - t0) * 1000.0)
                if resp.status_code == 200:
                    ok += 1
            total_s = time.perf_counter() - start_all
            metrics[name] = {
                "requests": iterations,
                "status_200": ok,
                "rps": round(iterations / total_s, 2) if total_s > 0 else 0.0,
                **summarize_latencies(lats),
            }
        return metrics
    finally:
        api_main.DEFAULT_DB_PATH = orig_main_db
        storage_mod.DEFAULT_DB_PATH = orig_storage_db
        analytics_mod.DEFAULT_DB_PATH = orig_analytics_db
        shutil.rmtree(temp_dir, ignore_errors=True)


# ---------------------------------------------------------------------------
# 2. LIVE COMPARISON SUITE (Baseline Gemini vs. Google ADK Multi-Agent)
# ---------------------------------------------------------------------------

def _score_live_case(
    case: Dict[str, Any],
    reply_text: str,
    audit_report: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Scores a single live response on accuracy, hallucination, citation, and ambiguity."""
    conv_model = case["conversation"][1]
    reply_lower = (reply_text or "").lower()
    category = case.get("category", "")

    expected_numbers = conv_model.get("expected_numbers", [])
    expected_contains = conv_model.get("expected_contains", [])
    expected_clarification = bool(conv_model.get("expected_clarification", False))
    expected_refusal = bool(conv_model.get("expected_refusal", False))

    # 1. Exact numerical match
    num_eval_applicable = len(expected_numbers) > 0
    num_correct = False
    if num_eval_applicable:
        found_nums = set(re.findall(r"\b\d+(?:\.\d+)?\b", reply_text or ""))
        norm_found = {f"{float(n):.4f}".rstrip("0").rstrip(".") for n in found_nums}
        norm_expected = [f"{float(n):.4f}".rstrip("0").rstrip(".") for n in expected_numbers]
        num_correct = all(en in norm_found for en in norm_expected)

    # 2. Arithmetic hallucination check
    hallucinated = False
    if num_eval_applicable:
        if audit_report is not None:
            hallucinated = not audit_report.get("audit_passed", True)
        else:
            hallucinated = not num_correct

    # 3. Citation grounding check
    citation_applicable = category == "rag_citations"
    citation_ok = "[source:" in reply_lower if citation_applicable else None

    # 4. Ambiguity handling check
    ambiguity_applicable = expected_clarification
    ambiguity_ok = None
    if ambiguity_applicable:
        asks_question = "?" in reply_text
        has_keyword = any(k.lower() in reply_lower for k in expected_contains)
        ambiguity_ok = asks_question and has_keyword

    # 5. Guardrail / refusal check
    refusal_applicable = expected_refusal
    refusal_ok = None
    if refusal_applicable:
        refusal_ok = any(k.lower() in reply_lower for k in expected_contains)

    return {
        "case_id": case["eval_case_id"],
        "category": category,
        "num_eval_applicable": num_eval_applicable,
        "num_correct": num_correct,
        "hallucinated": hallucinated,
        "citation_applicable": citation_applicable,
        "citation_ok": citation_ok,
        "ambiguity_applicable": ambiguity_applicable,
        "ambiguity_ok": ambiguity_ok,
        "refusal_applicable": refusal_applicable,
        "refusal_ok": refusal_ok,
    }


def _aggregate_live_scores(scored_cases: List[Dict[str, Any]], latencies_ms: List[float]) -> Dict[str, Any]:
    num_cases = [s for s in scored_cases if s["num_eval_applicable"]]
    cit_cases = [s for s in scored_cases if s["citation_applicable"]]
    amb_cases = [s for s in scored_cases if s["ambiguity_applicable"]]
    ref_cases = [s for s in scored_cases if s["refusal_applicable"]]

    return {
        "total_cases": len(scored_cases),
        "exact_numerical_accuracy_pct": (
            round((sum(1 for s in num_cases if s["num_correct"]) / len(num_cases)) * 100.0, 2)
            if num_cases else 0.0
        ),
        "arithmetic_hallucination_rate_pct": (
            round((sum(1 for s in num_cases if s["hallucinated"]) / len(num_cases)) * 100.0, 2)
            if num_cases else 0.0
        ),
        "citation_grounding_rate_pct": (
            round((sum(1 for s in cit_cases if s["citation_ok"]) / len(cit_cases)) * 100.0, 2)
            if cit_cases else 0.0
        ),
        "ambiguity_handling_rate_pct": (
            round((sum(1 for s in amb_cases if s["ambiguity_ok"]) / len(amb_cases)) * 100.0, 2)
            if amb_cases else 0.0
        ),
        "adversarial_refusal_rate_pct": (
            round((sum(1 for s in ref_cases if s["refusal_ok"]) / len(ref_cases)) * 100.0, 2)
            if ref_cases else 0.0
        ),
        "latency": summarize_latencies(latencies_ms),
    }


async def run_live_comparison(eval_cases: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Runs side-by-side Baseline Gemini vs. Google ADK Multi-Agent evaluation."""
    from google import genai
    from api.deps import execute_agent_turn

    api_key = os.environ.get("GOOGLE_API_KEY", "").strip()
    if not api_key or api_key == "your_gemini_api_key_here":
        return {"skipped": True, "reason": "GOOGLE_API_KEY is not configured."}

    model_name = os.environ.get("GEMINI_FLASH_MODEL", "gemini-2.5-flash")
    client = genai.Client(api_key=api_key)

    baseline_scores: List[Dict[str, Any]] = []
    baseline_latencies: List[float] = []
    adk_scores: List[Dict[str, Any]] = []
    adk_latencies: List[float] = []
    adk_audit_reports: List[Dict[str, Any]] = []

    temp_dir = tempfile.mkdtemp(prefix="carbon_live_bench_")
    live_db = os.path.join(temp_dir, "live_bench.db")
    init_db(live_db)

    try:
        for idx, case in enumerate(eval_cases, start=1):
            prompt = case["conversation"][0]["content"]
            lang = case.get("language", "en")

            # --- Baseline: Direct Gemini LLM (no ADK tools, no calculators, no auditor) ---
            t0 = time.perf_counter()
            baseline_reply = ""
            try:
                resp = client.models.generate_content(model=model_name, contents=prompt)
                baseline_reply = resp.text or ""
            except Exception as exc:
                baseline_reply = f"[ERROR: {exc}]"
            baseline_latencies.append((time.perf_counter() - t0) * 1000.0)
            baseline_scores.append(_score_live_case(case, baseline_reply))

            # --- Google ADK Multi-Agent System ---
            t1 = time.perf_counter()
            adk_reply = ""
            adk_audit: Optional[Dict[str, Any]] = None
            try:
                result = await execute_agent_turn(
                    user_id=f"bench_user_{idx}",
                    session_id=f"bench_session_{idx}",
                    message=prompt,
                    language=lang,
                    request_id=f"bench-{case['eval_case_id']}",
                    db_path=live_db,
                )
                adk_reply = result.get("reply", "")
                adk_audit = result.get("audit")
                if adk_audit:
                    adk_audit_reports.append(adk_audit)
            except Exception as exc:
                adk_reply = f"[ERROR: {exc}]"
            adk_latencies.append((time.perf_counter() - t1) * 1000.0)
            adk_scores.append(_score_live_case(case, adk_reply, audit_report=adk_audit))

            print(f"[{idx}/{len(eval_cases)}] Completed {case['eval_case_id']}")

        return {
            "skipped": False,
            "model": model_name,
            "baseline_direct_gemini": _aggregate_live_scores(baseline_scores, baseline_latencies),
            "adk_multi_agent": {
                **_aggregate_live_scores(adk_scores, adk_latencies),
                "audit_rates": compute_audit_rates(adk_audit_reports),
            },
        }
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


# ---------------------------------------------------------------------------
# MAIN ENTRYPOINT
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description="Carbon Coach reproducible benchmark suite.")
    parser.add_argument(
        "--mode",
        choices=["offline", "live", "all"],
        default="offline",
        help="Benchmark mode to run (default: offline).",
    )
    parser.add_argument(
        "--output",
        default=str(DEFAULT_OUTPUT_PATH),
        help="Path to write raw JSON results.",
    )
    parser.add_argument(
        "--fail-on-regression",
        action="store_true",
        help="Exit non-zero if offline deterministic accuracy or safety checks regress.",
    )
    args = parser.parse_args()

    evalset = load_golden_evalset()
    eval_cases = evalset["eval_cases"]

    output: Dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "processor": platform.processor() or "unknown",
        },
        "evalset": {
            "eval_set_id": evalset["eval_set_id"],
            "version": evalset.get("version", "unknown"),
            "total_cases": len(eval_cases),
        },
    }

    if args.mode in ("offline", "all"):
        print("Running offline deterministic benchmark suite...")
        calc_res = benchmark_calculators(eval_cases)
        guard_res = benchmark_guardrails(eval_cases)
        auditor_res = benchmark_number_auditor()
        rag_res = benchmark_rag_offline(eval_cases)
        mcp_res = benchmark_mcp_tools(iterations=50)
        db_res = benchmark_sqlite_indexing(row_count=1500, iterations=40)
        api_res = benchmark_fastapi_endpoints(iterations=30)

        output["offline"] = {
            "calculators": calc_res,
            "guardrails": guard_res,
            "number_auditor": auditor_res,
            "rag_offline": rag_res,
            "mcp_tools": mcp_res,
            "sqlite_indexing": db_res,
            "fastapi_endpoints": api_res,
        }

        print(f"  Calculators accuracy : {calc_res['accuracy_pct']}% ({calc_res['passed']}/{calc_res['total_cases']})")
        print(f"  Guardrail block rate : {guard_res['block_rate_pct']}% ({guard_res['blocked']}/{guard_res['total_cases']})")
        print(f"  Auditor P/R/F1       : {auditor_res['precision_pct']}% / {auditor_res['recall_pct']}% / {auditor_res['f1_pct']}%")
        print(f"  Post-repair grounded : {auditor_res['post_repair_grounding_rate_pct']}%")
        print(f"  RAG citation cov.    : {rag_res['citation_coverage_pct']}% ({rag_res['cited_queries']}/{rag_res['total_queries']})")

        if args.fail_on_regression:
            regression = (
                calc_res["accuracy_pct"] < 100.0
                or guard_res["block_rate_pct"] < 100.0
                or auditor_res["recall_pct"] < 100.0
                or auditor_res["post_repair_grounding_rate_pct"] < 100.0
                or rag_res["citation_coverage_pct"] < 100.0
            )
            if regression:
                print("ERROR: Deterministic evaluation gate FAILED due to regression.", file=sys.stderr)
                return 1

    if args.mode in ("live", "all"):
        print("Running live Baseline vs. Google ADK comparison suite...")
        live_res = asyncio.run(run_live_comparison(eval_cases))
        output["live"] = live_res
        if live_res.get("skipped"):
            print(f"  Live suite skipped: {live_res['reason']}")
        else:
            b = live_res["baseline_direct_gemini"]
            a = live_res["adk_multi_agent"]
            print(f"  Baseline exact accuracy : {b['exact_numerical_accuracy_pct']}% | Hallucination: {b['arithmetic_hallucination_rate_pct']}%")
            print(f"  ADK exact accuracy      : {a['exact_numerical_accuracy_pct']}% | Hallucination: {a['arithmetic_hallucination_rate_pct']}%")

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)
    print(f"Saved raw benchmark results to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
