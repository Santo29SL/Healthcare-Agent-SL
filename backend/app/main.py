from contextlib import asynccontextmanager
import logging
import os
import sys
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from backend.app import triagent, users, medical_profile_user, doctorconnect, store_conversation
from backend.app.database import get_connection
from backend.app.agents import agent
from backend.init_db import init_db

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize database schemas/tables on startup without blocking boot if DB is unreachable."""
    try:
        init_db()
    except Exception as exc:
        logger.warning("Startup DB initialization skipped/failed: %s", exc)
    yield


app = FastAPI(title="AgenticHealthAI API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class SignupRequest(BaseModel):
    name: str
    email: str
    password: str
    blood_group: str
    allergies: str


class LoginRequest(BaseModel):
    email: str
    password: str


class UserQuery(BaseModel):
    user_id: int
    query: str


class ProfileUpdate(BaseModel):
    user_id: int
    blood_group: str
    allergies: str


@app.get("/")
@app.get("/health")
def health_check():
    return {"status": "ok", "service": "AgenticHealthAI API"}


@app.post("/signup")
def signup(data: SignupRequest):
    try:
        user_id = users.create_user(data.name, data.email, data.password)
        medical_profile_user.create_medical_profiles(user_id, data.blood_group, data.allergies)
        return {"id": user_id, "name": data.name}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/login")
def login(data: LoginRequest):
    try:
        user = users.get_user(data.email, data.password)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Authentication error: {e}")
    if user:
        profile = medical_profile_user.get_medical_profiles(user[0])
        return {
            "id": user[0],
            "name": user[1],
            "email": user[2],
            "profile": {"blood_group": profile[0][2], "allergies": profile[0][3]} if profile else None,
        }
    raise HTTPException(status_code=401, detail="Invalid email or password")


@app.post("/update-profile")
def update_profile(data: ProfileUpdate):
    try:
        medical_profile_user.update_medical_profiles(data.user_id, data.blood_group, data.allergies)
        return {"status": "success"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/history/{user_id}")
def get_history(user_id: int):
    try:
        conn = get_connection("conversation")
        try:
            cursor = conn.cursor()
            try:
                query = "SELECT message, created_at FROM conversations WHERE user_id = %s AND role = 'user' ORDER BY created_at DESC LIMIT 10"
                cursor.execute(query, (user_id,))
                rows = cursor.fetchall()
                return [{"query": r[0], "time": r[1].strftime("%Y-%m-%d %H:%M")} for r in rows]
            finally:
                cursor.close()
        finally:
            conn.close()
    except Exception as e:
        logger.warning("Failed to fetch history for user %s: %s", user_id, e)
        return []


@app.post("/triage")
def triage(data: UserQuery):
    return triagent.check_risk(data.query)


@app.post("/chat")
async def chat(data: UserQuery):
    """Communicates with the AI Agent and logs the conversation."""
    try:
        store_conversation.store_conversation(data.user_id, "user", data.query)
    except Exception as e:
        logger.warning("Failed to store user message: %s", e)

    raw_response = await agent.get_response_async(data.query, user_id=str(data.user_id))

    if "\n\n" not in raw_response:
        formatted_response = f"Literature Summary: Information retrieved.\n\nClinical Interpretation: {raw_response}"
    else:
        formatted_response = raw_response

    try:
        store_conversation.store_conversation(data.user_id, "assistant", formatted_response)
    except Exception as e:
        logger.warning("Failed to store assistant message: %s", e)

    return {"response": formatted_response}


@app.get("/doctors")
def get_doctors(lat: float, lon: float):
    try:
        return [
            {"name": d[0], "specialty": d[1], "phone": d[2], "dist": d[3]}
            for d in doctorconnect.find_nearest_doctors(lat, lon)
        ]
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to fetch nearby doctors: {e}")


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT") or 8000)
    uvicorn.run(app, host="0.0.0.0", port=port)






