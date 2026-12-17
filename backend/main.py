"""Money Mitra 2.0 — free neural Text-to-Speech backend (Edge voices).

No API key, no billing account. Native neural voices:
  Kannada  kn-IN-SapnaNeural  (female, Karnataka Kannada)
  English  en-IN-NeerjaNeural (female, Indian English)
  Hindi    hi-IN-SwaraNeural  (female)

Optional Google Cloud upgrade: if GOOGLE_SERVICE_ACCOUNT_JSON or
GOOGLE_TTS_API_KEY is set in the server environment, Google Cloud TTS
(kn-IN-Wavenet-A / en-IN-Wavenet-D / hi-IN-Wavenet-A) is used instead.
Credentials never reach the browser or GitHub.

Endpoints:
  GET  /health   -> {"ok": true, "tts_configured": true, "engine": str}
  POST /tts      -> {"text": "...", "language": "kn"|"en"|"hi"}
  POST /api/tts  -> same (frontend path)
  Returns {"audio_base64": "...", "mime": "audio/mpeg", "voice": "..."}
  with actual MP3 audio, or a meaningful error JSON.
"""
import base64
import json
import os
import time
from collections import defaultdict, deque

import edge_tts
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

EDGE_VOICES = {
    "kn": "kn-IN-SapnaNeural",
    "en": "en-IN-NeerjaNeural",
    "hi": "hi-IN-SwaraNeural",
}
GOOGLE_VOICES = {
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


def engine() -> str:
    return "google_cloud" if (SA_JSON or API_KEY) else "edge_neural_free"


class TTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1200)
    language: str = Field(default="kn", pattern="^(kn|en|hi)$")


@app.get("/health")
def health():
    voices = (
        {k: v[1] for k, v in GOOGLE_VOICES.items()}
        if engine() == "google_cloud"
        else EDGE_VOICES
    )
    return {
        "ok": True,
        "tts_configured": True,
        "engine": engine(),
        "voices": voices,
    }


async def edge_synthesize(text: str, language: str) -> bytes:
    voice = EDGE_VOICES[language]
    rate = "-8%" if language == "kn" else "-5%"
    communicate = edge_tts.Communicate(text, voice, rate=rate)
    audio = bytearray()
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            audio.extend(chunk["data"])
    return bytes(audio)


def google_bearer_token() -> str | None:
    if not SA_JSON:
        return None
    try:
        from google.auth.transport.requests import Request as GARequest
        from google.oauth2 import service_account

        creds = service_account.Credentials.from_service_account_info(
            json.loads(SA_JSON),
            scopes=["https://www.googleapis.com/auth/cloud-platform"],
        )
        creds.refresh(GARequest())
        return creds.token
    except Exception:
        return None


async def google_synthesize(text: str, language: str) -> bytes | None:
    lang_code, voice_name = GOOGLE_VOICES[language]
    payload = {
        "input": {"text": text},
        "voice": {"languageCode": lang_code, "name": voice_name},
        "audioConfig": {
            "audioEncoding": "MP3",
            "speakingRate": 0.92 if language == "kn" else 0.95,
        },
    }
    headers = {"Content-Type": "application/json"}
    params = {}
    token = google_bearer_token()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    elif API_KEY:
        params["key"] = API_KEY
    else:
        return None
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.post(
            "https://texttospeech.googleapis.com/v1/text:synthesize",
            params=params,
            headers=headers,
            json=payload,
        )
    if resp.status_code != 200:
        return None
    audio_b64 = resp.json().get("audioContent", "")
    return base64.b64decode(audio_b64) if audio_b64 else None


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
    text = req.text.strip()
    if not text:
        return JSONResponse(
            status_code=422,
            content={"error": "empty_text", "message": "No text to speak."},
        )
    try:
        if engine() == "google_cloud":
            audio = await google_synthesize(text, req.language)
            voice = GOOGLE_VOICES[req.language][1]
        else:
            audio = await edge_synthesize(text, req.language)
            voice = EDGE_VOICES[req.language]
    except Exception:
        audio = None
        voice = EDGE_VOICES[req.language]
    if not audio:
        return JSONResponse(
            status_code=502,
            content={
                "error": "tts_failed",
                "message": "Voice generation failed. Please try again in a moment.",
            },
        )
    return {
        "audio_base64": base64.b64encode(audio).decode(),
        "mime": "audio/mpeg",
        "voice": voice,
        "engine": engine(),
    }


@app.post("/tts")
async def tts(req: TTSRequest, request: Request):
    return await synthesize(req, request)


@app.post("/api/tts")
async def api_tts(req: TTSRequest, request: Request):
    return await synthesize(req, request)
