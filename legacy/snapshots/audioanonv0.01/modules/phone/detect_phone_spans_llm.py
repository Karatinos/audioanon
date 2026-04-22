import argparse
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import requests


SYSTEM_PROMPT = (
    "Ты находишь номера телефонов в расшифровке разговора. "
    "На входе список слов с индексами и таймкодами. "
    "Верни только JSON формата: "
    '{"spans":[{"start_index":int,"end_index":int,"confidence":0.0,"reason":"...","normalized_phone":"..."}]}. '
    "Ищи телефоны, продиктованные цифрами (ноль, один, два, три, четыре, пять, шесть, семь, восемь, девять) "
    "и/или числовыми токенами. "
    "Если телефонов нет, верни {'spans':[]}."
)


PHONE_DIGIT_WORDS = {
    "ноль",
    "ноля",
    "нолью",
    "один",
    "одна",
    "одно",
    "два",
    "две",
    "три",
    "четыре",
    "пять",
    "шесть",
    "семь",
    "восемь",
    "девять",
    "десять",
}


def normalize_word(word: str) -> str:
    return re.sub(r"[^0-9a-zA-Zа-яА-ЯёЁ]+", "", word).lower()


def is_phone_like_token(word: str) -> bool:
    w = normalize_word(word)
    if not w:
        return False
    if w in PHONE_DIGIT_WORDS:
        return True
    if re.fullmatch(r"\d{1,3}", w):
        return True
    return False


def heuristic_spans(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    spans: list[dict[str, Any]] = []
    start = None
    last = None

    for i, w in enumerate(words):
        if is_phone_like_token(str(w.get("word", ""))):
            if start is None:
                start = i
            last = i
        else:
            if start is not None and last is not None:
                length = last - start + 1
                if length >= 6:
                    spans.append(
                        {
                            "start_index": start,
                            "end_index": last,
                            "confidence": 0.55,
                            "reason": "heuristic_digit_sequence",
                            "normalized_phone": "",
                        }
                    )
                start = None
                last = None

    if start is not None and last is not None:
        length = last - start + 1
        if length >= 6:
            spans.append(
                {
                    "start_index": start,
                    "end_index": last,
                    "confidence": 0.55,
                    "reason": "heuristic_digit_sequence",
                    "normalized_phone": "",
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
        "Найди интервалы, где клиент диктует номер телефона.\n"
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
    content = data["choices"][0]["message"]["content"]
    content = content.strip()
    content = re.sub(r"^```(?:json)?\s*", "", content)
    content = re.sub(r"\s*```$", "", content)
    parsed = json.loads(content)
    spans = parsed.get("spans", [])
    if not isinstance(spans, list):
        return []
    return spans


def call_ollama_cli(words: list[dict[str, Any]], model: str, ollama_cli_path: str, timeout_s: int) -> list[dict[str, Any]]:
    payload_words = [
        {"i": i, "w": w.get("word", ""), "s": w.get("start", 0.0), "e": w.get("end", 0.0)}
        for i, w in enumerate(words)
    ]
    prompt = SYSTEM_PROMPT + "\nwords=" + json.dumps(payload_words, ensure_ascii=False)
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


def to_time_spans(
    spans: list[dict[str, Any]],
    words: list[dict[str, Any]],
) -> list[dict[str, Any]]:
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
        snippet = " ".join(str(words[i]["word"]) for i in range(start_i, end_i + 1))
        out.append(
            {
                "start_index": start_i,
                "end_index": end_i,
                "start": round(start_t, 3),
                "end": round(end_t, 3),
                "duration": round(end_t - start_t, 3),
                "confidence": float(s.get("confidence", 0.5)),
                "reason": str(s.get("reason", "")),
                "normalized_phone": str(s.get("normalized_phone", "")),
                "text": snippet,
            }
        )
    return out


def process_file(
    in_path: Path,
    out_path: Path,
    model: str,
    base_url: str,
    api_key: str,
    timeout_s: int,
    ollama_cli_path: str,
) -> dict[str, Any]:
    data = json.loads(in_path.read_text(encoding="utf-8"))
    words = data.get("result", {}).get("word_timestamps", [])
    if not isinstance(words, list):
        words = []

    llm_ok = False
    raw_spans: list[dict[str, Any]]
    try:
        if ollama_cli_path:
            raw_spans = call_ollama_cli(words, model=model, ollama_cli_path=ollama_cli_path, timeout_s=timeout_s)
            llm_ok = True
        elif api_key:
            raw_spans = call_llm(words, model=model, base_url=base_url, api_key=api_key, timeout_s=timeout_s)
            llm_ok = True
        else:
            raw_spans = heuristic_spans(words)
    except Exception:
        raw_spans = heuristic_spans(words)

    phone_spans = to_time_spans(raw_spans, words)
    out = {
        "source_file": str(in_path),
        "method": "llm" if llm_ok else "heuristic_fallback",
        "phone_spans": phone_spans,
        "count": len(phone_spans),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Detect phone time spans from ASR word timestamps using LLM")
    parser.add_argument("--input-dir", default=r"C:\audioanon-gigaam\data\transcripts")
    parser.add_argument("--output-dir", default=r"C:\audioanon-gigaam\data\phone_spans")
    parser.add_argument("--model", default=os.getenv("LLM_MODEL", "qwen2.5:3b"))
    parser.add_argument("--base-url", default=os.getenv("LLM_BASE_URL", "http://127.0.0.1:11434"))
    parser.add_argument("--api-key", default=os.getenv("LLM_API_KEY", "ollama"))
    parser.add_argument("--timeout-s", type=int, default=120)
    parser.add_argument("--ollama-cli-path", default=os.getenv("OLLAMA_CLI_PATH", r"C:\audioanon-gigaam\tools\ollama\ollama.exe"))
    parser.add_argument("--skip-existing", action="store_true", default=True)
    args = parser.parse_args()

    input_dir = Path(args.input_dir)
    output_dir = Path(args.output_dir)
    files = sorted(input_dir.glob("*.json"))
    if not files:
        print(f"No json files in: {input_dir}")
        return 1

    ok = 0
    failed = 0
    detected_total = 0

    for idx, in_path in enumerate(files, start=1):
        out_path = output_dir / in_path.name
        if args.skip_existing and out_path.exists():
            print(f"[{idx}/{len(files)}] skip {in_path.name} (exists)")
            ok += 1
            continue
        try:
            res = process_file(
                in_path=in_path,
                out_path=out_path,
                model=args.model,
                base_url=args.base_url,
                api_key=args.api_key,
                timeout_s=args.timeout_s,
                ollama_cli_path=args.ollama_cli_path,
            )
            detected_total += int(res.get("count", 0))
            print(f"[{idx}/{len(files)}] ok   {in_path.name} -> {out_path.name}, spans={res.get('count', 0)}")
            ok += 1
        except Exception as e:
            print(f"[{idx}/{len(files)}] fail {in_path.name}: {e}")
            failed += 1

    summary = {
        "total_files": len(files),
        "ok": ok,
        "failed": failed,
        "detected_spans_total": detected_total,
        "input_dir": str(input_dir),
        "output_dir": str(output_dir),
        "method": "llm_or_heuristic_fallback",
    }
    print("SUMMARY:")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if failed == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
