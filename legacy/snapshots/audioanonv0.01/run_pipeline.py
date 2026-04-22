import argparse
import subprocess
import sys
import time
from pathlib import Path

import requests

SESSION = requests.Session()
SESSION.trust_env = False


def wait_for(url: str, timeout_s: int = 120) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            r = SESSION.get(url, timeout=3)
            if r.status_code < 500:
                return
        except Exception:
            pass
        time.sleep(1)
    raise RuntimeError(f"Service not ready: {url}")


def run_cmd(cmd: list[str], cwd: Path) -> None:
    print("RUN:", " ".join(cmd))
    proc = subprocess.run(cmd, cwd=str(cwd))
    if proc.returncode != 0:
        raise RuntimeError(f"Command failed with code {proc.returncode}: {' '.join(cmd)}")


def main() -> int:
    parser = argparse.ArgumentParser(description="AudioAnon v0.01 full local pipeline")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--work-dir", default=r"C:\audioanon-gigaam\audioanonv0.01\data")
    parser.add_argument("--asr-url", default="http://127.0.0.1:8080")
    parser.add_argument("--voice-url", default="http://127.0.0.1:8001")
    parser.add_argument("--asr-model", default="gigaam-v3:e2e_rnnt")
    parser.add_argument("--llm-model", default="qwen2.5:3b")
    parser.add_argument("--ollama-cli-path", default=r"C:\audioanon-gigaam\tools\ollama\ollama.exe")
    parser.add_argument("--voice-semitones", type=float, default=0.2)
    parser.add_argument("--voice-mix", type=float, default=0.35)
    parser.add_argument("--ffmpeg-path", default=r"C:\Users\Слава\MediaGet2\ffmpeg.exe")
    parser.add_argument("--start-asr", action="store_true")
    parser.add_argument("--start-voice", action="store_true")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent
    py = sys.executable

    work = Path(args.work_dir)
    raw = work / "raw_wav"
    voice_tinted = work / "voice_tinted"
    transcripts = work / "transcripts"
    phone = work / "phone_spans"
    fio = work / "fio_spans"
    redaction = work / "redaction_spans"
    final_out = work / "deidentified_wav"
    for d in [raw, voice_tinted, transcripts, phone, fio, redaction, final_out]:
        d.mkdir(parents=True, exist_ok=True)

    input_files = sorted(Path(args.input_dir).glob("*.wav")) + sorted(Path(args.input_dir).glob("*.WAV"))
    for src in input_files:
        dst = raw / src.name
        if not dst.exists():
            dst.write_bytes(src.read_bytes())

    asr_proc = None
    voice_proc = None
    try:
        if args.start_asr:
            asr_cmd = [py, "-m", "uvicorn", "modules.asr.asr_server:app", "--host", "127.0.0.1", "--port", "8080"]
            asr_proc = subprocess.Popen(asr_cmd, cwd=str(root))
            wait_for(args.asr_url + "/health")
        if args.start_voice:
            voice_cmd = [py, "-m", "uvicorn", "modules.voice.voice_service:app", "--host", "127.0.0.1", "--port", "8001"]
            voice_proc = subprocess.Popen(voice_cmd, cwd=str(root))
            wait_for(args.voice_url + "/")

        run_cmd([
            py, str(root / "scripts" / "batch_voice_tint.py"),
            "--input-dir", str(raw),
            "--output-dir", str(voice_tinted),
            "--server-url", args.voice_url,
            "--voice-semitones", str(args.voice_semitones),
            "--voice-mix", str(args.voice_mix),
        ], root)

        run_cmd([
            py, str(root / "scripts" / "batch_transcribe_file.py"),
            "--input-dir", str(raw),
            "--output-dir", str(transcripts),
            "--server-url", args.asr_url,
            "--asr-model", args.asr_model,
        ], root)

        run_cmd([
            py, str(root / "modules" / "phone" / "detect_phone_spans_llm.py"),
            "--input-dir", str(transcripts),
            "--output-dir", str(phone),
            "--model", args.llm_model,
            "--ollama-cli-path", args.ollama_cli_path,
        ], root)

        run_cmd([
            py, str(root / "modules" / "fio" / "detect_fio_spans_llm.py"),
            "--input-dir", str(transcripts),
            "--output-dir", str(fio),
            "--model", args.llm_model,
            "--ollama-cli-path", args.ollama_cli_path,
        ], root)

        run_cmd([
            py, str(root / "scripts" / "merge_redaction_spans.py"),
            "--transcripts-dir", str(transcripts),
            "--phone-dir", str(phone),
            "--fio-dir", str(fio),
            "--output-dir", str(redaction),
        ], root)

        run_cmd([
            py, str(root / "scripts" / "apply_audio_redaction.py"),
            "--input-dir", str(voice_tinted),
            "--spans-dir", str(redaction),
            "--output-dir", str(final_out),
            "--ffmpeg-path", args.ffmpeg_path,
        ], root)

        print(f"DONE. Final files: {final_out}")
        return 0
    finally:
        if asr_proc is not None:
            asr_proc.terminate()
        if voice_proc is not None:
            voice_proc.terminate()


if __name__ == "__main__":
    raise SystemExit(main())
