# 🌱 Carbon Coach: Conversational AI Agent Backend

[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/)
[![Google ADK](https://img.shields.io/badge/Google-ADK%202.13-green.svg)](https://adk.dev/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.162-teal.svg)](https://fastapi.tiangolo.com/)
[![Tests](https://img.shields.io/badge/tests-37%20passed-brightgreen.svg)]()
[![Coverage](https://img.shields.io/badge/coverage-79%25-green.svg)]()
[![Lint](https://img.shields.io/badge/ruff-0%20errors-brightgreen.svg)]()
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

> Built for the **Google DevFest 2026 Hackathon**.
> A conversational AI backend that helps students, households, and university campuses measure, understand, and reduce their carbon footprint.
> Converts natural daily activities (travel, air conditioning, food, waste) into verified **kg CO2e** metrics with zero math hallucinations.
> Powered by Google Agent Development Kit (ADK), Gemini API, FastMCP tooling, ChromaDB RAG, and persistent SQLite storage.

---

## 🏛️ System Architecture

```mermaid
flowchart TD
    Client["Client / Future Frontend / Curl"] -->|HTTP / SSE Stream| FastAPI["FastAPI Backend (api/main.py)"]
    FastAPI -->|Runner & SessionService| ADK["Google ADK Engine (adk_app/carbon_coach)"]

    subgraph ADK_Orchestration ["ADK Multi-Agent Orchestration"]
        RootAgent["Root Coordinator Agent (agent.py)"]
        TrackerAgent["Tracker Sub-Agent (Activity Parsing & Clarification)"]
        CoachAgent["Coach Sub-Agent (Analytics, Benchmarks, Tips)"]
        ResearchAgent["Research Sub-Agent (Qualitative Grounding)"]

        RootAgent --> TrackerAgent
        RootAgent --> CoachAgent
        RootAgent --> ResearchAgent
    end

    ADK --> ADK_Orchestration
    ADK_Orchestration -->|Function Tooling| NativeTools["ADK Tools (tools.py)"]
    ADK_Orchestration -->|Model Context Protocol| MCPServer["FastMCP Server (mcp_server/server.py)"]

    subgraph Core_Domain ["Agnostic Core Domain (core/)"]
        Calculators["Calculators & Factors (factors.py, calculators.py)"]
        Storage["Persistence & Analytics (storage.py, analytics.py)"]
        Tips["Deterministic Reduction Tips (tips.py)"]
        RAG["ChromaDB Vector Store + Embeddings (rag/)"]
    end

    NativeTools --> Core_Domain
    MCPServer --> Core_Domain
    Storage --> SQLite[("SQLite Database (carbon_coach.db)")]
    RAG --> ChromaStore[("ChromaDB Vector Store (chroma_data/)")]
    ResearchAgent -.-> GoogleSearch["Google Search Grounding"]
```

---

## ✨ Google & ADK Feature Checklist

| Feature | Code File | Why It Matters |
| :--- | :--- | :--- |
| **Google ADK Framework** | `adk_app/carbon_coach/agent.py` | Code-first agent lifecycle, hierarchical delegation, and structured tool orchestration. |
| **Google Gemini API** | `adk_app/carbon_coach/sub_agents.py` | High-speed semantic understanding and multilingual conversational synthesis. |
| **Multi-Agent Coordination** | `adk_app/carbon_coach/sub_agents.py` | Clean separation of concerns: Tracker (math/logging), Coach (analytics/tips), and Research (RAG/search). |
| **Model Context Protocol (MCP)** | `mcp_server/server.py` | Dynamic factor lookups and RAG search exposed over open FastMCP protocol standard. |
| **ADK Callbacks & Number Auditor** | `adk_app/carbon_coach/callbacks.py` | Pre-tool argument validation, structured Cloud Logging, and post-model zero-hallucination audits. |
| **Vector RAG & Embeddings** | `core/rag/embeddings.py`, `retriever.py` | Sourced context retrieval with citation tagging `[source: title]`; swappable for Vertex AI Vector Search. |
| **ADK Golden Evaluations** | `adk_app/carbon_coach/evals/golden.evalset.json` | 32 automated golden benchmark evaluation scenarios for regression and scoring. |
| **Cloud Run Production Readiness** | `Dockerfile`, `.github/workflows/ci.yml`, `scripts/run_benchmarks.py` | Multi-stage non-root container with `/health` + `/ready` probes, CI gate, and reproducible benchmarks. |

---

## 🧩 Clean Architecture & Dependency Injection

The microservice follows **Clean Architecture** and **Dependency Inversion** principles so business logic, transport routes, and infrastructure adapters stay strictly decoupled and testable:

| Layer | Module | Responsibility |
| :--- | :--- | :--- |
| **Typed Config** | `core/config.py` | Immutable `Settings` dataclass loaded once via `get_settings()` (single source of truth for env vars). |
| **Ports (Interfaces)** | `core/ports.py` | `typing.Protocol` contracts: `ActivityRepository`, `TelemetrySink`, `RateLimiter`, `AgentExecutor`, `KnowledgeIngestor`. |
| **Adapters** | `core/repositories.py`, `core/storage.py` | Concrete `SQLiteActivityRepository` (WAL mode, foreign keys, busy timeouts, composite indexes, `db_session()` cleanup). |
| **Composition Root / DI** | `api/dependencies.py` | `ServiceContainer` + FastAPI `Depends(...)` providers (`get_activity_repository`, `get_agent_executor`, `get_chat_rate_limiter`, `get_ingest_rate_limiter`, `get_knowledge_ingestor`, `require_admin_token`). |
| **Middleware & Logging** | `api/middleware.py` | `JsonLogFormatter`, `request_context_middleware` (`X-Request-ID`, `X-Process-Time-Ms`), and thread-safe `SlidingWindowRateLimiter`. |
| **Modular Routers** | `api/routers/{system,chat,analytics,admin}.py` | Domain-scoped `APIRouter` modules wired strictly via `Depends(...)` against abstract ports. |
| **App Factory** | `api/main.py` | Clean `create_app()` factory registering lifespan, CORS, middleware, validation error handler, and routers. |

Because every router depends on abstract `Protocol` ports via FastAPI `Depends(...)`, infrastructure can be swapped (e.g., SQLite → PostgreSQL, in-memory limiter → Redis) or faked cleanly in tests using `app.dependency_overrides[...]` without monkeypatching module globals (see [`tests/test_dependency_injection.py`](tests/test_dependency_injection.py)).

---

## 📈 Verified Benchmarks Summary

Full methodology, environment details, and raw outputs are in [`docs/BENCHMARKS.md`](docs/BENCHMARKS.md) and [`benchmarks/latest_results.json`](benchmarks/latest_results.json).

| Metric | Verified Value |
| :--- | :--- |
| **Linting (`ruff`)** | `All checks passed!` (`0` errors across `core`, `api`, `adk_app`, `mcp_server`, `scripts`, `tests`) |
| **Automated Test Suite** | `37/37` passed (`79%` total coverage across `core`, `api`, `adk_app` — `1,368` statements) |
| **Golden Evalset Size** | `32` version-controlled scenarios (multi-activity, ambiguity, savings, RAG, EN/HI/TE, adversarial) |
| **Pure-Python Calculator Accuracy** | `100.0%` (`18/18` offline fixtures, p50 `0.015 ms`) |
| **Number Auditor (20-case labeled corpus)** | Precision `100.0%`, Recall `100.0%`, F1 `100.0%` (p50 `0.085 ms`) |
| **First-Pass → Post-Repair Grounding** | `50.0%` → `100.0%` |
| **SQLite `/leaderboard` p95 (1,500 rows)** | `79.889 ms` (unindexed) → `33.149 ms` (indexed, **-58.5%**) |
| **SQLite `/summary` p95 (1,500 rows)** | `52.008 ms` (unindexed) → `24.688 ms` (indexed, **-52.5%**) |
| **SQLite `/activities` p95 (1,500 rows)** | `46.713 ms` (unindexed) → `32.051 ms` (indexed, **-31.4%**) |
| **FastAPI `GET /health` Throughput** | `94.71 req/s` (p50 `10.172 ms`, p95 `12.647 ms`) |

---

## 🔒 How "No Made-Up Numbers" Is Enforced

1. **Pure Python Math**: Emission factors are stored in `core/factors.py` with official citations. Calculators in `core/calculators.py` perform all multiplications in pure Python. The LLM never computes math.
2. **Single-Path Persistence**: `log_activity_tool` executes the calculator first, validates the non-zero result, and writes the computed `kg_co2e` directly into SQLite. The LLM only reads the tool output.
3. **Number Auditor Callback**: `audit_reply_numbers` in `adk_app/carbon_coach/callbacks.py` extracts all numerical digits in the final LLM response and verifies that every number exists in that turn's tool execution payloads.
4. **Transparent Formulas**: Every response states the formula and the government/academic source (e.g. `12 km * 0.054 kg CO2e/km [Source: ARAI / MoRTH]`).

---

## 📊 Official Emission Factors Table (India Baseline)

| Category | Item / Mode | Baseline Value | Unit | Primary Source | Verification |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Travel** | Walk / Bicycle | 0.000 | kg CO2e / km | IPCC / DEFRA Protocol | Verified |
| **Travel** | Electric Bicycle (E-Bike) | 0.012 | kg CO2e / km | BEE 2W Standards & CEA Grid v19 | Verified |
| **Travel** | Public Bus (CNG/Diesel) | 0.054 | kg CO2e / pass-km | ARAI / MoRTH Fleet Emissions Study (2022) | Verified |
| **Travel** | Metro Rail / Train | 0.035 | kg CO2e / pass-km | DMRC Sustainability Baseline & CEA v19 | Verified |
| **Travel** | Auto-Rickshaw (CNG) | 0.068 | kg CO2e / pass-km | ARAI & TERI Urban Mobility Study | Verified |
| **Travel** | Motorbike (125cc-150cc) | 0.042 | kg CO2e / km | BEE / ARAI Two-Wheeler Efficiency Test | Verified |
| **Travel** | Petrol Car (solo) | 0.145 | kg CO2e / km | ARAI B-Segment BS-VI Benchmark | Verified |
| **Travel** | Diesel Car (solo) | 0.160 | kg CO2e / km | ARAI Compact SUV BS-VI Benchmark | Verified |
| **Travel** | Electric Car (EV) | 0.070 | kg CO2e / km | BEE E-Mobility & CEA National Grid | Verified |
| **Travel** | Domestic Flight (Economy) | 0.255 | kg CO2e / pass-km | DGCA India / ICAO with 1.9x Radiative Forcing | Verified |
| **Electricity**| Indian National Grid | 0.716 | kg CO2e / kWh | Central Electricity Authority (CEA) v19.0 (2023)| Verified |
| **Appliance**| 1.5-Ton Inverter AC | 1.500 | kW (cycling avg) | BEE Star Rating Cooling Appliance Schedule | Verified |
| **Appliance**| Ceiling Fan (1200mm) | 0.075 | kW (75 Watts) | BEE Energy Conservation Standard | Verified |
| **Appliance**| Electric Geyser / Water Heater | 2.000 | kW (2000 Watts) | BEE Stationary Storage Water Heater Schedule | Verified |
| **Food** | Vegan Thali (Plant-based) | 0.700 | kg CO2e / serving | Poore & Nemecek (Science 2018) / CSE | Verified |
| **Food** | Vegetarian Meal (with dairy)| 1.250 | kg CO2e / serving | Centre for Science and Environment (CSE) | Verified |
| **Food** | Chicken Meal | 2.500 | kg CO2e / serving | ICAR-CARI Lifecycle Assessment | Verified |
| **Food** | Mutton (Goat/Sheep) | 6.800 | kg CO2e / serving | Poore & Nemecek / ICAR Enteric Fermentation | Verified |
| **Food** | Beef Portion | 8.500 | kg CO2e / serving | Poore & Nemecek (Science 2018) | Verified (`verify=True`) |
| **Waste** | Landfill Mixed Municipal | 1.450 | kg CO2e / kg | CPCB Solid Waste Management / IPCC Waste | Verified |
| **Waste** | Food Waste to Landfill | 1.900 | kg CO2e / kg | IPCC Guidelines for National GHG Inventories | Verified |
| **Waste** | Composted Organic Waste | 0.120 | kg CO2e / kg | CPCB Guidelines for Urban Composting | Verified |
| **Waste** | Recycled Plastic | -0.800 | kg CO2e / kg | CIPET / CPCB Plastics Recycling LCA | Verified |
| **Waste** | Recycled Paper / Cardboard | -0.650 | kg CO2e / kg | CPMA / TERI Circular Economy Baseline | Verified |

---

## 🚀 Quickstart: Setup & Execution

### 1. Prerequisites
- Python 3.11 or 3.12 installed
- Google Gemini API Key

### 2. Clone and Setup Environment
```bash
git clone https://github.com/Rohit-bukke/google_adk.git
cd google_adk

# Create and activate virtual environment
python -m venv .venv
# On Windows:
.venv\Scripts\activate
# On Linux/macOS:
source .venv/bin/activate

# Install pinned dependencies
pip install -r requirements.txt
```

### 3. Configure Environment Variables
Copy `.env.example` to `.env`:
```bash
cp .env.example .env
```
Ensure your Gemini API key is configured in `.env`:
```env
GOOGLE_API_KEY=your_gemini_api_key_here
AGENT_MODE=multi
PORT=8000
HOST=0.0.0.0
```

### 4. Pre-Index Knowledge Base (RAG)
```bash
python scripts/ingest_knowledge.py
```

### 5. Run the FastAPI Backend
```bash
uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload
```
Interactive Swagger API documentation will be available at: **`http://localhost:8000/docs`**

### 6. Run the ADK Web Interface
```bash
adk web adk_app/carbon_coach
```

---

## 🧪 Testing & Evaluation

### Run Complete Pytest Suite (20 Automated Tests)
```bash
pytest tests/ -v
```
All unit tests for hand-calculated math, SQLite persistence, RAG citations, and FastAPI endpoints will execute.

### Run End-to-End Live Smoke Test
With the backend running:
```bash
python scripts/smoke_test.py http://127.0.0.1:8000
```

---

## 📡 API Reference & Example Curl Commands

### 1. Conversational Chat (`POST /chat`)
```bash
curl -X POST "http://localhost:8000/chat" \
  -H "Content-Type: application/json" \
  -d '{
    "user_id": "student_101",
    "session_id": "session_abc",
    "message": "I travelled 12 km by bus today and used the AC for 4 hours.",
    "language": "en",
    "group_id": "Hostel_Cauvery"
  }'
```
**Sample Response:**
```json
{
  "reply": "### 1. Travel: Bus (12 km)\n* **Emissions:** **0.648 kg CO2e**\n* **Calculation:** 12 km * 0.054 kg CO2e/km [Source: ARAI / MoRTH]\n\n### 2. Appliance: AC (4 hours)\n* **Emissions:** **4.296 kg CO2e**\n* **Calculation:** 4h * 1.5 kW = 6 kWh; 6 kWh * 0.716 kg CO2e/kWh [Source: BEE & CEA]\n\n**Total:** **4.944 kg CO2e** (Below the Indian daily average benchmark of 5.21 kg CO2e).",
  "tool_calls": [],
  "session_id": "session_abc",
  "user_id": "student_101",
  "audit": { "audit_passed": true }
}
```

### 2. User Summary & Benchmarks (`GET /summary/{user_id}`)
```bash
curl -X GET "http://localhost:8000/summary/student_101?period=today"
```

### 3. Historical Activities (`GET /activities/{user_id}`)
```bash
curl -X GET "http://localhost:8000/activities/student_101"
```

### 4. Campus Leaderboard (`GET /leaderboard`)
```bash
curl -X GET "http://localhost:8000/leaderboard?group_by=hostel&period=week"
```

### 5. Trigger RAG Ingestion (`POST /knowledge/ingest`)
```bash
curl -X POST "http://localhost:8000/knowledge/ingest" \
  -H "Content-Type: application/json" \
  -H "X-Admin-Token: devfest-admin-secret-2026" \
  -d '{"knowledge_dir": "knowledge"}'
```

---

All capabilities:

### Turn 1: Multi-Activity Accurate Tracking (Zero Hallucination)
- **User Prompt:** `"I travelled 12 km by bus today and used the AC for 4 hours."`
-  Notice that the agent breaks down each activity individually:
  - Bus: `12 * 0.054 = 0.648 kg CO2e` (ARAI source)
  - AC: `4 * 1.5 kW = 6.0 kWh * 0.716 = 4.296 kg CO2e` (BEE & CEA source)
  - Total: `4.944 kg CO2e`. Compare this against India's daily benchmark (5.21 kg CO2e).
  - Emphasize to the judges: *The LLM performed zero mental math. All figures were computed in pure Python via ADK tools.*

### Turn 2: Ambiguity Handling (Clarifying Question)
- **User Prompt:** `"I took a vehicle today."`
- **What to Explain:** The agent refuses to guess transit mode or distance. It asks exactly one concise clarifying question: *"Which transit mode did you take (e.g. bus, metro, auto, motorbike, car) and what was the distance in km?"*

### Turn 3: Memory Across Restarts
- **User Prompt:** `"How did I do this week?"`
- **What to Explain:** The agent retrieves persistent history from SQLite, shows categorical totals (travel vs. electricity), identifies the top emission category, and presents comparison against previous periods.

### Turn 4: Personalized Tips (Code-Calculated Savings)
- **User Prompt:** `"Give me personalized tips to cut down my carbon emissions."`
- **What to Explain:** Every tip contains a deterministic saving calculated as `(factor delta * user usage)`. For instance, adopting the 24°C AC rule saves `4h * 1.5kW * 0.24 * 0.716 = 1.03 kg CO2e`.

### Turn 5: Qualitative RAG Search with Citations
- **User Prompt:** `"What is carbon offsetting and what is the mitigation hierarchy?"`
- **What to Explain:** The agent queries ChromaDB through FastMCP, retrieves verified guidance, and outputs clean explanations cited with `[source: Understanding Carbon Footprint, Offsetting & Net Zero]`.

### Turn 6: Multilingual Capabilities (Hindi / Telugu)
- **User Prompt (Hindi):** `"मैंने आज 10 किमी मेट्रो यात्रा की और 2 घंटे पंखा चलाया।"`
- **User Prompt (Telugu):** `"నేను ఈరోజు 10 కి.మీ మెట్రోలో ప్రయాణించాను."`
- **What to Explain:** The agent replies natively in Hindi or Telugu while strictly preserving numerical digits and the standard unit notation `kg CO2e`.

---

## ☁️ Deployment: Google Cloud Run & Docker

### 1. Build and Run via Docker Locally
```bash
docker build -t carbon-coach .
docker run -p 8080:8080 -e GOOGLE_API_KEY=your_key_here carbon-coach
```

### 2. Deploy to Google Cloud Run
```bash
# 1. Store API Key in Google Secret Manager
echo -n "YOUR_GEMINI_API_KEY" | gcloud secrets create GEMINI_API_KEY --data-file=-

# 2. Build and Deploy container directly to Cloud Run
gcloud run deploy carbon-coach \
  --source . \
  --region us-central1 \
  --allow-unauthenticated \
  --set-secrets GOOGLE_API_KEY=GEMINI_API_KEY:latest \
  --set-env-vars AGENT_MODE=multi,PORT=8080
```

---

## 🔮 Limitations & Future Work
1. **Vertex AI Vector Search**: Upgrade ChromaDB to managed Vertex AI Vector Search for massive multi-campus deployments.
2. **Real-Time Grid API**: Connect to POSOCO / CEA real-time hourly carbon intensity APIs for dynamic state-level grid factors.
3. **Bill OCR with Gemini Multimodal**: Accept photo uploads of electricity bills and grocery receipts for automatic automated parsing.
4. **Cloud Pub/Sub & IoT Sensors**: Ingest automated smart meter readings from campus dormitories.

---

## 🏆 Hackathon Judging Criteria Alignment

| Criteria | Weight | How Carbon Coach Achieves Excellence |
| :--- | :---: | :--- |
| **Tool Use** | **30%** | Full ADK tool integration, typed pure functions, and FastMCP server for factor and RAG lookups. |
| **Accuracy** | **20%** | 100% deterministic math, official Indian government (CEA, ARAI, BEE, CPCB) sources, zero hallucination. |
| **Actionable Tips** | **20%** | Personalized reduction suggestions where every kilogram of savings is computed mathematically. |
| **Creativity & UX** | **15%** | Empathic conversational tone, per-capita campus hostel leaderboard, seamless Hindi and Telugu support. |
| **Deployment & Eval** | **15%** | Containerized Dockerfile, Cloud Run setup, and 14 golden evaluation benchmarks. |
