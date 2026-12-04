# AgenticHealthAI 🏥🤖

AgenticHealthAI is a full-stack AI healthcare triage and clinical decision-support application. It combines a rule-based symptom risk triage engine, a LangGraph + Groq conversational medical agent backed by a PubMed Model Context Protocol (MCP) server, geolocation-based nearby clinic discovery, and MySQL-backed user accounts, medical profiles, and conversation history.

---

## Table of Contents

- [Features](#features)
- [End-to-End Application Flow](#end-to-end-application-flow)
- [Architecture & Directory Structure](#architecture--directory-structure)
- [Tech Stack](#tech-stack)
- [Database Schema](#database-schema)
- [API Reference](#api-reference)
- [Local Setup](#local-setup)
- [Docker Compose Setup](#docker-compose-setup)
- [Cloud Deployment (Render + Vercel)](#cloud-deployment-render--vercel)
- [Troubleshooting](#troubleshooting)

---

## Features

- **User Authentication & Session Management**: Registration and login with BCrypt password hashing (`backend/app/users.py`) and 15-minute client-side session persistence (`localStorage`).
- **Medical Profile Management**: Stores and updates each user's blood group and allergies (`backend/app/medical_profile_user.py`).
- **Rule-Based Symptom Triage**: Detects high-risk emergency symptoms with negation and severity-window checking (`backend/app/triagent.py`), classifying queries into `low`, `high`, or `moderate - high` risk.
- **AI Medical Specialist with PubMed MCP Integration**: Uses LangGraph (`InMemorySaver` per `user_id`), Groq (`openai/gpt-oss-120b`, configurable via `GROQ_MODEL`), and `mcp-use` to query `PubMed-MCP-Server` over `stdio` for peer-reviewed literature before synthesizing a structured clinical summary (`backend/app/agents/agent.py`).
- **Nearby Clinic / Doctor Discovery**: Uses browser geolocation and the Haversine distance formula (`backend/app/doctorconnect.py`) to return the 5 nearest doctors/clinics from MySQL.
- **Conversation History**: Persists user and assistant chat messages in MySQL (`backend/app/store_conversation.py`) and displays recent user queries in the UI.
- **Live Feeds & Safety UX**: Displays rotating WHO RSS headlines on the auth screen, trending PubMed research cards on the dashboard, rotating emergency first-aid tips, and a quick-dial emergency button.

---

## End-to-End Application Flow

### 1. Backend Startup & Database Initialization
1. FastAPI starts in [backend/app/main.py](backend/app/main.py) and ensures the repository root is on `sys.path`.
2. During FastAPI's `lifespan` startup hook, `init_db()` ([backend/init_db.py](backend/init_db.py)) connects to MySQL using environment variables (from the environment or `backend/.env`), creates the schemas/tables if they do not exist, and seeds sample doctors if the `doctors` table is empty.
   - If `DB_NAME` is unset, it uses 4 separate MySQL databases: `user`, `medical_profiles`, `conversation`, and `DoctorDB`.
   - If `DB_NAME` is set (for single-database cloud MySQL providers), all 4 tables are created inside `DB_NAME`.

### 2. Authentication & Dashboard Boot (`frontend/app.js`)
1. On `DOMContentLoaded`, the frontend checks `localStorage` (`agentic_session`) for an active session under the 15-minute timeout, loads WHO news headlines (`api.rss2json.com`), and starts rotating emergency tips.
2. **Signup (`POST /signup`)** creates the user in `users` (BCrypt hash) and creates their initial record in `medical_profiles`.
3. **Login (`POST /login`)** verifies credentials, fetches the user's medical profile, saves the session in `localStorage`, and reveals the main dashboard while fetching 3 trending PubMed articles directly from NCBI E-utilities (`esearch.fcgi` + `esummary.fcgi`).

### 3. Symptom Triage Flow (`POST /triage`)
1. The user enters symptoms in the Symptom Assessment box and clicks **ANALYZE**.
2. `triagent.check_risk(query)` scans for high-risk keywords (`chest pain`, `difficulty breathing`, `unconscious`, `seizure`, `heavy bleeding`, `suicidal thoughts`, `stroke symptoms`), skips negated matches (checking the preceding 3 words for `no`, `not`, `dont`, `don't`, `without`), and checks ±3 surrounding words for severity modifiers (`high`, `severe`, `sudden`, `unbearable`, `worsening`, `persistent`).
3. The UI displays the risk level (`LOW`, `HIGH`, or `MODERATE - HIGH`), clinical advice, and action buttons for **CLINICS** and **AI AGENT**.

### 4. AI Specialist & PubMed MCP Flow (`POST /chat`)
1. `main.py` logs the user's message via `store_conversation.store_conversation(user_id, "user", query)`.
2. `await agent.get_response_async(query, user_id=str(user_id))` invokes the compiled LangGraph `StateGraph` using `thread_id = str(user_id)` so multi-turn memory is preserved in `InMemorySaver`.
3. Inside the `mcp_call` node:
   - `agent.py` resolves `PubMed-MCP-Server/pubmed_server.py` and launches it as an MCP `stdio` subprocess via `MCPClient.from_dict(...)`.
   - `MCPAgent` (backed by Groq `openai/gpt-oss-120b`) calls PubMed MCP tools (`search_pubmed_key_words`, `search_pubmed_advanced`, `get_pubmed_article_metadata`, `download_pubmed_pdf`), which query NCBI E-utilities (`pubmed_web_search.py`).
   - The `finally` block calls `await client.close_all_sessions()` so the subprocess exits cleanly after each request.
   - The retrieved literature and conversation context are passed to `llm.ainvoke(...)` to produce a structured clinical perspective (summary, clinical interpretation, possible causes, non-diagnostic next steps, and medical disclaimer).
4. `main.py` guarantees a `\n\n` separator between the literature section and clinical interpretation, saves the assistant response to `conversations`, and returns `{"response": ...}`.
5. The frontend splits the response on `\n\n` into **VERIFIED LITERATURE** and **CLINICAL INSIGHT** panels.

### 5. Nearby Clinics, Profile & History Flows
- **Nearby Clinics (`GET /doctors?lat=...&lon=...`)**: The browser requests `navigator.geolocation.getCurrentPosition`, sends coordinates to `/doctors`, and `doctorconnect.find_nearest_doctors(lat, lon)` calculates Haversine distances against `doctors` in MySQL and returns the closest 5 clinics.
- **Profile Update (`POST /update-profile`)**: Updates `blood_group` and `allergies` in `medical_profiles` and syncs `localStorage`.
- **History (`GET /history/{user_id}`)**: Queries the 10 most recent `user` role messages from `conversations`.

---

## Architecture & Directory Structure

```text
Healthcare-Agent1/
├── backend/
│   ├── app/
│   │   ├── agents/
│   │   │   └── agent.py              # LangGraph + Groq + MCPAgent orchestration
│   │   ├── cli.py                    # Terminal CLI entrypoint (optional local mode)
│   │   ├── database.py               # MySQL connection helper (supports 4-DB & single DB_NAME)
│   │   ├── doctorconnect.py          # Haversine distance & doctor lookup
│   │   ├── main.py                   # FastAPI app, lifespan DB init, & REST endpoints
│   │   ├── medical_profile_user.py   # CRUD for medical_profiles table
│   │   ├── store_conversation.py     # Persists chat messages to MySQL
│   │   ├── triagent.py               # Rule-based symptom risk assessment
│   │   └── users.py                  # User signup & BCrypt login verification
│   ├── Dockerfile                    # Production container build (uses repo root context)
│   ├── init_db.py                    # Idempotent schema creation & doctor seeding
│   └── requirements.txt              # Backend + PubMed MCP Python dependencies
├── frontend/
│   ├── index.html                    # Single-page UI layout & modals
│   ├── app.js                        # API integration, session state, & UI logic
│   └── style.css                     # Custom styles & animations
├── PubMed-MCP-Server/
│   ├── pubmed_server.py              # FastMCP stdio server exposing PubMed tools
│   ├── pubmed_web_search.py          # NCBI E-utilities search & metadata fetcher
│   └── requirements.txt              # MCP server dependencies
├── .dockerignore
├── docker-compose.yml                # MySQL 8 + FastAPI backend services
├── render.yaml                       # Render web service blueprint
├── requirements.txt                  # Root Python dependencies
└── verify_backend.py                 # Local diagnostic check script
```

---

## Tech Stack

- **Frontend**: HTML5, CSS3, Vanilla JavaScript, Tailwind CSS (CDN), Font Awesome
- **Backend**: Python 3.11, FastAPI, Uvicorn, Pydantic
- **AI & Orchestration**: LangGraph, LangChain Core, `langchain-groq` (`openai/gpt-oss-120b`), `mcp-use`, `mcp` (FastMCP)
- **Database & Security**: MySQL 8 (`mysql-connector-python`), BCrypt (`bcrypt`), `python-dotenv`
- **External APIs**: NCBI PubMed E-utilities, WHO RSS Feed (via rss2json), Browser Geolocation API

---

## Database Schema

Four tables are created automatically on startup by `backend/init_db.py`:

1. **`users`** (in `user` schema, or `DB_NAME`): `id`, `full_name`, `email` (unique), `password_hash`
2. **`medical_profiles`** (in `medical_profiles` schema, or `DB_NAME`): `id`, `user_id` (FK -> `users.id`), `blood_group`, `allergies`
3. **`conversations`** (in `conversation` schema, or `DB_NAME`): `id`, `user_id`, `role`, `message`, `created_at`
4. **`doctors`** (in `DoctorDB` schema, or `DB_NAME`): `id`, `name`, `specialty`, `phone_number`, `latitude`, `longitude` (seeded with 6 sample doctors if empty)

---

## API Reference

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Health check (`{"status": "ok", "service": "AgenticHealthAI API"}`) |
| `GET` | `/health` | Health check for Render / container probes |
| `POST` | `/signup` | Register a user and create their medical profile |
| `POST` | `/login` | Authenticate user and return user info + medical profile |
| `POST` | `/update-profile` | Update `blood_group` and `allergies` for a user |
| `GET` | `/history/{user_id}` | Fetch the latest 10 user symptom/chat queries |
| `POST` | `/triage` | Run rule-based symptom risk triage (`low`, `high`, `moderate - high`) |
| `POST` | `/chat` | Query the LangGraph + PubMed MCP AI specialist and log messages |
| `GET` | `/doctors?lat=&lon=` | Return top 5 nearest doctors sorted by Haversine distance |

---

## Local Setup

### Prerequisites
- Python 3.11+
- MySQL 8+ running locally
- A Groq API key

### 1. Environment Variables
Create `backend/.env` (never commit `.env` files to git) with:
- `GROQ_API_KEY` — Groq API key
- `DB_HOST` — MySQL host (e.g., `localhost`)
- `DB_PORT` — MySQL port (default `3306`)
- `DB_USER` — MySQL username
- `DB_PASSWORD` — MySQL password
- `DB_NAME` *(optional)* — Set this if using a single pre-provisioned MySQL database instead of the 4 separate schemas
- `DB_SSL_CA` *(optional)* — Path to CA certificate if your MySQL server requires TLS verification

### 2. Install Dependencies & Start Backend
```bash
python -m venv venv
source venv/bin/activate
pip install -r backend/requirements.txt

# Optional manual DB init (also runs automatically on FastAPI startup)
python -m backend.init_db

# Start FastAPI server from repository root
uvicorn backend.app.main:app --reload --host 0.0.0.0 --port 8000
```

### 3. Run Frontend Locally
Update `API` in [frontend/app.js](frontend/app.js) if pointing to a local backend (e.g., `http://127.0.0.1:8000`), then serve the `frontend/` directory:
```bash
python -m http.server 3000 --directory frontend
```

### 4. Optional CLI Mode
```bash
python -m backend.app.cli
```

---

## Docker Compose Setup

`docker-compose.yml` starts both MySQL 8 and the FastAPI backend (building from the repository root so both `backend/` and `PubMed-MCP-Server/` are included):

```bash
docker compose up --build
```

- Backend API will be available at `http://localhost:8000` (health check at `http://localhost:8000/health`).
- `docker-compose.yml` overrides `DB_HOST=mysql` and `DB_PORT=3306` so the backend connects to the `mysql` container even if `backend/.env` uses `localhost`. Ensure `MYSQL_ROOT_PASSWORD` matches your configured `DB_PASSWORD`.

---

## Cloud Deployment (Render + Vercel)

### Backend (Render)
Use the included [render.yaml](render.yaml) or configure a Render Web Service with:
- **Root Directory**: `.` (repository root)
- **Build Command**: `pip install -r backend/requirements.txt`
- **Start Command**: `uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT`
- **Health Check Path**: `/health`
- **Environment Variables**: `GROQ_API_KEY`, `DB_HOST`, `DB_USER`, `DB_PASSWORD`, `DB_PORT` (and `DB_NAME` if your managed MySQL provider gives you a single database without `CREATE DATABASE` permissions).

### Frontend (Vercel)
Deploy the `frontend/` directory as a static site on Vercel (`frontend/.vercel/project.json`) and set `const API = "<your-render-url>";` in `frontend/app.js`.

---

## Troubleshooting

- **Missing `PubMed-MCP-Server` files on remote clone / Render**: Ensure `PubMed-MCP-Server` is committed as regular files (not a `160000` git submodule pointer without `.gitmodules`):
  ```bash
  git rm --cached PubMed-MCP-Server && git add PubMed-MCP-Server
  ```
- **Render free-tier cold starts**: If the Render backend has spun down after inactivity, the first request (`login`, `signup`, or `chat`) can take 30–60 seconds to respond.
- **Database permission errors on managed MySQL**: If your MySQL host forbids `CREATE DATABASE`, set `DB_NAME=<your_database_name>` in your environment variables so all tables are created inside that single database.
