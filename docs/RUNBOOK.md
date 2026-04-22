# Runbook: AudioAnon

## 1) Установка

```powershell
python -m pip install -r requirements.txt
```

## 2) Подготовка модели GigaAM

```powershell
python .\scripts\download_gigaam_model.py
```

Если нужен нестандартный путь к кэшу:

```powershell
$env:AUDIOANON_MODEL_CACHE = "D:\models-cache\audioanon"
```

## 3) Запуск сервисов

ASR API (`server.py`, порт `8080`):

```powershell
python -m uvicorn server:app --host 127.0.0.1 --port 8080
```

Voice tint API (`app/main.py`, порт `8000`):

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## 4) Проверка ASR

```powershell
curl.exe http://127.0.0.1:8080/health
```

## 5) Транскрибация URL

```powershell
curl.exe -X POST "http://127.0.0.1:8080/vad_and_transcribe" ^
  -H "Content-Type: application/json" ^
  -d "{\"s3_url\":\"https://storage.yandexcloud.net/<url-to-audio>\",\"asr_model\":\"gigaam-v3:e2e_rnnt\"}"
```

## 6) Пакетный прогон

Изменение голоса:

```powershell
python .\scripts\batch_voice_tint.py --server-url http://127.0.0.1:8000
```

Транскрибация:

```powershell
python .\scripts\batch_transcribe_file.py --server-url http://127.0.0.1:8080 --asr-model gigaam-v3:e2e_rnnt
```

Выделение телефонов:

```powershell
python .\modules\phone\detect_phone_spans_llm.py
```

Выделение ФИО:

```powershell
python .\modules\fio\detect_fio_spans_llm.py
```
