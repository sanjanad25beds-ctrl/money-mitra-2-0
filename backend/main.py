"""Money Mitra 2.0 — secure Google Cloud Text-to-Speech backend.

The Google API key lives ONLY in this server's environment
(GOOGLE_TTS_API_KEY). It is never sent to the browser.

Endpoints:
  GET  /health          -> {"ok": true, "tts_configured": bool}
  POST /api/tts         -> {"text": "...", "language": "kn"|"en"|"hi"}
                           returns {"audio_base64": "...", "mime": "audio/mpeg",
                                    "voice": "kn-IN-..."}
                           or a meaningful error JSON.

Voices (natural, native-sounding):
  Kannada  kn-IN  kn-IN-Wavenet-A (female)  [fallback kn-IN-Standard-A]
  English  en-IN  en-IN-Wavenet-D (female)
  Hindi    hi-IN  hi-IN-Wavenet-A (female)
"""
import base64
import os

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

API_KEY = os.environ.get("GOOGLE_TTS_API_KEY", "").strip()
ALLOWED_ORIGINS = [
    o.strip()
    for o in os.environ.get(
        "ALLOWED_ORIGINS",
        "https://sanjanad25beds-ctrl.github.io",
    ).split(",")
    if o.strip()
]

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


class TTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1200)
    language: str = Field(default="kn", pattern="^(kn|en|hi)$")


@app.get("/health")
def health():
    return {"ok": True, "tts_configured": bool(API_KEY)}


@app.post("/api/tts")
async def tts(req: TTSRequest):
    if not API_KEY:
        return {
            "error": "tts_not_configured",
            "message": "Kannada cloud voice is not configured on the server yet.",
        }
    lang_code, voice_name = VOICES[req.language]
    payload = {
        "input": {"text": req.text},
        "voice": {"languageCode": lang_code, "name": voice_name},
        "audioConfig": {
            "audioEncoding": "MP3",
            "speakingRate": 0.92 if req.language == "kn" else 0.95,
            "pitch": 0.0,
        },
    }
    url = "https://texttospeech.googleapis.com/v1/text:synthesize"
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            resp = await client.post(url, params={"key": API_KEY}, json=payload)
    except httpx.HTTPError:
        return {
            "error": "tts_network_error",
            "message": "Could not reach the voice service. Please try again.",
        }
    if resp.status_code != 200:
        return {
            "error": "tts_api_error",
            "status": resp.status_code,
            "message": "Voice generation failed. Please try again in a moment.",
        }
    audio = resp.json().get("audioContent", "")
    if not audio:
        return {
            "error": "tts_empty_audio",
            "message": "Voice generation returned no audio. Please try again.",
        }
    # Validate base64 before returning
    try:
        base64.b64decode(audio, validate=True)
    except Exception:
        return {
            "error": "tts_bad_audio",
            "message": "Voice generation returned invalid audio.",
        }
    return {"audio_base64": audio, "mime": "audio/mpeg", "voice": voice_name}
