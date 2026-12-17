"""Money Mitra 2.0 — secure Google Cloud Text-to-Speech backend.

Credentials live ONLY in this server's environment, never in the browser
or GitHub. Two supported auth modes (service account preferred):
  1. GOOGLE_SERVICE_ACCOUNT_JSON  — full service-account JSON (Render secret)
  2. GOOGLE_TTS_API_KEY           — restricted API key (fallback)

Endpoints:
  GET  /health   -> {"ok": true, "tts_configured": bool, "auth_mode": str}
  POST /tts      -> {"text": "...", "language": "kn"|"en"|"hi"}
  POST /api/tts  -> same (frontend uses this path)
  Returns {"audio_base64": "...", "mime": "audio/mpeg", "voice": "kn-IN-..."}
  or a meaningful error JSON. Actual MP3 audio from Google Cloud.

Voices (natural, native-sounding, verified Google Cloud voice names):
  Kannada  kn-IN  kn-IN-Wavenet-A (female)
  English  en-IN  en-IN-Wavenet-D (female, Indian English)
  Hindi    hi-IN  hi-IN-Wavenet-A (female)
"""
import base64
import json
import os
import time
from collections import defaultdict, deque

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

API_KEY = os.environ.get("GOOGLE_TTS_API_KEY", "").strip()
SA_JSON = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
ALLOWED_ORIGINS = [
    o.strip()
    for o in os.environ.get(
        "ALLOWED_ORIGINS", "https://sanjanad25beds-ctrl.github.io"
    ).split(",")
    if o.strip()
]
RATE_LIMIT_PER_MINUTE = int(os.environ.get("RATE_LIMIT_PER_MINUTE", "30"))

VOICES = {
    "kn": ("kn-IN", "kn-IN-Wavenet-A"),
    "en": ("en-IN", "en-IN-Wavenet-D"),
    "hi": ("hi-IN", "hi-IN-Wavenet-A"),
}

app = FastAPI(title="Money Mitra TTS")
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

_hits: dict[str, deque] = defaultdict(deque)


def rate_limited(ip: str) -> bool:
    now = time.time()
    q = _hits[ip]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= RATE_LIMIT_PER_MINUTE:
        return True
    q.append(now)
    return False


def auth_mode() -> str:
    if SA_JSON:
        return "service_account"
    if API_KEY:
        return "api_key"
    return "not_configured"


def bearer_token() -> str | None:
    """Mint an OAuth token from the service-account JSON, if configured."""
    if not SA_JSON:
        return None
    try:
        from google.auth.transport.requests import Request as GARequest
        from google.oauth2 import service_account

        info = json.loads(SA_JSON)
        creds = service_account.Credentials.from_service_account_info(
            info, scopes=["https://www.googleapis.com/auth/cloud-platform"]
        )
        creds.refresh(GARequest())
        return creds.token
    except Exception:
        return None


class TTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1200)
    language: str = Field(default="kn", pattern="^(kn|en|hi)$")


@app.get("/health")
def health():
    return {
        "ok": True,
        "tts_configured": auth_mode() != "not_configured",
        "auth_mode": auth_mode(),
        "voices": {k: v[1] for k, v in VOICES.items()},
    }


async def synthesize(req: TTSRequest, request: Request):
    ip = request.client.host if request.client else "unknown"
    if rate_limited(ip):
        return JSONResponse(
            status_code=429,
            content={
                "error": "rate_limited",
                "message": "Too many voice requests. Please wait a minute.",
            },
        )
    if auth_mode() == "not_configured":
        return JSONResponse(
            status_code=503,
            content={
                "error": "tts_not_configured",
                "message": "Kannada cloud voice is not configured on the server yet.",
            },
        )
    text = req.text.strip()
    if not text:
        return JSONResponse(
            status_code=422,
            content={"error": "empty_text", "message": "No text to speak."},
        )
    lang_code, voice_name = VOICES[req.language]
    payload = {
        "input": {"text": text},
        "voice": {"languageCode": lang_code, "name": voice_name},
        "audioConfig": {
            "audioEncoding": "MP3",
            "speakingRate": 0.92 if req.language == "kn" else 0.95,
            "pitch": 0.0,
        },
    }
    url = "https://texttospeech.googleapis.com/v1/text:synthesize"
    headers = {"Content-Type": "application/json"}
    params = {}
    token = bearer_token()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    elif API_KEY:
        params["key"] = API_KEY
    else:
        return JSONResponse(
            status_code=503,
            content={
                "error": "tts_auth_failed",
                "message": "Voice service authentication failed on the server.",
            },
        )
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            resp = await client.post(url, params=params, headers=headers, json=payload)
    except httpx.HTTPError:
        return JSONResponse(
            status_code=502,
            content={
                "error": "tts_network_error",
                "message": "Could not reach the voice service. Please try again.",
            },
        )
    if resp.status_code != 200:
        return JSONResponse(
            status_code=502,
            content={
                "error": "tts_api_error",
                "status": resp.status_code,
                "message": "Voice generation failed. Please try again in a moment.",
            },
        )
    audio = resp.json().get("audioContent", "")
    if not audio:
        return JSONResponse(
            status_code=502,
            content={
                "error": "tts_empty_audio",
                "message": "Voice generation returned no audio. Please try again.",
            },
        )
    try:
        base64.b64decode(audio, validate=True)
    except Exception:
        return JSONResponse(
            status_code=502,
            content={
                "error": "tts_bad_audio",
                "message": "Voice generation returned invalid audio.",
            },
        )
    return {"audio_base64": audio, "mime": "audio/mpeg", "voice": voice_name}


@app.post("/tts")
async def tts(req: TTSRequest, request: Request):
    return await synthesize(req, request)


@app.post("/api/tts")
async def api_tts(req: TTSRequest, request: Request):
    return await synthesize(req, request)
