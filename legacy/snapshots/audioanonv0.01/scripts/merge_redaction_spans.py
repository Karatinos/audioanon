import argparse
import json
from pathlib import Path


def _read_spans(path: Path, key: str) -> list[dict]:
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    spans = data.get(key, [])
    return spans if isinstance(spans, list) else []


def merge_spans(spans: list[dict], pad_ms: int = 150) -> list[dict]:
    if not spans:
        return []
    normalized = []
    for s in spans:
        try:
            start = max(0.0, float(s["start"]) - pad_ms / 1000.0)
            end = max(start, float(s["end"]) + pad_ms / 1000.0)
            normalized.append({"start": start, "end": end, "source": s.get("source", "unknown")})
        except Exception:
            continue
    normalized.sort(key=lambda x: x["start"])

    merged = [normalized[0]]
    for cur in normalized[1:]:
        last = merged[-1]
        if cur["start"] <= last["end"]:
            last["end"] = max(last["end"], cur["end"])
            last["source"] = "combined"
        else:
            merged.append(cur)
    return merged


def main() -> int:
    parser = argparse.ArgumentParser(description="Merge phone/fio spans into redaction spans")
    parser.add_argument("--transcripts-dir", required=True)
    parser.add_argument("--phone-dir", required=True)
    parser.add_argument("--fio-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--pad-ms", type=int, default=150)
    args = parser.parse_args()

    transcripts = sorted(Path(args.transcripts_dir).glob("*.json"))
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    ok = 0
    for idx, tpath in enumerate(transcripts, start=1):
        stem = tpath.stem
        phone_path = Path(args.phone_dir) / f"{stem}.json"
        fio_path = Path(args.fio_dir) / f"{stem}.json"

        phone_spans = _read_spans(phone_path, "phone_spans")
        for s in phone_spans:
            s["source"] = "phone"
        fio_spans = _read_spans(fio_path, "fio_spans")
        for s in fio_spans:
            s["source"] = "fio"

        merged = merge_spans(phone_spans + fio_spans, pad_ms=args.pad_ms)
        out = {
            "source_transcript": str(tpath),
            "redaction_spans": merged,
            "count": len(merged),
        }
        out_path = out_dir / f"{stem}.json"
        out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[{idx}/{len(transcripts)}] {stem}.json spans={len(merged)}")
        ok += 1

    print(json.dumps({"total": len(transcripts), "ok": ok, "output_dir": str(out_dir)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
