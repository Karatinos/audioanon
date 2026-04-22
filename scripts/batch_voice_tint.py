import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

import requests

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def wait_for_server(base_url: str, timeout_s: int = 120) -> None:
    deadline = time.time() + timeout_s
    last_err = None
    while time.time() < deadline:
        try:
            r = requests.get(f"{base_url}/", timeout=5)
            if r.status_code < 500:
                return
        except Exception as e:
            last_err = e
        time.sleep(1)
    raise RuntimeError(f"Server did not become ready in {timeout_s}s. Last error: {last_err}")


def process_one(base_url: str, in_path: Path, out_path: Path, semitones: float, mix: float) -> None:
    with in_path.open("rb") as f:
        files = {"file": (in_path.name, f, "audio/wav")}
        data = {"voice_semitones": f"{semitones}", "voice_mix": f"{mix}"}
        r = requests.post(f"{base_url}/process", files=files, data=data, timeout=600)

    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:500]}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(r.content)


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch voice tint processing via existing AudioAnon API")
    parser.add_argument("--input-dir", default=str(PROJECT_ROOT / "data" / "input"))
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "data" / "voice_tinted"))
    parser.add_argument("--server-url", default="http://127.0.0.1:8000")
    parser.add_argument("--voice-semitones", type=float, default=0.09)
    parser.add_argument("--voice-mix", type=float, default=0.10)
    parser.add_argument("--app-module", default="", help="Optional module for uvicorn, e.g. app.main:app")
    parser.add_argument("--skip-existing", action="store_true", default=True)
    args = parser.parse_args()

    input_dir = Path(args.input_dir)
    output_dir = Path(args.output_dir)
    wav_files = sorted(input_dir.glob("*.wav"))

    if not wav_files:
        print(f"No .wav files found in: {input_dir}")
        return 1

    uvicorn_proc = None
    if args.app_module:
        cmd = [sys.executable, "-m", "uvicorn", args.app_module, "--host", "127.0.0.1", "--port", "8000"]
        uvicorn_proc = subprocess.Popen(cmd)
        print(f"Started server: {' '.join(cmd)}")

    try:
        wait_for_server(args.server_url)

        ok = 0
        failed = 0
        for idx, wav_path in enumerate(wav_files, start=1):
            out_name = f"{wav_path.stem}_voice_tinted.wav"
            out_path = output_dir / out_name

            if args.skip_existing and out_path.exists():
                print(f"[{idx}/{len(wav_files)}] skip {wav_path.name} (exists)")
                ok += 1
                continue

            try:
                process_one(
                    args.server_url,
                    wav_path,
                    out_path,
                    args.voice_semitones,
                    args.voice_mix,
                )
                print(f"[{idx}/{len(wav_files)}] ok   {wav_path.name} -> {out_name}")
                ok += 1
            except Exception as e:
                print(f"[{idx}/{len(wav_files)}] fail {wav_path.name}: {e}")
                failed += 1

        summary = {
            "total": len(wav_files),
            "ok": ok,
            "failed": failed,
            "input_dir": str(input_dir),
            "output_dir": str(output_dir),
            "voice_semitones": args.voice_semitones,
            "voice_mix": args.voice_mix,
        }
        print("SUMMARY:")
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0 if failed == 0 else 2

    finally:
        if uvicorn_proc is not None:
            uvicorn_proc.terminate()
            try:
                uvicorn_proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                uvicorn_proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
