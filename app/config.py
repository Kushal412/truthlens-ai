import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


class Config:
    SECRET_KEY = os.getenv("FLASK_SECRET_KEY", "dev-only-change-this-secret")
    DATABASE_PATH = os.getenv("DATABASE_PATH", str(BASE_DIR / "instance" / "truthlens.db"))
    GOOGLE_FACTCHECK_API_KEY = os.getenv("GOOGLE_FACTCHECK_API_KEY", "")
    NEWSAPI_KEY = os.getenv("NEWSAPI_KEY", "")
    GOOGLE_TRANSLATE_API_KEY = os.getenv("GOOGLE_TRANSLATE_API_KEY", "")
    ENABLE_NLI = os.getenv("ENABLE_NLI", "false").lower() == "true"
    NLI_MODEL_NAME = os.getenv("NLI_MODEL_NAME", "cross-encoder/nli-deberta-v3-base")
    ML_MODEL_PATH = os.getenv("ML_MODEL_PATH", str(BASE_DIR / "models" / "fake_news_pipeline.joblib"))
    REQUEST_TIMEOUT = float(os.getenv("REQUEST_TIMEOUT", "12"))
    MAX_ARTICLES_TO_ANALYZE = int(os.getenv("MAX_ARTICLES_TO_ANALYZE", "4"))
    MAX_HEADLINES = int(os.getenv("MAX_HEADLINES", "24"))
    TESSERACT_CMD = os.getenv("TESSERACT_CMD", "")
    TESSERACT_KANNADA_ENABLED = os.getenv("TESSERACT_KANNADA_ENABLED", "true").lower() == "true"
    MAX_CONTENT_LENGTH = 8 * 1024 * 1024  # 8 MB upload limit
