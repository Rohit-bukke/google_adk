"""Analytics module computing period summaries, benchmarks, and campus leaderboards.

Calculations are strictly mathematical and derived from persistent SQLite records.
"""

from datetime import datetime, timedelta, timezone
from typing import Dict, Any, List, Optional
from core.storage import get_db_connection, init_db, DEFAULT_DB_PATH

# ---------------------------------------------------------------------------
# SOURCED BENCHMARKS
# ---------------------------------------------------------------------------
# Source: World Bank / Global Carbon Project (2022) India per capita ~1.9 tonnes CO2e/year
INDIA_PER_CAPITA_DAILY_KG = round(1900 / 365, 2)   # ~5.21 kg CO2e/day
INDIA_PER_CAPITA_WEEKLY_KG = round(INDIA_PER_CAPITA_DAILY_KG * 7, 2)  # ~36.47 kg CO2e/week
INDIA_PER_CAPITA_MONTHLY_KG = round(1900 / 12, 2)  # ~158.33 kg CO2e/month

BENCHMARKS = {
    "today": {
        "benchmark_kg": INDIA_PER_CAPITA_DAILY_KG,
        "label": "Average Indian daily per-capita emission",
        "source": "Global Carbon Project & World Bank National Carbon Accounts (2022)",
    },
    "week": {
        "benchmark_kg": INDIA_PER_CAPITA_WEEKLY_KG,
        "label": "Average Indian weekly per-capita emission",
        "source": "Global Carbon Project & World Bank National Carbon Accounts (2022)",
    },
    "month": {
        "benchmark_kg": INDIA_PER_CAPITA_MONTHLY_KG,
        "label": "Average Indian monthly per-capita emission",
        "source": "Global Carbon Project & World Bank National Carbon Accounts (2022)",
    },
    "all": {
        "benchmark_kg": INDIA_PER_CAPITA_DAILY_KG,
        "label": "Daily average comparison baseline",
        "source": "Global Carbon Project & World Bank National Carbon Accounts (2022)",
    },
}


def _get_date_range_for_period(period: str, reference_date: Optional[datetime] = None):
    """Calculates start and end dates for current and previous comparative periods."""
    if not reference_date:
        reference_date = datetime.now(timezone.utc)
        
    today = reference_date.date()
    period = period.lower().strip()

    if period == "today":
        start_curr = today
        end_curr = today
        start_prev = today - timedelta(days=1)
        end_prev = today - timedelta(days=1)
    elif period == "week":
        # Last 7 days including today
        start_curr = today - timedelta(days=6)
        end_curr = today
        start_prev = start_curr - timedelta(days=7)
        end_prev = start_curr - timedelta(days=1)
    elif period == "month":
        # Last 30 days including today
        start_curr = today - timedelta(days=29)
        end_curr = today
        start_prev = start_curr - timedelta(days=30)
        end_prev = start_curr - timedelta(days=1)
    else:  # 'all'
        start_curr = None
        end_curr = None
        start_prev = None
        end_prev = None

    return (
        start_curr.isoformat() if start_curr else None,
        end_curr.isoformat() if end_curr else None,
        start_prev.isoformat() if start_prev else None,
        end_prev.isoformat() if end_prev else None,
    )


