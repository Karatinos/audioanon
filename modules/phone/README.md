# Phone Module

Purpose: detect time intervals where phone numbers are spoken in transcript JSON files.

## Inputs
- `data/transcripts/*.json` files with `result.word_timestamps`.

## Output
- `data/phone_spans/*.json` with detected phone segments:
  - `start`, `end` (seconds)
  - `start_index`, `end_index` (word indices)
  - `text`, `confidence`, `normalized_phone`

## Run

```powershell
python .\modules\phone\detect_phone_spans_llm.py
```

## LLM mode

Set env vars to enable LLM:
- `LLM_BASE_URL` (default `http://127.0.0.1:11434`)
- `LLM_API_KEY`
- `LLM_MODEL` (default `qwen2.5:7b-instruct`)
- `OLLAMA_CLI_PATH` (optional path to local `ollama` executable)

If LLM is unavailable, script falls back to heuristic digit-sequence detection.
