import argparse
import json
import subprocess
from pathlib import Path


def build_filter(spans: list[dict]) -> str:
    parts = ["[0:a]anull[a0]"]
    current = "a0"
    for i, s in enumerate(spans, start=1):
        st = max(0.0, float(s["start"]))
        en = max(st, float(s["end"]))
        nxt = f"a{i}"
        parts.append(f"[{current}]volume=enable='between(t,{st:.3f},{en:.3f})':volume=0[{nxt}]")
        current = nxt
    parts.append(f"[{current}]anull[out]")
    return ";".join(parts)


def apply_redaction(in_wav: Path, spans_json: Path, out_wav: Path, ffmpeg_path: str) -> None:
    spans_data = json.loads(spans_json.read_text(encoding="utf-8"))
    spans = spans_data.get("redaction_spans", [])
    if not spans:
        out_wav.write_bytes(in_wav.read_bytes())
        return

    filt = build_filter(spans)
    cmd = [
        ffmpeg_path, "-y",
        "-i", str(in_wav),
        "-filter_complex", filt,
        "-map", "[out]",
        str(out_wav),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr[:1000])


def main() -> int:
    parser = argparse.ArgumentParser(description="Mute sensitive spans in audio files")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--spans-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--suffix", default="_deidentified")
    parser.add_argument("--ffmpeg-path", default="ffmpeg")
    args = parser.parse_args()

    input_dir = Path(args.input_dir)
    spans_dir = Path(args.spans_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    wav_files = sorted(input_dir.glob("*.wav"))
    if not wav_files:
        print(f"No wav files in {input_dir}")
        return 1

    ok = 0
    failed = 0
    for idx, wav_path in enumerate(wav_files, start=1):
        stem = wav_path.stem.replace("_voice_tinted", "")
        spans_json = spans_dir / f"{stem}.json"
        out_wav = output_dir / f"{stem}{args.suffix}.wav"
        if not spans_json.exists():
            out_wav.write_bytes(wav_path.read_bytes())
            print(f"[{idx}/{len(wav_files)}] no spans {wav_path.name} -> copied")
            ok += 1
            continue
        try:
            apply_redaction(wav_path, spans_json, out_wav, args.ffmpeg_path)
            print(f"[{idx}/{len(wav_files)}] ok   {wav_path.name} -> {out_wav.name}")
            ok += 1
        except Exception as e:
            print(f"[{idx}/{len(wav_files)}] fail {wav_path.name}: {e}")
            failed += 1

    print(json.dumps({"total": len(wav_files), "ok": ok, "failed": failed}, ensure_ascii=False, indent=2))
    return 0 if failed == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
