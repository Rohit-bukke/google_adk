"""Unit tests for SQLite storage, analytics summaries, and campus leaderboards."""

import os
import pytest
from datetime import datetime, timezone
from core.storage import init_db, log_activity, get_activities, register_user, get_db_connection
from core.analytics import get_summary, get_leaderboard
from core.tips import suggest_reductions

TEST_DB_PATH = "test_carbon_coach.db"


@pytest.fixture(autouse=True)
def clean_db():
    init_db(TEST_DB_PATH)
    with get_db_connection(TEST_DB_PATH) as conn:
        conn.execute("DELETE FROM activities")
        conn.execute("DELETE FROM users")
        conn.commit()
    yield
    with get_db_connection(TEST_DB_PATH) as conn:
        conn.execute("DELETE FROM activities")
        conn.execute("DELETE FROM users")
        conn.commit()


def test_activity_logging_and_retrieval():
    # Register user in Hostel Kaveri
    register_user("user_123", name="Aditya", group_id="Hostel_Kaveri", db_path=TEST_DB_PATH)

    # Log bus travel: 12 km = 0.648 kg CO2e
    logged_bus = log_activity(
        user_id="user_123",
        category="travel",
        details={"mode": "bus", "input_distance_km": 12.0},
        kg_co2e=0.648,
        activity_date="2026-10-30",
        db_path=TEST_DB_PATH,
    )
    assert logged_bus["status"] == "success"
    assert logged_bus["activity_id"] is not None

    # Log AC: 4 hours = 4.296 kg CO2e
    logged_ac = log_activity(
        user_id="user_123",
        category="electricity",
        details={"appliance": "ac", "hours": 4.0},
        kg_co2e=4.296,
        activity_date="2026-10-30",
        db_path=TEST_DB_PATH,
    )
    assert logged_ac["status"] == "success"

    # Retrieve activities
    acts = get_activities(user_id="user_123", db_path=TEST_DB_PATH)
    assert len(acts) == 2
    assert acts[0]["category"] == "electricity"
    assert acts[1]["category"] == "travel"


def test_summary_calculation_and_benchmarks():
    ref_date = datetime(2026, 10, 30, 12, 0, 0, tzinfo=timezone.utc)
    
    # User logs 12 km bus (0.648) + 4h AC (4.296)
    log_activity(
        user_id="user_123",
        category="travel",
        details={"mode": "bus", "input_distance_km": 12.0},
        kg_co2e=0.648,
        activity_date="2026-10-30",
        db_path=TEST_DB_PATH,
    )
    log_activity(
        user_id="user_123",
        category="electricity",
        details={"appliance": "ac", "hours": 4.0},
        kg_co2e=4.296,
        activity_date="2026-10-30",
        db_path=TEST_DB_PATH,
    )

    summary = get_summary(user_id="user_123", period="today", reference_date=ref_date, db_path=TEST_DB_PATH)
    assert summary["status"] == "success"
    assert summary["total_kg_co2e"] == round(0.648 + 4.296, 4)
    assert summary["by_category"]["travel"] == 0.648
    assert summary["by_category"]["electricity"] == 4.296
    assert summary["top_category"] == "electricity"
    assert "benchmark" in summary
    assert "Global Carbon Project" in summary["benchmark"]["source"]


def test_campus_leaderboard_per_capita():
    ref_date = datetime(2026, 10, 30, 12, 0, 0, tzinfo=timezone.utc)

    # Hostel Ganga: 2 users, total emissions = 10.0 kg -> 5.0 kg/capita
    log_activity("ganga_user1", "travel", {}, 6.0, "2026-10-30", "Hostel_Ganga", TEST_DB_PATH)
    log_activity("ganga_user2", "food", {}, 4.0, "2026-10-30", "Hostel_Ganga", TEST_DB_PATH)

    # Hostel Yamuna: 1 user, total emissions = 8.0 kg -> 8.0 kg/capita
    log_activity("yamuna_user1", "electricity", {}, 8.0, "2026-10-30", "Hostel_Yamuna", TEST_DB_PATH)

    # Hostel Narmada: 2 users, total emissions = 6.0 kg -> 3.0 kg/capita (Greenest!)
    log_activity("narmada_user1", "waste", {}, 3.0, "2026-10-30", "Hostel_Narmada", TEST_DB_PATH)
    log_activity("narmada_user2", "travel", {}, 3.0, "2026-10-30", "Hostel_Narmada", TEST_DB_PATH)

    leaderboard_res = get_leaderboard(period="week", reference_date=ref_date, db_path=TEST_DB_PATH)
    board = leaderboard_res["leaderboard"]

    # Rank 1 should be Hostel Narmada (3.0 kg/capita)
    assert board[0]["group_name"] == "Hostel_Narmada"
    assert board[0]["per_capita_kg_co2e"] == 3.0

    # Rank 2 should be Hostel Ganga (5.0 kg/capita)
    assert board[1]["group_name"] == "Hostel_Ganga"
    assert board[1]["per_capita_kg_co2e"] == 5.0

    # Rank 3 should be Hostel Yamuna (8.0 kg/capita)
    assert board[2]["group_name"] == "Hostel_Yamuna"
    assert board[2]["per_capita_kg_co2e"] == 8.0


def test_personalized_tips_savings_calculation():
    # User logged 20 km petrol car (20 * 0.145 = 2.9 kg CO2e)
    # and 4h AC (4 * 1.5 * 0.716 = 4.296 kg CO2e)
    log_activity(
        "user_car",
        "travel",
        {"mode": "petrol_car", "input_distance_km": 20.0},
        2.90,
        "2026-10-30",
        db_path=TEST_DB_PATH,
    )
    log_activity(
        "user_car",
        "electricity",
        {"appliance": "ac", "hours": 4.0},
        4.296,
        "2026-10-30",
        db_path=TEST_DB_PATH,
    )

    tips = suggest_reductions(user_id="user_car", period="week", db_path=TEST_DB_PATH)
    assert tips["status"] == "success"
    assert len(tips["recommendations"]) > 0

    # All tips must have a non-zero calculated saving, formula, and source
    for tip in tips["recommendations"]:
        assert tip["estimated_saving_kg_co2e"] > 0
        assert "formula" in tip
        assert "source" in tip
