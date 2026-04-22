import os
import re
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, HttpUrl
import requests
import tempfile
import torch
import gigaam
import soundfile as sf

app = FastAPI(title="Local GigaAM Server")

MODEL_MAP = {
    "gigaam-v3:e2e_rnnt": "v3_e2e_rnnt",
}
PROJECT_ROOT = Path(__file__).resolve().parent
MODEL_CACHE_DIR = Path(os.getenv("AUDIOANON_MODEL_CACHE", str(PROJECT_ROOT / "models-cache")))

_models = {}


class TranscribeRequest(BaseModel):
    s3_url: HttpUrl
    asr_model: str = "gigaam-v3:e2e_rnnt"


def get_model(asr_model: str):
    if asr_model not in MODEL_MAP:
        raise HTTPException(status_code=400, detail=f"Unsupported asr_model: {asr_model}")
    if asr_model not in _models:
        MODEL_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        device = "cuda" if torch.cuda.is_available() else "cpu"
        _models[asr_model] = gigaam.load_model(
            MODEL_MAP[asr_model],
            download_root=str(MODEL_CACHE_DIR),
            device=device,
        )
    return _models[asr_model]


def _tokenize_words(text: str) -> list[tuple[str, int, int]]:
    # Tokenize words with offsets so we can map redaction back to transcript.
    return [(m.group(0), m.start(), m.end()) for m in re.finditer(r"\b[\w-]+\b", text, re.UNICODE)]


def _build_word_timestamps(utterances: list[dict[str, Any]]) -> list[dict[str, Any]]:
    words_out: list[dict[str, Any]] = []
    for utt_idx, utt in enumerate(utterances):
        text = str(utt.get("transcription", ""))
        boundaries = utt.get("boundaries", (0.0, 0.0))
        if not isinstance(boundaries, (list, tuple)) or len(boundaries) != 2:
            continue

        start, end = float(boundaries[0]), float(boundaries[1])
        if end <= start:
            continue

        words = _tokenize_words(text)
        if not words:
            continue

        step = (end - start) / len(words)
        for i, (word, char_start, char_end) in enumerate(words):
            w_start = start + i * step
            w_end = end if i == len(words) - 1 else (start + (i + 1) * step)
            words_out.append(
                {
                    "word": word,
                    "start": round(w_start, 3),
                    "end": round(w_end, 3),
                    "utterance_index": utt_idx,
                    "char_start": char_start,
                    "char_end": char_end,
                }
            )

    return words_out


def _transcribe_chunked(model: Any, wav_path: Path, chunk_sec: float = 20.0) -> list[dict[str, Any]]:
    audio, sr = sf.read(str(wav_path))
    if sr <= 0:
        raise RuntimeError("Invalid sample rate")
    total_samples = len(audio)
    if total_samples == 0:
        return []

    chunk_samples = max(int(chunk_sec * sr), 1)
    utterances: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="gigaam_chunks_") as td:
        td_path = Path(td)
        start_idx = 0
        while start_idx < total_samples:
            end_idx = min(start_idx + chunk_samples, total_samples)
            chunk_audio = audio[start_idx:end_idx]
            chunk_path = td_path / f"chunk_{start_idx}_{end_idx}.wav"
            sf.write(str(chunk_path), chunk_audio, sr)

            text = model.transcribe(str(chunk_path))
            start_t = float(start_idx) / float(sr)
            end_t = float(end_idx) / float(sr)
            utterances.append({"transcription": text, "boundaries": (start_t, end_t)})

            start_idx = end_idx

    return utterances


def _transcribe_from_path(model: Any, wav_path: Path) -> dict[str, Any]:
    try:
        utterances = model.transcribe_longform(str(wav_path))
        word_timestamps = _build_word_timestamps(utterances)
        method = "uniform_by_utterance_v1"
    except Exception as e:
        # Fallback: if pyannote VAD model is unavailable, use plain ASR and build
        # coarse word timestamps over full audio duration.
        if "pyannote/segmentation-3.0" not in str(e):
            raise HTTPException(status_code=500, detail=f"transcribe failed: {e}")
        try:
            utterances = _transcribe_chunked(model, wav_path, chunk_sec=20.0)
            word_timestamps = _build_word_timestamps(utterances)
            method = "uniform_chunked_fallback_v1"
        except Exception as e2:
            raise HTTPException(status_code=500, detail=f"transcribe fallback failed: {e2}")

    return {
        "utterances": utterances,
        "word_timestamps": word_timestamps,
        "word_timestamps_method": method,
    }


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/vad_and_transcribe")
def vad_and_transcribe(req: TranscribeRequest):
    model = get_model(req.asr_model)

    with tempfile.TemporaryDirectory() as td:
        wav_path = Path(td) / "input.wav"

        try:
            r = requests.get(str(req.s3_url), timeout=300)
        except requests.RequestException as e:
            raise HTTPException(status_code=400, detail=f"Failed to download s3_url: {e}")

        if r.status_code != 200:
            raise HTTPException(status_code=400, detail=f"Failed to download s3_url: {r.status_code}")

        if not r.content:
            raise HTTPException(status_code=400, detail="Downloaded file is empty")

        wav_path.write_bytes(r.content)

        result = _transcribe_from_path(model, wav_path)

    return {
        "asr_model": req.asr_model,
        "s3_url": str(req.s3_url),
        "result": result,
    }


@app.post("/transcribe_file")
async def transcribe_file(
    file: UploadFile = File(...),
    asr_model: str = Form("gigaam-v3:e2e_rnnt"),
):
    model = get_model(asr_model)
    raw_data = await file.read()
    if not raw_data:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")

    suffix = Path(file.filename or "").suffix or ".wav"
    with tempfile.TemporaryDirectory() as td:
        wav_path = Path(td) / f"input{suffix}"
        wav_path.write_bytes(raw_data)
        result = _transcribe_from_path(model, wav_path)

    return {
        "asr_model": asr_model,
        "filename": file.filename or f"input{suffix}",
        "result": result,
    }
