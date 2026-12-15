"""Live Tamil Voice ASR & Civil Entity Extraction Engine.

Routes audio strictly to configured real ASR backends (Bhashini -> Groq Whisper -> local faster-whisper).
Sanitizes transcripts against prompt injection before downstream agent/NLP use.
Never returns fabricated Tamil transcripts when providers are unconfigured.
"""

from __future__ import annotations

import base64
import os
import tempfile
import time
from pathlib import Path
from typing import Any

from backend.ml_training.eval_tamil_asr import extract_civil_entities_from_tamil
from backend.security.sanitizer import scan_for_prompt_injection


class TamilVoiceEngine:
    """Real multi-provider Tamil speech-to-text engine with honest UNCONFIGURED reporting."""

    def __init__(
        self,
        *,
        bhashini_api_key: str | None = None,
        bhashini_user_id: str | None = None,
        bhashini_pipeline_id: str | None = None,
        groq_api_key: str | None = None,
    ) -> None:
        self.bhashini_api_key = (
            bhashini_api_key if bhashini_api_key is not None else os.environ.get("BHASHINI_API_KEY", "")
        ).strip()
        self.bhashini_user_id = (
            bhashini_user_id if bhashini_user_id is not None else os.environ.get("BHASHINI_USER_ID", "")
        ).strip()
        self.bhashini_pipeline_id = (
            bhashini_pipeline_id
            if bhashini_pipeline_id is not None
            else os.environ.get("BHASHINI_PIPELINE_ID", "")
        ).strip()
        self.groq_api_key = (
            groq_api_key if groq_api_key is not None else os.environ.get("GROQ_API_KEY", "")
        ).strip()

    def active_provider(self) -> str | None:
        if self.bhashini_api_key and self.bhashini_user_id:
            return "bhashini"
        if self.groq_api_key:
            return "groq_whisper"
        try:
            import faster_whisper  # noqa: F401

            return "faster_whisper_local"
        except ImportError:
            return None

    async def transcribe_audio_bytes(
        self,
        audio_bytes: bytes,
        *,
        filename: str = "voice.webm",
        content_type: str = "audio/webm",
    ) -> dict[str, Any]:
        """Transcribe real Tamil audio bytes or return honest UNCONFIGURED status."""
        t0 = time.perf_counter()
        provider = self.active_provider()
        if provider is None:
            return {
                "status": "UNCONFIGURED",
                "provider": None,
                "transcriptTa": "",
                "extractedEntities": {},
                "promptInjectionBlocked": False,
                "latencyMs": round((time.perf_counter() - t0) * 1000.0, 2),
                "messageTa": "தமிழ் குரல் அங்கீகார API (Bhashini / Groq / Whisper) கட்டமைக்கப்படவில்லை; தயவுசெய்து கைமுறையாக உள்ளிடவும்.",
                "messageEn": "Tamil ASR provider is unconfigured (set BHASHINI_API_KEY, GROQ_API_KEY, or install faster-whisper).",
            }

        raw_transcript = ""
        if provider == "bhashini":
            import httpx

            ext = Path(filename).suffix.lstrip(".") or "webm"
            b64_audio = base64.b64encode(audio_bytes).decode("ascii")
            payload = {
                "pipelineTasks": [
                    {
                        "taskType": "asr",
                        "config": {
                            "language": {"sourceLanguage": "ta"},
                            "audioFormat": ext,
                            "samplingRate": 16000,
                        },
                    }
                ],
                "inputData": {"audio": [{"audioContent": b64_audio}]},
            }
            async with httpx.AsyncClient(timeout=45.0) as client:
                resp = await client.post(
                    "https://dhruva-api.bhashini.gov.in/services/inference/pipeline",
                    headers={
                        "Authorization": self.bhashini_api_key,
                        "userID": self.bhashini_user_id,
                        "ulcaApiKey": self.bhashini_api_key,
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
                resp.raise_for_status()
                outputs = resp.json().get("pipelineResponse") or []
                if outputs and outputs[0].get("output"):
                    raw_transcript = str(outputs[0]["output"][0].get("source") or "").strip()

        elif provider == "groq_whisper":
            import httpx

            async with httpx.AsyncClient(timeout=45.0) as client:
                resp = await client.post(
                    "https://api.groq.com/openai/v1/audio/transcriptions",
                    headers={"Authorization": f"Bearer {self.groq_api_key}"},
                    files={"file": (filename, audio_bytes, content_type)},
                    data={"model": "whisper-large-v3-turbo", "language": "ta"},
                )
                resp.raise_for_status()
                raw_transcript = str(resp.json().get("text") or "").strip()

        else:
            from faster_whisper import WhisperModel

            suffix = Path(filename).suffix or ".webm"
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=True) as tmp:
                tmp.write(audio_bytes)
                tmp.flush()
                model = WhisperModel("tiny", device="cpu", compute_type="int8")
                segments, _ = model.transcribe(tmp.name, language="ta")
                raw_transcript = " ".join(s.text.strip() for s in segments).strip()

        is_safe, matched_pattern = scan_for_prompt_injection(raw_transcript)
        if not is_safe:
            return {
                "status": "BLOCKED_PROMPT_INJECTION",
                "provider": provider,
                "transcriptTa": "",
                "extractedEntities": {},
                "promptInjectionBlocked": True,
                "matchedRule": matched_pattern,
                "latencyMs": round((time.perf_counter() - t0) * 1000.0, 2),
                "messageTa": "பாதுகாப்பற்ற உரை வடிவம் கண்டறியப்பட்டு தடுக்கப்பட்டது.",
                "messageEn": "Unsafe instruction pattern detected in transcript and blocked.",
            }

        entities = extract_civil_entities_from_tamil(raw_transcript)
        return {
            "status": "TRANSCRIBED",
            "provider": provider,
            "transcriptTa": raw_transcript,
            "extractedEntities": entities,
            "promptInjectionBlocked": False,
            "latencyMs": round((time.perf_counter() - t0) * 1000.0, 2),
        }
