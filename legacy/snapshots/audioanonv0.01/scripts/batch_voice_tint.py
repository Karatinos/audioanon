import argparse
import json
from pathlib import Path

import requests

SESSION = requests.Session()
SESSION.trust_env = False


def process_one(base_url: str, in_path: Path, out_path: Path, semitones: float, mix: float) -> None:
    with in_path.open("rb") as f:
        files = {"file": (in_path.name, f, "audio/wav")}
        data = {"voice_semitones": f"{semitones}", "voice_mix": f"{mix}"}
        r = SESSION.post(f"{base_url}/process", files=files, data=data, timeout=600)
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:500]}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(r.content)


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch voice tint via voice service")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--server-url", default="http://127.0.0.1:8001")
    parser.add_argument("--voice-semitones", type=float, default=0.20)
    parser.add_argument("--voice-mix", type=float, default=0.35)
    parser.add_argument("--skip-existing", action="store_true", default=True)
    args = parser.parse_args()

    wav_files = sorted(Path(args.input_dir).glob("*.wav"))
    if not wav_files:
        print(f"No .wav files found in: {args.input_dir}")
        return 1

    ok = 0
    failed = 0
    for idx, wav_path in enumerate(wav_files, start=1):
        out_path = Path(args.output_dir) / f"{wav_path.stem}_voice_tinted.wav"
        if args.skip_existing and out_path.exists():
            print(f"[{idx}/{len(wav_files)}] skip {wav_path.name} (exists)")
            ok += 1
            continue
        try:
            process_one(args.server_url, wav_path, out_path, args.voice_semitones, args.voice_mix)
            print(f"[{idx}/{len(wav_files)}] ok   {wav_path.name} -> {out_path.name}")
            ok += 1
        except Exception as e:
            print(f"[{idx}/{len(wav_files)}] fail {wav_path.name}: {e}")
            failed += 1

    print(json.dumps({"total": len(wav_files), "ok": ok, "failed": failed}, ensure_ascii=False, indent=2))
    return 0 if failed == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
