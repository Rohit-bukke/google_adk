"""Callbacks for Carbon Coach: Argument validation, structured logging, on-topic guardrail, and Number Auditor.

Enforces zero-hallucination math and Google Cloud Logging compliance.
"""

import re
import json
import logging
from datetime import datetime, timezone
from typing import Dict, Any, Optional, List

logger = logging.getLogger("carbon_coach.callbacks")
logging.basicConfig(level=logging.INFO, format="%(message)s")


def before_tool_callback(tool_name: str, args: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Pre-execution validation of tool arguments.

    If invalid, returns a structured error payload immediately to short-circuit
    execution without raising exceptions.
    """
    for key, val in args.items():
        if isinstance(val, (int, float)):
            # Distance, hours, kwh, weight, servings must be positive
            if ("distance" in key or "hour" in key or "kwh" in key or "weight" in key or "quantity" in key or "serving" in key) and val <= 0:
                logger.warning(json.dumps({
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


def after_tool_callback(tool_name: str, args: Dict[str, Any], result: Dict[str, Any]) -> None:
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
    }
    logger.info(json.dumps(log_entry))


def before_model_callback(user_prompt: str) -> Optional[str]:
    """Inspects incoming user queries to keep the agent focused on sustainability."""
    # List of prohibited off-topic themes
    prohibited_keywords = ["crypto trading", "stock pick", "cheat code", "movie script", "write an essay on world war"]
    prompt_lower = user_prompt.lower()
    for kw in prohibited_keywords:
        if kw in prompt_lower:
            return (
                "I am Carbon Coach, designed specifically to assist you with carbon footprints, "
                "energy conservation, sustainable transit, dietary impact, and campus green living. "
                "How can I help you reduce your carbon footprint today?"
            )
    return None


def audit_reply_numbers(model_reply: str, tool_results: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Audits the model's text response against tool outputs to detect ungrounded figures.

    Extracts numbers from model_reply and verifies they exist in tool results or
    allowed standard dates/times/percentages.
    """
    # Extract floating/integer numbers from model reply
    found_numbers = re.findall(r"\b\d+(?:\.\d+)?\b", model_reply)
    
    # Extract all authorized numbers from tool results
    authorized_numbers = set()
    for tr in tool_results:
        # Collect numbers recursively from dict
        def _collect_nums(obj):
            if isinstance(obj, (int, float)):
                authorized_numbers.add(str(obj))
                # Also add rounded variants
                authorized_numbers.add(str(round(float(obj), 1)))
                authorized_numbers.add(str(round(float(obj), 2)))
                authorized_numbers.add(str(round(float(obj), 3)))
                authorized_numbers.add(str(int(obj)))
            elif isinstance(obj, dict):
                for v in obj.values():
                    _collect_nums(v)
            elif isinstance(obj, list):
                for item in obj:
                    _collect_nums(item)
            elif isinstance(obj, str):
                # Pull numbers from formulas or string fields
                for n in re.findall(r"\b\d+(?:\.\d+)?\b", obj):
                    authorized_numbers.add(n)
        _collect_nums(tr)

    # Standard allowed structural numbers (e.g. 24 degrees C, 1, 2, 7 days in a week, 2026, 0)
    allowed_constants = {"0", "1", "2", "3", "4", "5", "6", "7", "10", "12", "24", "100", "2026", "0.0", "1.0", "24.0"}
    all_authorized = authorized_numbers.union(allowed_constants)

    flagged_numbers = []
    for num in found_numbers:
        if num not in all_authorized:
            flagged_numbers.append(num)

    audit_passed = len(flagged_numbers) == 0
    return {
        "audit_passed": audit_passed,
        "found_numbers": found_numbers,
        "flagged_numbers": flagged_numbers,
        "total_checked": len(found_numbers),
    }
