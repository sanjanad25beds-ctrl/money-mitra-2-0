# Money Mitra 2.0 — Kannada Cloud Voice Backend

Secure backend for Google Cloud Text-to-Speech. The API key stays on the
server, never in frontend JavaScript.

## Voices
- Kannada: `kn-IN-Wavenet-A` (natural female, kn-IN)
- English: `en-IN-Wavenet-D` (Indian English)
- Hindi: `hi-IN-Wavenet-A`

## One-time setup (Sanjana)
1. Google Cloud Console → create/select a project → enable billing
   (Cloud TTS has a free monthly quota; a billing account is still required).
2. Enable **Cloud Text-to-Speech API**.
3. APIs & Services → Credentials → Create API key. Restrict it to the
   Cloud Text-to-Speech API only.
4. Deploy this folder to Render (or Railway/Fly):
   - Build: `pip install -r requirements.txt`
   - Start: `uvicorn main:app --host 0.0.0.0 --port $PORT`
   - Environment variables:
     - `GOOGLE_TTS_API_KEY` = your restricted key (paste only in Render, never in chat/GitHub)
     - `ALLOWED_ORIGINS` = `https://sanjanad25beds-ctrl.github.io`
5. Send the deployed backend URL (e.g. `https://money-mitra-tts.onrender.com`)
   so the website can be pointed at it.

## Test
- `GET /health` → `{"ok": true, "tts_configured": true}`
- `POST /api/tts` with
  `{"text": "ನಮಸ್ಕಾರ, ನಿಮ್ಮ ಹಣಕಾಸಿನ ನಿರ್ವಹಣೆಗೆ ನಾನು ಸಹಾಯ ಮಾಡುತ್ತೇನೆ. ನಿಮಗೆ ಎಷ್ಟು ಆದಾಯ ಬರುತ್ತದೆ?", "language": "kn"}`
  → returns MP3 audio (base64) in a native Kannada voice.
