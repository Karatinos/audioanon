# FIO Module

Purpose: detect person names (FIO) in transcripts and map them to time spans.

Input:
- `data/transcripts/*.json` with `result.word_timestamps`.

Output:
- `data/fio_spans/*.json` with redaction intervals.

Run:

```powershell
python .\modules\fio\detect_fio_spans_llm.py
```
