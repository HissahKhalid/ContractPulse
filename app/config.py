import os
from dataclasses import dataclass
from dotenv import load_dotenv
load_dotenv()

@dataclass
class Settings:
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./contractpulse.db")
    llm_base_url: str = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    llm_api_key: str = os.getenv("LLM_API_KEY", "")
    llm_model: str = os.getenv("LLM_MODEL", "")
    model_timeout: float = float(os.getenv("MODEL_TIMEOUT_SECONDS", "12"))
    run_deadline: float = float(os.getenv("RUN_DEADLINE_SECONDS", "60"))
    max_calls: int = int(os.getenv("MAX_MODEL_CALLS", "4"))
    max_candidates: int = int(os.getenv("MAX_CANDIDATES", "3"))
    max_concurrent: int = int(os.getenv("MAX_CONCURRENT_RUNS", "2"))
    max_runs_hour: int = int(os.getenv("MAX_RUNS_PER_SESSION_PER_HOUR", "5"))
    max_daily_calls: int = int(os.getenv("MAX_DAILY_MODEL_CALLS", "200"))
    secure_cookie: bool = os.getenv("APP_ENV", "development") == "production"
    @property
    def configured(self):
        return bool(self.llm_api_key and self.llm_model)
