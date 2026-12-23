"""Environment configuration for the DPP Platform API."""

import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[2]
PLATFORM_DIR = BACKEND_DIR.parent

load_dotenv(BACKEND_DIR / ".env")
load_dotenv(PLATFORM_DIR / ".env")

S3_FLAT_FILES_BUCKET = (
    os.getenv("S3_FLAT_FILES_BUCKET")
    or os.getenv("AWS_S3_BUCKET")
    or "dpp-flat-files"
).strip() or "dpp-flat-files"
S3_FLAT_FILES_PREFIX = os.getenv("S3_FLAT_FILES_PREFIX", "").strip("/")
AWS_REGION = os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION")

CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "DPP_API_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if origin.strip()
]
