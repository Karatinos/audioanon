from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import HTMLResponse, StreamingResponse


app = FastAPI(title="AudioAnon Voice Tint")


def infer_format(filename: str, content_type: str | None) -> Literal["wav", "mp3"]:
    name = filename.lower()
    if name.endswith(".wav"):
        return "wav"
    if name.endswith(".mp3"):
        return "mp3"

    if content_type:
        if "wav" in content_type:
            return "wav"
        if "mp3" in content_type:
            return "mp3"

    raise HTTPException(status_code=400, detail="Поддерживаются только файлы .wav или .mp3")


def apply_subtle_voice_tint(
    input_path: str,
    output_path: str,
    semitones: float = 0.09,
    mix: float = 0.10,
) -> None:
    if not -6.0 <= semitones <= 6.0:
        raise HTTPException(status_code=400, detail="voice_semitones должен быть в диапазоне [-6.0, 6.0]")
    if not 0.0 <= mix <= 0.95:
        raise HTTPException(status_code=400, detail="voice_mix должен быть в диапазоне [0.0, 0.95]")

    if mix == 0.0:
        Path(output_path).write_bytes(Path(input_path).read_bytes())
        return

    pitch_factor = 2 ** (semitones / 12.0)
    dry = 1.0 - mix
    wet = mix

    graph = (
        "[0:a]asplit=2[dry][wet];"
        f"[wet]rubberband=pitch={pitch_factor:.6f}:tempo=1.000000:formant=preserved,"
        "highpass=f=120,lowpass=f=7600,"
        "equalizer=f=2600:t=q:w=1.0:g=2.2,"
        "equalizer=f=4200:t=q:w=1.2:g=1.4[wet2];"
        f"[dry][wet2]amix=inputs=2:weights={dry:.3f}\\ {wet:.3f}:normalize=0[out]"
    )

    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        input_path,
        "-filter_complex",
        graph,
        "-map",
        "[out]",
        output_path,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode == 0:
        return

    # Fallback if rubberband filter is unavailable in ffmpeg.
    fallback_graph = (
        "[0:a]asplit=2[dry][wet];"
        "[wet]highpass=f=120,lowpass=f=7600,"
        "equalizer=f=2600:t=q:w=1.0:g=2.2,"
        "equalizer=f=4200:t=q:w=1.2:g=1.4[wet2];"
        f"[dry][wet2]amix=inputs=2:weights={dry:.3f}\\ {wet:.3f}:normalize=0[out]"
    )
    fallback_cmd = [
        "ffmpeg",
        "-y",
        "-i",
        input_path,
        "-filter_complex",
        fallback_graph,
        "-map",
        "[out]",
        output_path,
    ]
    fallback_proc = subprocess.run(fallback_cmd, capture_output=True, text=True)
    if fallback_proc.returncode != 0:
        raise HTTPException(status_code=500, detail=f"Ошибка ffmpeg: {fallback_proc.stderr.strip()}")


@app.get("/", response_class=HTMLResponse)
async def index() -> str:
    return """
    <!doctype html>
    <html lang="ru">
      <head>
        <meta charset="utf-8" />
        <title>AudioAnon мягкая модификация тембра</title>
        <style>
          body { font-family: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background: #0f172a; color: #e5e7eb; display: flex; align-items: center; justify-content: center; min-height: 100vh; margin: 0; }
          .card { background: radial-gradient(circle at top left, #1d4ed8, #020617); padding: 2.5rem 2.75rem; border-radius: 1.5rem; box-shadow: 0 25px 50px -12px rgba(15, 23, 42, 0.8); max-width: 520px; width: 100%; box-sizing: border-box; }
          h1 { font-size: 1.4rem; margin: 0 0 0.75rem; }
          p { margin: 0 0 1rem; color: #cbd5f5; font-size: 0.95rem; }
          label { display: block; margin: 0.75rem 0 0.35rem; font-weight: 500; }
          input[type="file"], input[type="number"] { width: 100%; padding: 0.45rem; border-radius: 0.75rem; border: 1px solid rgba(148, 163, 184, 0.7); background: rgba(15, 23, 42, 0.6); color: #e5e7eb; box-sizing: border-box; }
          button { margin-top: 1.25rem; width: 100%; padding: 0.75rem 1.25rem; border-radius: 999px; border: none; background: linear-gradient(to right, #6366f1, #22c55e); color: white; font-weight: 600; cursor: pointer; }
          .hint { margin-top: 0.75rem; font-size: 0.82rem; color: #9ca3af; }
        </style>
      </head>
      <body>
        <div class="card">
          <h1>AUDIOANON · мягкое изменение тембра</h1>
          <p>Меняет голос минимально, но заметно, сохраняя разборчивость речи.</p>
          <form method="post" action="/process" enctype="multipart/form-data">
            <label for="file">Аудиофайл (.wav или .mp3)</label>
            <input id="file" name="file" type="file" accept=".wav,.mp3,audio/wav,audio/mpeg" required />
            <label for="voice_semitones">Сдвиг тона (semitones, мягко: 0.08 - 0.18, stress: 2.0+)</label>
            <input id="voice_semitones" name="voice_semitones" type="number" step="0.01" value="0.09" min="-6.0" max="6.0" />
            <label for="voice_mix">Сила эффекта (mix, мягко: 0.08 - 0.16, stress: 0.6+)</label>
            <input id="voice_mix" name="voice_mix" type="number" step="0.01" value="0.10" min="0.0" max="0.95" />
            <button type="submit">Обработать и скачать</button>
            <div class="hint">Рекомендуемый пресет: semitones=0.09, mix=0.10.</div>
          </form>
        </div>
      </body>
    </html>
    """


@app.post("/process")
async def process_audio(
    file: UploadFile = File(...),
    voice_semitones: float = Form(0.09),
    voice_mix: float = Form(0.10),
):
    audio_format = infer_format(file.filename or "", file.content_type)

    raw_data = await file.read()
    if not raw_data:
        raise HTTPException(status_code=400, detail="Файл пустой")

    suffix = ".wav" if audio_format == "wav" else ".mp3"
    with tempfile.TemporaryDirectory(prefix="audioanon_") as tmpdir:
        in_path = str(Path(tmpdir) / f"input{suffix}")
        out_path = str(Path(tmpdir) / f"output{suffix}")

        Path(in_path).write_bytes(raw_data)
        apply_subtle_voice_tint(in_path, out_path, semitones=voice_semitones, mix=voice_mix)
        out_bytes = Path(out_path).read_bytes()

    base, ext = os.path.splitext(file.filename or f"audio.{audio_format}")
    out_name = f"{base}_voice_tinted{ext or suffix}"
    media_type = "audio/wav" if audio_format == "wav" else "audio/mpeg"

    return StreamingResponse(
        iter([out_bytes]),
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{out_name}"',
            "X-Voice-Semitones": f"{voice_semitones:.3f}",
            "X-Voice-Mix": f"{voice_mix:.3f}",
        },
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("modules.voice.voice_service:app", host="0.0.0.0", port=8001, reload=True)
