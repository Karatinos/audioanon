# PROJECT_LOG

## 2026-03-08
- Обнаружены наработки в `C:\audioanon-gigaam` с готовым `server.py` и `GigaAM`.
- Проверено GPU-окружение: GTX 1070 доступна из `torch` (`cuda=True`).
- Проверена модель `v3_e2e_rnnt`: загрузка падала на checksum.
- Найдена причина: нестабильное скачивание checkpoint (частичный `.ckpt`), плюс риск из-за не-ASCII домашнего пути.
- В `server.py` добавлен `download_root=C:\audioanon-gigaam\models-cache` и явный выбор устройства (`cuda/cpu`).
- В `server.py` добавлена выдача `word_timestamps` для последующего вырезания PII.
- Добавлен скрипт `scripts/download_gigaam_model.py` с докачкой, ретраями и проверкой MD5.
- Подготовлен `RUNBOOK.md` с пошаговым запуском и curl-примером под проект деидентификации.
- Выявлена и подтверждена причина ошибки запуска voice-сервера: в проекте нет модуля `app.main`, корректный модуль ASR-сервера - `server:app`.
- В `server.py` добавлен endpoint `POST /transcribe_file` для локальной загрузки `.wav/.mp3` без `s3_url`.
- Добавлен скрипт `scripts/batch_transcribe_file.py` для пакетной транскрибации аудио в JSON (с `word_timestamps`) в отдельную папку.

## Статус
- API-код готов к запуску.
- Требуется завершить успешную докачку checkpoint до валидного MD5 (может занять время из-за канала).