def get_summary(
    user_id: str,
    period: str = "week",
    reference_date: Optional[datetime] = None,
    db_path: str = DEFAULT_DB_PATH
) -> Dict[str, Any]:
    """Computes categorical totals, top emitter, period change, and benchmark comparison."""
    init_db(db_path)
    period = period.lower()
    if period not in ("today", "week", "month", "all"):
        period = "week"

    start_curr, end_curr, start_prev, end_prev = _get_date_range_for_period(period, reference_date)

    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()

        # Query current period
        curr_query = "SELECT category, SUM(kg_co2e) as total_kg, COUNT(*) as count FROM activities WHERE user_id = ?"
        curr_params: List[Any] = [user_id]
        if start_curr and end_curr:
            curr_query += " AND activity_date >= ? AND activity_date <= ?"
            curr_params.extend([start_curr, end_curr])
        curr_query += " GROUP BY category"

        cursor.execute(curr_query, curr_params)
        curr_rows = cursor.fetchall()

        by_category = {}
        total_kg_curr = 0.0
        for r in curr_rows:
            cat = r["category"]
            tot = round(float(r["total_kg"]), 4)
            by_category[cat] = tot
            total_kg_curr += tot

        total_kg_curr = round(total_kg_curr, 4)

        # Identify top emitting category
        top_category = None
        if by_category:
            top_category = max(by_category.items(), key=lambda item: item[1])[0]

        # Query previous period for percentage change
        total_kg_prev = 0.0
        change_pct = None
        if start_prev and end_prev:
            prev_query = "SELECT SUM(kg_co2e) as total_kg FROM activities WHERE user_id = ? AND activity_date >= ? AND activity_date <= ?"
            cursor.execute(prev_query, [user_id, start_prev, end_prev])
            prev_row = cursor.fetchone()
            if prev_row and prev_row["total_kg"] is not None:
                total_kg_prev = round(float(prev_row["total_kg"]), 4)
                if total_kg_prev > 0:
                    change_pct = round(((total_kg_curr - total_kg_prev) / total_kg_prev) * 100.0, 1)

        benchmark_info = BENCHMARKS.get(period, BENCHMARKS["week"])
        benchmark_kg = benchmark_info["benchmark_kg"]
        comparison_to_benchmark = round(total_kg_curr - benchmark_kg, 2)

    return {
        "status": "success",
        "user_id": user_id,
        "period": period,
        "date_range": {
            "start": start_curr,
            "end": end_curr,
        },
        "total_kg_co2e": total_kg_curr,
        "by_category": by_category,
        "top_category": top_category,
        "previous_period_kg_co2e": total_kg_prev if start_prev else None,
        "change_vs_previous_pct": change_pct,
        "benchmark": {
            "benchmark_kg_co2e": benchmark_kg,
            "difference_kg_co2e": comparison_to_benchmark,
            "label": benchmark_info["label"],
            "source": benchmark_info["source"],
        },
    }


def get_leaderboard(
    group_by: str = "group_id",
    period: str = "week",
    reference_date: Optional[datetime] = None,
    db_path: str = DEFAULT_DB_PATH
) -> Dict[str, Any]:
    """Generates per-capita campus leaderboard ranked by lowest emissions per member."""
    init_db(db_path)
    start_curr, end_curr, _, _ = _get_date_range_for_period(period, reference_date)

    query = """
        SELECT 
            COALESCE(a.group_id, u.group_id, 'Unassigned') as group_name,
            SUM(a.kg_co2e) as total_emissions_kg,
            COUNT(DISTINCT a.user_id) as active_members,
            COUNT(a.id) as total_activities
        FROM activities a
        LEFT JOIN users u ON a.user_id = u.user_id
    """
    params: List[Any] = []
    if start_curr and end_curr:
        query += " WHERE a.activity_date >= ? AND a.activity_date <= ?"
        params.extend([start_curr, end_curr])
        
    query += " GROUP BY group_name ORDER BY total_emissions_kg ASC"

    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        rows = cursor.fetchall()

        rankings = []
        for rank, r in enumerate(rows, start=1):
            tot = round(float(r["total_emissions_kg"]), 4)
            members = max(1, int(r["active_members"]))
            per_capita = round(tot / members, 4)
            rankings.append({
                "rank": rank,
                "group_name": r["group_name"],
                "total_emissions_kg": tot,
                "active_members": members,
                "per_capita_kg_co2e": per_capita,
                "total_activities": r["total_activities"],
            })

        # Sort strictly by lowest per-capita emissions (greenest first)
        rankings.sort(key=lambda x: x["per_capita_kg_co2e"])
        for idx, item in enumerate(rankings, start=1):
            item["rank"] = idx

    return {
        "status": "success",
        "period": period,
        "date_range": {"start": start_curr, "end": end_curr},
        "leaderboard": rankings,
        "metric": "per_capita_kg_co2e (lower is better)",
    }
