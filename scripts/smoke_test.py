"""End-to-End smoke test script for Carbon Coach backend.

Validates /health, /chat, /summary, /activities, and /leaderboard endpoints.
Usage:
    python scripts/smoke_test.py [BASE_URL]
    e.g.: python scripts/smoke_test.py http://127.0.0.1:8000
    e.g.: python scripts/smoke_test.py https://carbon-coach-xyz-uc.a.run.app
"""

import sys
import os
import time
import httpx

DEFAULT_BASE_URL = os.environ.get("BASE_URL", "http://127.0.0.1:8000")


def run_smoke_test(base_url: str = DEFAULT_BASE_URL):
    print(f"\n🌱 Starting Carbon Coach Smoke Test against: {base_url}\n")
    client = httpx.Client(base_url=base_url, timeout=30.0)

    # 1. Health check
    print("1. Checking /health...")
    h_resp = client.get("/health")
    assert h_resp.status_code == 200, f"Health check failed: {h_resp.status_code} {h_resp.text}"
    health_data = h_resp.json()
    print(f"   ✅ Health OK: mode={health_data.get('agent_mode')}, storage={health_data.get('storage')}")

    # 2. Conversational Chat (/chat)
    user_id = f"smoke_user_{int(time.time())}"
    print(f"\n2. Testing /chat turn for user '{user_id}'...")
    chat_payload = {
        "user_id": user_id,
        "session_id": f"sess_{int(time.time())}",
        "message": "I travelled 12 km by bus today and used the AC for 4 hours.",
        "language": "en",
        "group_id": "Hostel_Cauvery",
    }
    chat_resp = client.post("/chat", json=chat_payload)
    assert chat_resp.status_code == 200, f"Chat endpoint failed: {chat_resp.status_code} {chat_resp.text}"
    chat_data = chat_resp.json()
    print(f"   ✅ Chat OK! Reply preview:\n   -------------------------------------------------")
    print(f"   {chat_data['reply'][:200]}...")
    print(f"   -------------------------------------------------")

    # 3. Retrieve logged activities
    print(f"\n3. Checking /activities/{user_id}...")
    act_resp = client.get(f"/activities/{user_id}")
    assert act_resp.status_code == 200, f"Activities check failed: {act_resp.status_code}"
    act_data = act_resp.json()
    print(f"   ✅ Activities OK: Logged items count = {act_data['total_count']}")

    # 4. Retrieve period summary
    print(f"\n4. Checking /summary/{user_id}?period=today...")
    sum_resp = client.get(f"/summary/{user_id}?period=today")
    assert sum_resp.status_code == 200, f"Summary check failed: {sum_resp.status_code}"
    sum_data = sum_resp.json()
    print(f"   ✅ Summary OK: Total emissions = {sum_data['total_kg_co2e']} kg CO2e, Top = {sum_data['top_category']}")

    # 5. Campus Leaderboard
    print(f"\n5. Checking /leaderboard?group_by=hostel&period=week...")
    lead_resp = client.get("/leaderboard?group_by=hostel&period=week")
    assert lead_resp.status_code == 200, f"Leaderboard check failed: {lead_resp.status_code}"
    lead_data = lead_resp.json()
    print(f"   ✅ Leaderboard OK: {len(lead_data['leaderboard'])} group(s) ranked.")

    print("\n🎉 ALL SMOKE TESTS PASSED CLEANLY!\n")


if __name__ == "__main__":
    target_url = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_BASE_URL
    run_smoke_test(target_url)
