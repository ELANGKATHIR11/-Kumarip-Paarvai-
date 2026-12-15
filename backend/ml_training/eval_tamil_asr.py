"""Tamil Voice ASR & Civil Entity Extraction Regression Evaluator.

Loads prompts strictly from the path declared in `--tenant-config` (`eval_prompts_path`).
Evaluates configured real ASR engines (Bhashini / Groq Whisper / local faster-whisper),
computes exact WER & CER via Levenshtein edit distance, and scores Tamil civil defect
entity extraction. Never fabricates transcripts or WER scores when keys/audio are absent.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.ml_training.manifest import DEFAULT_ARTIFACTS_DIR, ModelManifestStore
from backend.scripts.bootstrap_tenant import load_tenant_config

PUNCT_RE = re.compile(r"[.,!?;:\-\"'()\[\]{}।]+")
MEASURE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(மீட்டர்|கி\.மீ|அடி|ச\.மீ|m|km|ft|sqm)", re.IGNORECASE)

# Bilingual civil infrastructure keyword rules (zero geography/district hardcoding)
DEFECT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "road_pothole": ("குழி", "குழிகள்", "தார்", "சாலை", "பள்ளம்", "pothole", "road"),
    "oht_spalling": ("மேல்நிலை", "நீர்த்தேக்க", "தொட்டி", "தூண்", "கம்பி", "கசிவு", "spalling", "oht", "tank"),
    "drain_siltation": ("வடிகால்", "சேறு", "அடைப்பு", "அடைத்து", "பிளாஸ்டிக்", "drain", "silt"),
    "pond_algae_waste": ("ஊரணி", "குளம்", "குளத்தில்", "பாசி", "ஆகாயத்தாமரை", "pond", "algae"),
    "concrete_crack": ("விரிசல்", "கான்கிரீட்", "சுவர்", "உதிர்ந்து", "crack", "concrete"),
}

URGENCY_KEYWORDS: tuple[str, ...] = (
    "உடனடி",
    "அவசர",
    "ஆபத்து",
    "முழுவதும்",
    "ஆழமான",
    "urgent",
    "critical",
    "immediate",
)


def normalize_tamil_text(text: str) -> str:
    norm = unicodedata.normalize("NFC", text or "").strip().lower()
    norm = PUNCT_RE.sub(" ", norm)
    return re.sub(r"\s+", " ", norm).strip()


def _levenshtein(seq_a: list[str], seq_b: list[str]) -> int:
    if seq_a == seq_b:
        return 0
    if not seq_a:
        return len(seq_b)
    if not seq_b:
        return len(seq_a)

    prev = list(range(len(seq_b) + 1))
    for i, item_a in enumerate(seq_a, start=1):
        curr = [i]
        for j, item_b in enumerate(seq_b, start=1):
            cost = 0 if item_a == item_b else 1
            curr.append(min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def compute_wer(reference: str, hypothesis: str) -> float:
    ref_words = normalize_tamil_text(reference).split()
    hyp_words = normalize_tamil_text(hypothesis).split()
    if not ref_words:
        return 0.0 if not hyp_words else 1.0
    return round(_levenshtein(ref_words, hyp_words) / float(len(ref_words)), 4)


def compute_cer(reference: str, hypothesis: str) -> float:
    ref_chars = list(normalize_tamil_text(reference).replace(" ", ""))
    hyp_chars = list(normalize_tamil_text(hypothesis).replace(" ", ""))
    if not ref_chars:
        return 0.0 if not hyp_chars else 1.0
    return round(_levenshtein(ref_chars, hyp_chars) / float(len(ref_chars)), 4)


def extract_civil_entities_from_tamil(transcript: str) -> dict[str, Any]:
    """Extract civil defect class, urgency, and numeric measurements from Tamil/English speech."""
    norm = normalize_tamil_text(transcript)
    scores: dict[str, int] = {}
    matched_terms: list[str] = []

    for defect_cls, keywords in DEFECT_KEYWORDS.items():
        hits = [kw for kw in keywords if kw in norm]
        if hits:
            scores[defect_cls] = len(hits)
            matched_terms.extend(hits)

    top_defect = max(scores.items(), key=lambda kv: kv[1])[0] if scores else None
    urgent = any(u in norm for u in URGENCY_KEYWORDS)
    measurements = [f"{m.group(1)} {m.group(2)}" for m in MEASURE_RE.finditer(transcript or "")]

    return {
        "detected_defect": top_defect,
        "defect_scores": scores,
        "urgency_flag": urgent,
        "measurements": measurements,
        "matched_keywords": sorted(set(matched_terms)),
    }


def _transcribe_with_groq(audio_path: Path, api_key: str) -> str:
    import httpx

    with audio_path.open("rb") as fh:
        files = {"file": (audio_path.name, fh, "audio/mpeg")}
        data = {"model": "whisper-large-v3-turbo", "language": "ta"}
        resp = httpx.post(
            "https://api.groq.com/openai/v1/audio/transcriptions",
            headers={"Authorization": f"Bearer {api_key}"},
            files=files,
            data=data,
            timeout=45.0,
        )
        resp.raise_for_status()
        return str(resp.json().get("text") or "").strip()


def _transcribe_with_bhashini(audio_path: Path, api_key: str, user_id: str, pipeline_id: str) -> str:
    import httpx

    b64_audio = base64.b64encode(audio_path.read_bytes()).decode("ascii")
    payload = {
        "pipelineTasks": [
            {
                "taskType": "asr",
                "config": {
                    "language": {"sourceLanguage": "ta"},
                    "audioFormat": audio_path.suffix.lstrip(".") or "mp3",
                    "samplingRate": 16000,
                },
            }
        ],
        "inputData": {"audio": [{"audioContent": b64_audio}]},
    }
    resp = httpx.post(
        "https://dhruva-api.bhashini.gov.in/services/inference/pipeline",
        headers={
            "Authorization": api_key,
            "userID": user_id,
            "ulcaApiKey": api_key,
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=45.0,
    )
    resp.raise_for_status()
    outputs = resp.json().get("pipelineResponse") or []
    if outputs and outputs[0].get("output"):
        return str(outputs[0]["output"][0].get("source") or "").strip()
    return ""


def _transcribe_with_faster_whisper(audio_path: Path) -> str:
    from faster_whisper import WhisperModel

    model = WhisperModel("tiny", device="cpu", compute_type="int8")
    segments, _ = model.transcribe(str(audio_path), language="ta")
    return " ".join(seg.text.strip() for seg in segments).strip()


def evaluate_tamil_asr(
    *,
    tenant_cfg_path: Path | str,
    audio_dir: Path | str | None = None,
    artifacts_dir: Path | str = DEFAULT_ARTIFACTS_DIR,
) -> dict[str, Any]:
    """Run real Tamil ASR + civil entity extraction benchmark and record honest report."""
    tenant_cfg = load_tenant_config(tenant_cfg_path)
    tenant_id = str(tenant_cfg["tenant_id"])
    rel_prompts = tenant_cfg.get("data_sources", {}).get("eval_prompts_path")
    if not rel_prompts:
        raise ValueError("Tenant config missing `data_sources.eval_prompts_path`.")

    prompts_path = Path(rel_prompts)
    if not prompts_path.is_absolute():
        prompts_path = (REPO_ROOT / prompts_path).resolve()
    prompts_doc = json.loads(prompts_path.read_text(encoding="utf-8"))
    prompts: list[dict[str, Any]] = list(prompts_doc.get("prompts") or [])

    # Always evaluate deterministic Tamil civil entity extraction on reference prompts
    entity_hits = 0
    entity_details: list[dict[str, Any]] = []
    for p in prompts:
        extracted = extract_civil_entities_from_tamil(p["text_ta"])
        matched = extracted["detected_defect"] == p["expected_defect"]
        if matched:
            entity_hits += 1
        entity_details.append(
            {
                "id": p["id"],
                "expected_defect": p["expected_defect"],
                "predicted_defect": extracted["detected_defect"],
                "matched": matched,
                "urgency_flag": extracted["urgency_flag"],
            }
        )
    entity_accuracy = round(entity_hits / max(1, len(prompts)), 4)

    resolved_audio_dir = Path(audio_dir) if audio_dir else (REPO_ROOT / "backend" / "data" / "audio_eval")
    audio_files = {
        p["id"]: next(
            (
                cand
                for ext in (".mp3", ".wav", ".ogg", ".webm")
                if (cand := resolved_audio_dir / f"{p['id']}{ext}").is_file()
            ),
            None,
        )
        for p in prompts
    }
    available_clips = {k: v for k, v in audio_files.items() if v is not None}

    bhashini_key = os.environ.get("BHASHINI_API_KEY", "").strip()
    bhashini_user = os.environ.get("BHASHINI_USER_ID", "").strip()
    bhashini_pipe = os.environ.get("BHASHINI_PIPELINE_ID", "").strip()
    groq_key = os.environ.get("GROQ_API_KEY", "").strip()

    provider: str | None = None
    if bhashini_key and bhashini_user:
        provider = "bhashini"
    elif groq_key:
        provider = "groq_whisper"
    else:
        try:
            import faster_whisper  # noqa: F401

            provider = "faster_whisper_local"
        except ImportError:
            provider = None

    if not available_clips:
        report: dict[str, Any] = {
            "tenant_id": tenant_id,
            "status": "MISSING_AUDIO",
            "asr_provider": provider or "UNCONFIGURED",
            "clips_found": 0,
            "prompts_total": len(prompts),
            "reference_entity_extraction_accuracy": entity_accuracy,
            "entity_details": entity_details,
            "wer": None,
            "cer": None,
            "note": "No evaluation audio clips found in backend/data/audio_eval/. Run fetch_datasets.py with edge-tts installed.",
        }
    elif provider is None:
        report = {
            "tenant_id": tenant_id,
            "status": "UNCONFIGURED",
            "asr_provider": "UNCONFIGURED",
            "clips_found": len(available_clips),
            "prompts_total": len(prompts),
            "reference_entity_extraction_accuracy": entity_accuracy,
            "entity_details": entity_details,
            "wer": None,
            "cer": None,
            "note": "Configure BHASHINI_API_KEY, GROQ_API_KEY, or install faster-whisper for live ASR scoring.",
        }
    else:
        wers: list[float] = []
        cers: list[float] = []
        asr_entity_hits = 0
        clip_results: list[dict[str, Any]] = []

        for p in prompts:
            clip = available_clips.get(p["id"])
            if clip is None:
                continue
            if provider == "bhashini":
                hyp = _transcribe_with_bhashini(clip, bhashini_key, bhashini_user, bhashini_pipe)
            elif provider == "groq_whisper":
                hyp = _transcribe_with_groq(clip, groq_key)
            else:
                hyp = _transcribe_with_faster_whisper(clip)

            w = compute_wer(p["text_ta"], hyp)
            c = compute_cer(p["text_ta"], hyp)
            ent = extract_civil_entities_from_tamil(hyp)
            hit = ent["detected_defect"] == p["expected_defect"]
            if hit:
                asr_entity_hits += 1
            wers.append(w)
            cers.append(c)
            clip_results.append(
                {
                    "id": p["id"],
                    "hypothesis": hyp,
                    "wer": w,
                    "cer": c,
                    "entity_matched": hit,
                }
            )

        report = {
            "tenant_id": tenant_id,
            "status": "EVALUATED",
            "asr_provider": provider,
            "clips_found": len(available_clips),
            "prompts_total": len(prompts),
            "wer": round(sum(wers) / max(1, len(wers)), 4),
            "cer": round(sum(cers) / max(1, len(cers)), 4),
            "asr_entity_extraction_accuracy": round(asr_entity_hits / max(1, len(clip_results)), 4),
            "reference_entity_extraction_accuracy": entity_accuracy,
            "clip_results": clip_results,
        }

    store = ModelManifestStore(artifacts_dir)
    store.record_evaluation("tamil_asr_eval", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate Tamil ASR WER/CER & Civil Entity Extraction")
    parser.add_argument("--tenant-config", required=True)
    parser.add_argument("--audio-dir", default=str(REPO_ROOT / "backend" / "data" / "audio_eval"))
    parser.add_argument("--artifacts-dir", default=str(DEFAULT_ARTIFACTS_DIR))
    args = parser.parse_args()

    report = evaluate_tamil_asr(
        tenant_cfg_path=args.tenant_config,
        audio_dir=args.audio_dir,
        artifacts_dir=args.artifacts_dir,
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
