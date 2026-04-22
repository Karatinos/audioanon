import argparse
import json
import shutil
import subprocess
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def run_cmd(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True)


def get_ffmpeg_path(cli_value: str) -> str:
    if cli_value:
        return cli_value
    return shutil.which("ffmpeg") or r"C:\Users\Слава\MediaGet2\ffmpeg.exe"


def get_ffprobe_path(ffmpeg_path: str) -> str:
    if ffmpeg_path.lower().endswith("ffmpeg.exe"):
        sibling = str(Path(ffmpeg_path).with_name("ffprobe.exe"))
        if Path(sibling).exists():
            return sibling
    return shutil.which("ffprobe") or r"C:\Users\Слава\MediaGet2\ffprobe.exe"


def probe_sample_rate(ffprobe_path: str, wav_path: Path) -> int:
    cmd = [
        ffprobe_path,
        "-v",
        "error",
        "-select_streams",
        "a:0",
        "-show_entries",
        "stream=sample_rate",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(wav_path),
    ]
    p = run_cmd(cmd)
    if p.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {p.stderr.strip()}")
    try:
        return int(p.stdout.strip())
    except ValueError as e:
        raise RuntimeError(f"Invalid sample rate output: {p.stdout!r}") from e


def build_filter(sr: int, pitch_factor: float, wet_mix: float) -> str:
    dry_mix = max(0.0, 1.0 - wet_mix)
    tempo = 1.0 / pitch_factor
    return (
        "[0:a]asplit=2[dry][wet];"
        f"[wet]asetrate={sr}*{pitch_factor:.6f},aresample={sr},atempo={tempo:.6f},"
        "highpass=f=120,lowpass=f=7000,"
        "equalizer=f=2500:t=q:w=1.0:g=4.0,"
        "equalizer=f=4200:t=q:w=1.0:g=2.5[wet2];"
        f"[dry][wet2]amix=inputs=2:weights='{dry_mix:.3f} {wet_mix:.3f}'[out]"
    )


def process_one(
    ffmpeg_path: str,
    ffprobe_path: str,
    input_wav: Path,
    output_wav: Path,
    semitones: float,
    wet_mix: float,
) -> None:
    sr = probe_sample_rate(ffprobe_path, input_wav)
    pitch_factor = 2 ** (semitones / 12.0)
    flt = build_filter(sr, pitch_factor, wet_mix)

    output_wav.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg_path,
        "-y",
        "-i",
        str(input_wav),
        "-filter_complex",
        flt,
        "-map",
        "[out]",
        str(output_wav),
    ]
    p = run_cmd(cmd)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.strip()[:1200])


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Strong but intelligible voice distortion for all WAV files in a folder"
    )
    parser.add_argument("--input-dir", default=str(PROJECT_ROOT / "data" / "input"))
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "data" / "voice_distorted_strong"))
    parser.add_argument("--ffmpeg-path", default="")
    parser.add_argument("--semitones", type=float, default=3.2, help="Noticeable pitch shift")
    parser.add_argument("--wet-mix", type=float, default=0.65, help="Distorted signal weight [0..1]")
    parser.add_argument("--skip-existing", action="store_true", default=True)
    args = parser.parse_args()

    ffmpeg_path = get_ffmpeg_path(args.ffmpeg_path)
    ffprobe_path = get_ffprobe_path(ffmpeg_path)
    if not Path(ffmpeg_path).exists():
        raise SystemExit(f"ffmpeg not found: {ffmpeg_path}")
    if not Path(ffprobe_path).exists():
        raise SystemExit(f"ffprobe not found: {ffprobe_path}")

    input_dir = Path(args.input_dir)
    output_dir = Path(args.output_dir)
    wav_files = sorted(input_dir.glob("*.wav"))
    if not wav_files:
        print(f"No .wav files found in {input_dir}")
        return 1

    ok = 0
    failed = 0

    for idx, wav_path in enumerate(wav_files, start=1):
        out_path = output_dir / f"{wav_path.stem}_voice_distorted.wav"
        if args.skip_existing and out_path.exists():
            print(f"[{idx}/{len(wav_files)}] skip {wav_path.name} (exists)")
            ok += 1
            continue

        try:
            process_one(
                ffmpeg_path=ffmpeg_path,
                ffprobe_path=ffprobe_path,
                input_wav=wav_path,
                output_wav=out_path,
                semitones=args.semitones,
                wet_mix=args.wet_mix,
            )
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
        "semitones": args.semitones,
        "wet_mix": args.wet_mix,
        "ffmpeg_path": ffmpeg_path,
    }
    print("SUMMARY:")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if failed == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
