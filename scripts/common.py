"""
Shared helpers for the download scripts (paths, a polite HTTP session, logging).

Every script imports this file, so keep it in the same folder as the scripts.
"""

from pathlib import Path
import time

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# Project root = the folder that contains "scripts" and "data"
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RAW = DATA / "raw"
RAW.mkdir(parents=True, exist_ok=True)

# Wikimedia and other public APIs ask for an identifying User-Agent
USER_AGENT = "UK-TakePrivate-Screener/1.0 (UCL student research project; non-commercial)"


def make_session() -> requests.Session:
    """HTTP session that retries temporary failures (timeouts, 429, 5xx) with back-off."""
    s = requests.Session()
    retry = Retry(
        total=5,
        backoff_factor=2,                      # waits 2, 4, 8, 16 s between retries
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET", "POST"],
        respect_retry_after_header=True,
    )
    s.mount("https://", HTTPAdapter(max_retries=retry))
    s.headers.update({"User-Agent": USER_AGENT})
    return s


def log(msg: str) -> None:
    print(time.strftime("%H:%M:%S"), msg, flush=True)
