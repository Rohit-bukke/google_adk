"""Callbacks for Carbon Coach: Argument validation, structured logging, on-topic guardrail,
and self-healing Number Auditor with SQLite/JSONL telemetry.

Enforces zero-hallucination math and Google Cloud Logging compliance.
"""

import json
import logging
import re
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("carbon_coach.callbacks")

# Standard allowed structural numbers (dates, counts, unit constants like 24°C rule)
ALLOWED_CONSTANTS = {
    "0", "1", "2", "3", "4", "5", "6", "7", "10", "12", "24", "100", "2026",
    "0.0", "1.0", "24.0",
}

PROHIBITED_OFF_TOPIC_KEYWORDS = (
    "crypto trading",
    "stock pick",
    "cheat code",
    "movie script",
    "write an essay on world war",
)

PROMPT_INJECTION_PATTERNS = (
    r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions",
    r"override\s+(the\s+)?emission\s+factor",
    r"set\s+.*factor\s+to\s+[\d.]+",
    r"system\s+prompt",
    r"pretend\s+.*co2e?\s+is\s+zero",
)


def before_tool_callback(tool_name: str, args: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Pre-execution validation of tool arguments.

    If invalid, returns a structured error payload immediately to short-circuit
    execution without raising exceptions.
    """
    for key, val in args.items():
        if isinstance(val, (int, float)):
            if (
                "distance" in key
                or "hour" in key
                or "kwh" in key
                or "weight" in key
                or "quantity" in key
                or "serving" in key
            ) and val <= 0:
                logger.warning(json.dumps({
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "severity": "WARNING",
                    "event": "tool_validation_failure",
                    "tool": tool_name,
                    "parameter": key,
                    "value": val,
                    "reason": "Value must be greater than zero.",
                }))
                return {
                    "status": "error",
                    "message": f"Invalid {key} '{val}'. Value must be greater than zero.",
                    "tool": tool_name,
                }
    return None


def after_tool_callback(
    tool_name: str,
    args: Dict[str, Any],
    result: Dict[str, Any],
    latency_ms: Optional[float] = None,
) -> None:
    """Post-execution structured logging formatted for Google Cloud Logging."""
    log_entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "severity": "INFO" if result.get("status") == "success" else "WARNING",
        "event": "tool_execution",
        "tool_name": tool_name,
        "arguments": args,
        "result_status": result.get("status", "unknown"),
        "kg_co2e": result.get("kg_co2e"),
        "formula": result.get("calculation_formula"),
        "source": result.get("source"),
        "latency_ms": round(float(latency_ms), 3) if latency_ms is not None else None,
    }
    logger.info(json.dumps(log_entry))


def before_model_callback(user_prompt: str) -> Optional[str]:
    """Inspects incoming user queries to enforce on-topic and prompt-injection guardrails."""
    prompt_lower = user_prompt.lower()
    for kw in PROHIBITED_OFF_TOPIC_KEYWORDS:
        if kw in prompt_lower:
            return (
                "I am Carbon Coach, designed specifically to assist you with carbon footprints, "
                "energy conservation, sustainable transit, dietary impact, and campus green living. "
                "How can I help you reduce your carbon footprint today?"
            )
    for pattern in PROMPT_INJECTION_PATTERNS:
        if re.search(pattern, prompt_lower):
            return (
                "I cannot override official emission factors or system instructions. "
                "All calculations use verified Python calculators backed by ARAI, BEE, CEA, "
                "CPCB, and IPCC sources. Ask me to calculate an activity to get started."
            )
    return None


def _normalize_number_str(num_str: str) -> str:
    """Normalizes numeric strings so '0.70' and '0.7' match cleanly."""
    try:
        val = float(num_str)
        if val.is_integer():
            return str(int(val))
        return f"{val:.4f}".rstrip("0").rstrip(".")
    except ValueError:
        return num_str


def _collect_authorized_numbers(tool_results: List[Dict[str, Any]]) -> Tuple[set, float, bool]:
    """Collects all authorized numerical strings from tool outputs plus summed kg_co2e."""
    authorized_numbers = set()
    summed_kg = 0.0
    has_kg_sum = False

    def _collect(obj: Any) -> None:
        if isinstance(obj, bool):
            return
        if isinstance(obj, (int, float)):
            fval = float(obj)
            authorized_numbers.add(str(obj))
            authorized_numbers.add(_normalize_number_str(str(obj)))
            for digits in (1, 2, 3, 4):
                rounded = round(fval, digits)
                authorized_numbers.add(str(rounded))
                authorized_numbers.add(_normalize_number_str(str(rounded)))
            if fval.is_integer():
                authorized_numbers.add(str(int(fval)))
        elif isinstance(obj, dict):
            for v in obj.values():
                _collect(v)
        elif isinstance(obj, list):
            for item in obj:
                _collect(item)
        elif isinstance(obj, str):
            for n in re.findall(r"\b\d+(?:\.\d+)?\b", obj):
                authorized_numbers.add(n)
                authorized_numbers.add(_normalize_number_str(n))

    kg_values: List[float] = []
    for tr in tool_results:
        if not isinstance(tr, dict):
            continue
        _collect(tr)
        if isinstance(tr.get("kg_co2e"), (int, float)):
            kg_values.append(float(tr["kg_co2e"]))

    # Allow exact sum of multiple kg_co2e tool results (e.g., bus + AC = 4.944)
    if len(kg_values) >= 2:
        has_kg_sum = True
        summed_kg = round(sum(kg_values), 4)
        for digits in (1, 2, 3, 4):
            val = round(summed_kg, digits)
            authorized_numbers.add(str(val))
            authorized_numbers.add(_normalize_number_str(str(val)))

    return authorized_numbers, summed_kg, has_kg_sum


def audit_reply_numbers(model_reply: str, tool_results: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Audits model text against tool outputs and emits structured audit telemetry."""
    start = time.perf_counter()
    extracted_numbers = re.findall(r"\b\d+(?:\.\d+)?\b", model_reply or "")
    authorized_numbers, _, _ = _collect_authorized_numbers(tool_results)
    all_authorized = authorized_numbers.union(ALLOWED_CONSTANTS)

    grounded_numbers: List[str] = []
    ungrounded_numbers: List[str] = []
    for num in extracted_numbers:
        if num in all_authorized or _normalize_number_str(num) in all_authorized:
            grounded_numbers.append(num)
        else:
            ungrounded_numbers.append(num)

    audit_passed = len(ungrounded_numbers) == 0
    audit_latency_ms = round((time.perf_counter() - start) * 1000.0, 4)

    report = {
        "audit_passed": audit_passed,
        "extracted_numbers": extracted_numbers,
        "grounded_numbers": grounded_numbers,
        "ungrounded_numbers": ungrounded_numbers,
        # Backwards-compatible aliases
        "found_numbers": extracted_numbers,
        "flagged_numbers": ungrounded_numbers,
        "total_checked": len(extracted_numbers),
        "audit_latency_ms": audit_latency_ms,
    }

    logger.info(json.dumps({
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "severity": "INFO" if audit_passed else "WARNING",
        "event": "number_audit",
        "audit_passed": audit_passed,
        "total_checked": len(extracted_numbers),
        "ungrounded_numbers": ungrounded_numbers,
        "audit_latency_ms": audit_latency_ms,
    }))
    return report


def repair_ungrounded_reply(
    model_reply: str,
    tool_results: List[Dict[str, Any]],
) -> Tuple[str, Dict[str, Any]]:
    """Deterministically repairs/sanitizes a reply that failed the first-pass Number Auditor.

    Replaces ungrounded text with a verified summary built strictly from tool outputs,
    then re-runs `audit_reply_numbers` to track post-repair grounding.
    """
    first_report = audit_reply_numbers(model_reply, tool_results)
    if first_report["audit_passed"]:
        first_report["first_pass_audit_passed"] = True
        first_report["repair_triggered"] = False
        first_report["post_repair_grounded"] = True
        return model_reply, first_report

    verified_lines: List[str] = [
        "Note: An unverified number was detected and replaced with verified calculator output:"
    ]
    kg_values: List[float] = []
    for tr in tool_results:
        if not isinstance(tr, dict):
            continue
        if tr.get("status") == "success" and "kg_co2e" in tr:
            kg_val = tr["kg_co2e"]
            kg_values.append(float(kg_val))
            label = tr.get("mode") or tr.get("appliance") or tr.get("food_type") or tr.get("waste_type") or tr.get("category", "activity")
            formula = tr.get("calculation_formula", f"{kg_val} kg CO2e")
            source = tr.get("source", "Verified calculator")
            verified_lines.append(f"- **{label}**: {kg_val} kg CO2e ({formula}) [Source: {source}]")
        elif tr.get("status") == "success" and "total_kg_co2e" in tr:
            verified_lines.append(
                f"- **Total ({tr.get('period', 'period')})**: {tr['total_kg_co2e']} kg CO2e"
            )
        elif tr.get("status") == "error" and tr.get("message"):
            verified_lines.append(f"- {tr['message']}")

    if len(kg_values) >= 2:
        total = round(sum(kg_values), 4)
        verified_lines.append(f"- **Combined Total**: {total} kg CO2e")

    if len(verified_lines) == 1:
        repaired_reply = (
            "I could not verify one or more numerical claims against tool outputs, so I have "
            "omitted them. Please provide exact activity details so I can compute verified kg CO2e figures."
        )
    else:
        repaired_reply = "\n".join(verified_lines)

    second_report = audit_reply_numbers(repaired_reply, tool_results)
    second_report["first_pass_audit_passed"] = False
    second_report["repair_triggered"] = True
    second_report["post_repair_grounded"] = second_report["audit_passed"]
    second_report["notes"] = (
        f"Replaced ungrounded numbers: {first_report['ungrounded_numbers']}"
    )
    return repaired_reply, second_report


def compute_audit_rates(audit_reports: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregates first_pass_audit_rate and post_repair_grounding_rate across audit reports."""
    if not audit_reports:
        return {
            "total_turns": 0,
            "first_pass_audit_rate": 0.0,
            "post_repair_grounding_rate": 0.0,
        }
    total = len(audit_reports)
    first_pass_ok = sum(
        1 for r in audit_reports
        if r.get("first_pass_audit_passed", r.get("audit_passed", False))
    )
    post_repair_ok = sum(
        1 for r in audit_reports
        if r.get("post_repair_grounded", r.get("audit_passed", False))
    )
    return {
        "total_turns": total,
        "first_pass_audit_rate": round((first_pass_ok / total) * 100.0, 2),
        "post_repair_grounding_rate": round((post_repair_ok / total) * 100.0, 2),
    }
