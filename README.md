# AudioAnon

Локальный пайплайн для деидентификации аудио:
- изменение тембра голоса (voice tint),
- ASR-транскрибация с таймкодами слов,
- поиск PII-спанов (телефон, ФИО) в расшифровке.

## Что внутри

- `app/main.py` - FastAPI-сервис для изменения голоса (`POST /process`, порт `8000`).
- `server.py` - FastAPI ASR-сервис на GigaAM (`/health`, `/vad_and_transcribe`, `/transcribe_file`, порт `8080`).
- `scripts/` - пакетная обработка аудио и загрузка модели.
- `modules/phone`, `modules/fio` - извлечение PII-спанов из транскриптов.
- `docs/` - рабочие заметки (`RUNBOOK.md`, `PROJECT_LOG.md`).
- `legacy/` - старые версии и исторические артефакты.

## Быстрый старт

1. Создать и активировать виртуальное окружение.
2. Установить зависимости:

```powershell
python -m pip install -r requirements.txt
```

3. (Опционально) скачать checkpoint GigaAM:

```powershell
python .\scripts\download_gigaam_model.py
```

## Запуск сервисов

Voice tint API:

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

ASR API:

```powershell
python -m uvicorn server:app --host 127.0.0.1 --port 8080
```

Проверка ASR health:

```powershell
curl.exe http://127.0.0.1:8080/health
```

## Пакетная обработка

Пакетное изменение голоса:

```powershell
python .\scripts\batch_voice_tint.py --server-url http://127.0.0.1:8000
```

Пакетная транскрибация:

```powershell
python .\scripts\batch_transcribe_file.py --server-url http://127.0.0.1:8080
```

Поиск телефонных спанов:

```powershell
python .\modules\phone\detect_phone_spans_llm.py
```

Поиск ФИО-спанов:

```powershell
python .\modules\fio\detect_fio_spans_llm.py
```

## Переменные окружения

- `AUDIOANON_MODEL_CACHE` - путь к кэшу модели GigaAM (по умолчанию `./models-cache`).
- `OLLAMA_CLI_PATH` - путь до `ollama` CLI (если используете локальную LLM через CLI).
- `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` - параметры LLM API для модулей `phone` и `fio`.

## GitHub-подготовка

В `.gitignore` уже исключены:
- большие локальные данные (`data/**`),
- кэш модели (`models-cache/`),
- временные и служебные файлы Python/IDE.

Перед первым пушем проверьте, что в индекс не попали реальные аудиоданные или приватные артефакты.
