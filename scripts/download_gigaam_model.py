import hashlib
import os
import time
from pathlib import Path

import requests
from tqdm import tqdm
from requests.exceptions import ChunkedEncodingError, ConnectionError, ReadTimeout

MODEL_NAME = "v3_e2e_rnnt"
BASE_URL = "https://cdn.chatwm.opensmodel.sberdevices.ru/GigaAM"
EXPECTED_MD5 = "2730de7545ac43ad256485a462b0a27a"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
CACHE_DIR = Path(os.getenv("AUDIOANON_MODEL_CACHE", str(PROJECT_ROOT / "models-cache")))
MAX_RETRIES = 20
CHUNK_SIZE = 1024 * 1024


def md5_file(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(CHUNK_SIZE), b""):
            h.update(chunk)
    return h.hexdigest()


def download_with_resume(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    temp = dest.with_suffix(dest.suffix + ".part")

    for attempt in range(1, MAX_RETRIES + 1):
        offset = temp.stat().st_size if temp.exists() else 0
        headers = {"Range": f"bytes={offset}-"} if offset > 0 else {}

        print(f"[try {attempt}/{MAX_RETRIES}] offset={offset}")
        try:
            with requests.get(url, stream=True, timeout=(10, 120), headers=headers) as r:
                r.raise_for_status()
                mode = "ab" if offset > 0 and r.status_code == 206 else "wb"
                if mode == "wb" and temp.exists():
                    temp.unlink()

                content_len = int(r.headers.get("Content-Length", "0"))
                if r.status_code == 206:
                    total = offset + content_len
                    initial = offset
                else:
                    total = content_len if content_len > 0 else None
                    initial = 0

                with temp.open(mode) as f:
                    with tqdm(
                        total=total,
                        initial=initial,
                        unit="B",
                        unit_scale=True,
                        unit_divisor=1024,
                        desc="download",
                        ncols=100,
                    ) as pbar:
                        for chunk in r.iter_content(chunk_size=CHUNK_SIZE):
                            if chunk:
                                f.write(chunk)
                                pbar.update(len(chunk))
        except (ChunkedEncodingError, ConnectionError, ReadTimeout) as e:
            print(f"network error: {type(e).__name__}; will resume")
            time.sleep(2)
            continue

        temp.replace(dest)
        file_hash = md5_file(dest)
        print(f"md5={file_hash}")
        if file_hash == EXPECTED_MD5:
            print("checkpoint downloaded and verified")
            return

        print("checksum mismatch; redownloading from scratch")
        dest.unlink(missing_ok=True)
        temp.unlink(missing_ok=True)
        time.sleep(2)

    raise RuntimeError("failed to download valid checkpoint after retries")


def download_tokenizer_if_needed() -> None:
    tokenizer_path = CACHE_DIR / f"{MODEL_NAME}_tokenizer.model"
    if tokenizer_path.exists() and tokenizer_path.stat().st_size > 0:
        return

    url = f"{BASE_URL}/{MODEL_NAME}_tokenizer.model"
    print(f"downloading tokenizer: {url}")
    r = requests.get(url, timeout=120)
    r.raise_for_status()
    tokenizer_path.parent.mkdir(parents=True, exist_ok=True)
    tokenizer_path.write_bytes(r.content)


def main() -> None:
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    ckpt_url = f"{BASE_URL}/{MODEL_NAME}.ckpt"
    ckpt_path = CACHE_DIR / f"{MODEL_NAME}.ckpt"

    print(f"target: {ckpt_path}")
    if ckpt_path.exists() and md5_file(ckpt_path) == EXPECTED_MD5:
        print("checkpoint already valid")
    else:
        download_with_resume(ckpt_url, ckpt_path)

    download_tokenizer_if_needed()
    print("done")


if __name__ == "__main__":
    main()
