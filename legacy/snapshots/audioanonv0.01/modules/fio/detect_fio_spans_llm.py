import argparse
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import requests


SYSTEM_PROMPT = (
    "Ты анализируешь слова диалога с индексами и таймкодами. "
    "Нужно найти ФИО клиента, которое обычно произносится после фразы 'ваше ФИО'. "
    "Верни только JSON вида "
    '{"spans":[{"start_index":int,"end_index":int,"confidence":0.0,"reason":"...","fio_text":"..."}]}. '
    "Если ФИО не найдено, верни {'spans':[]}."
)


def normalize_word(word: str) -> str:
    return re.sub(r"[^a-zA-Zа-яА-ЯёЁ]+", "", word).lower()


def find_anchor_indices(words: list[dict[str, Any]]) -> list[int]:
    norm = [normalize_word(str(w.get("word", ""))) for w in words]
    anchors = []
    for i in range(len(norm) - 1):
        if norm[i] == "ваше" and norm[i + 1] in {"фио", "ф", "и", "о"}:
            anchors.append(i)
    return anchors


def heuristic_spans(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    anchors = find_anchor_indices(words)
    spans: list[dict[str, Any]] = []
    for a in anchors:
        start = a + 2
        if start >= len(words):
            continue
        end = min(start + 5, len(words) - 1)
        text = " ".join(str(words[i].get("word", "")) for i in range(start, end + 1))
        spans.append(
            {
                "start_index": start,
                "end_index": end,
                "confidence": 0.45,
                "reason": "heuristic_after_phrase_vashe_fio",
                "fio_text": text,
            }
        )
    return spans


def call_llm(
    words: list[dict[str, Any]],
    model: str,
    base_url: str,
    api_key: str,
    timeout_s: int,
) -> list[dict[str, Any]]:
    payload_words = [
        {"i": i, "w": w.get("word", ""), "s": w.get("start", 0.0), "e": w.get("end", 0.0)}
        for i, w in enumerate(words)
    ]
    user_prompt = (
        "Найди интервалы, где произносится ФИО клиента. "
        "Приоритет: текст после фразы 'ваше ФИО'.\n"
        f"words={json.dumps(payload_words, ensure_ascii=False)}"
    )

    url = base_url.rstrip("/") + "/v1/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    body = {
        "model": model,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    }
    response = requests.post(url, headers=headers, json=body, timeout=timeout_s)
    response.raise_for_status()
    data = response.json()
    content = data["choices"][0]["message"]["content"].strip()
    content = re.sub(r"^```(?:json)?\s*", "", content)
    content = re.sub(r"\s*```$", "", content)
    parsed = json.loads(content)
    spans = parsed.get("spans", [])
    return spans if isinstance(spans, list) else []


def call_ollama_cli(words: list[dict[str, Any]], model: str, ollama_cli_path: str, timeout_s: int) -> list[dict[str, Any]]:
    payload_words = [
        {"i": i, "w": w.get("word", ""), "s": w.get("start", 0.0), "e": w.get("end", 0.0)}
        for i, w in enumerate(words)
    ]
    prompt = SYSTEM_PROMPT + "\nНайди ФИО после 'ваше ФИО'.\nwords=" + json.dumps(payload_words, ensure_ascii=False)
    proc = subprocess.run(
        [ollama_cli_path, "run", model, prompt],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
        timeout=timeout_s,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or proc.stdout.strip())
    content = proc.stdout.strip()
    m = re.search(r"\{[\s\S]*\}", content)
    if not m:
        return []
    parsed = json.loads(m.group(0))
    spans = parsed.get("spans", [])
    return spans if isinstance(spans, list) else []


def to_time_spans(spans: list[dict[str, Any]], words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    max_i = len(words) - 1
    for s in spans:
        try:
            start_i = int(s["start_index"])
            end_i = int(s["end_index"])
        except Exception:
            continue
        if start_i < 0 or end_i < 0 or start_i > end_i or end_i > max_i:
            continue
        start_t = float(words[start_i]["start"])
        end_t = float(words[end_i]["end"])
        text = " ".join(str(words[i]["word"]) for i in range(start_i, end_i + 1))
        out.append(
            {
                "start_index": start_i,
                "end_index": end_i,
                "start": round(start_t, 3),
                "end": round(end_t, 3),
                "duration": round(end_t - start_t, 3),
                "confidence": float(s.get("confidence", 0.5)),
                "reason": str(s.get("reason", "")),
                "fio_text": str(s.get("fio_text", text)),
                "text": text,
            }
        )
    return out


def process_file(in_path: Path, out_path: Path, model: str, base_url: str, api_key: str, timeout_s: int, ollama_cli_path: str) -> dict[str, Any]:
    data = json.loads(in_path.read_text(encoding="utf-8"))
    words = data.get("result", {}).get("word_timestamps", [])
    if not isinstance(words, list):
        words = []

    llm_ok = False
    try:
        if ollama_cli_path:
            spans = call_ollama_cli(words, model=model, ollama_cli_path=ollama_cli_path, timeout_s=timeout_s)
            llm_ok = True
        elif api_key:
            spans = call_llm(words, model=model, base_url=base_url, api_key=api_key, timeout_s=timeout_s)
            llm_ok = True
        else:
            spans = heuristic_spans(words)
    except Exception:
        spans = heuristic_spans(words)

    fio_spans = to_time_spans(spans, words)
    out = {
        "source_file": str(in_path),
        "method": "llm" if llm_ok else "heuristic_fallback",
        "fio_spans": fio_spans,
        "count": len(fio_spans),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Detect FIO spans from ASR transcripts")
    parser.add_argument("--input-dir", default=r"C:\audioanon-gigaam\data\transcripts")
    parser.add_argument("--output-dir", default=r"C:\audioanon-gigaam\data\fio_spans")
    parser.add_argument("--model", default=os.getenv("LLM_MODEL", "qwen2.5:3b"))
    parser.add_argument("--base-url", default=os.getenv("LLM_BASE_URL", "http://127.0.0.1:11434"))
    parser.add_argument("--api-key", default=os.getenv("LLM_API_KEY", "ollama"))
    parser.add_argument("--timeout-s", type=int, default=120)
    parser.add_argument("--ollama-cli-path", default=os.getenv("OLLAMA_CLI_PATH", r"C:\audioanon-gigaam\tools\ollama\ollama.exe"))
    parser.add_argument("--skip-existing", action="store_true", default=True)
    args = parser.parse_args()

    files = sorted(Path(args.input_dir).glob("*.json"))
    if not files:
        print(f"No json files in: {args.input_dir}")
        return 1

    ok = 0
    failed = 0
    total_spans = 0
    for idx, in_path in enumerate(files, start=1):
        out_path = Path(args.output_dir) / in_path.name
        if args.skip_existing and out_path.exists():
            print(f"[{idx}/{len(files)}] skip {in_path.name} (exists)")
            ok += 1
            continue
        try:
            res = process_file(in_path, out_path, args.model, args.base_url, args.api_key, args.timeout_s, args.ollama_cli_path)
            total_spans += int(res.get("count", 0))
            print(f"[{idx}/{len(files)}] ok   {in_path.name} -> {out_path.name}, spans={res.get('count', 0)}")
            ok += 1
        except Exception as e:
            print(f"[{idx}/{len(files)}] fail {in_path.name}: {e}")
            failed += 1

    print(
        json.dumps(
            {
                "total_files": len(files),
                "ok": ok,
                "failed": failed,
                "detected_spans_total": total_spans,
                "output_dir": args.output_dir,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if failed == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
