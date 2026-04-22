import argparse
import json
from pathlib import Path

import requests

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def transcribe_one(server_url: str, wav_path: Path, asr_model: str, timeout_s: int) -> dict:
    with wav_path.open("rb") as f:
        files = {"file": (wav_path.name, f, "audio/wav")}
        data = {"asr_model": asr_model}
        response = requests.post(
            f"{server_url}/transcribe_file",
            files=files,
            data=data,
            timeout=timeout_s,
        )

    if response.status_code != 200:
        raise RuntimeError(f"HTTP {response.status_code}: {response.text[:500]}")

    return response.json()


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch transcribe local WAV files into JSON with word timestamps")
    parser.add_argument("--input-dir", default=str(PROJECT_ROOT / "data" / "voice_tinted"))
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "data" / "transcripts"))
    parser.add_argument("--server-url", default="http://127.0.0.1:8080")
    parser.add_argument("--asr-model", default="gigaam-v3:e2e_rnnt")
    parser.add_argument("--timeout-s", type=int, default=1800)
    parser.add_argument("--skip-existing", action="store_true", default=True)
    args = parser.parse_args()

    input_dir = Path(args.input_dir)
    output_dir = Path(args.output_dir)
    wav_files = sorted(input_dir.glob("*.wav"))
    output_dir.mkdir(parents=True, exist_ok=True)

    if not wav_files:
        print(f"No .wav files in: {input_dir}")
        return 1

    ok = 0
    failed = 0
    for idx, wav_path in enumerate(wav_files, start=1):
        out_path = output_dir / f"{wav_path.stem}.json"
        if args.skip_existing and out_path.exists():
            print(f"[{idx}/{len(wav_files)}] skip {wav_path.name} (exists)")
            ok += 1
            continue

        try:
            result = transcribe_one(args.server_url, wav_path, args.asr_model, args.timeout_s)
            out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"[{idx}/{len(wav_files)}] ok   {wav_path.name} -> {out_path.name}")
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
        "server_url": args.server_url,
        "asr_model": args.asr_model,
    }
    print("SUMMARY:")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if failed == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
