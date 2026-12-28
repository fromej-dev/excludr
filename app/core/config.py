from functools import lru_cache
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Excludr"
    database_url: str = "sqlite:///database.db"
    api_prefix: str = "/api/v1"
    secret_key: str
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 30

    # Sign-in codes. Requests are limited per client IP (in-memory sliding window; keep
    # it roomy, a whole university can share one address) and per email address.
    login_rate_limit_attempts: int = 30
    login_rate_limit_window_seconds: int = 300
    email_code_expire_minutes: int = 10
    email_code_max_attempts: int = 5
    email_codes_per_hour: int = 5
    email_codes_per_day: int = 20

    # Email through Resend. Nobody can sign in without RESEND_API_KEY, or in
    # development EMAIL_DEV_OUTBOX: a file that emails are written to instead.
    resend_api_key: Optional[str] = None
    # The domain must be verified in Resend
    email_from: str = "Excludr <noreply@excludr.nl>"
    email_dev_outbox: Optional[str] = None

    # CORS: browser origins allowed to call the API
    cors_origins: list[str] = ["http://localhost:5173"]

    # Maximum accepted size for uploaded files (RIS, PubMed, PDF), in megabytes
    max_upload_mb: int = 50
    google_api_key: Optional[str] = None

    upload_directory: str = "/tmp/ris_uploads"
    pdf_storage_path: str = "/tmp/pdfs"

    # Built frontend (vite `dist/`) to serve from the API; unset in development
    frontend_dist_path: Optional[str] = None

    model_config = SettingsConfigDict(env_file=".env")

    # Prefect settings
    prefect_api_url: str = "http://localhost:4200/api"

    # AI/LLM settings
    anthropic_api_key: Optional[str] = None
    default_llm_model: str = "claude-sonnet-5-5"
    screening_confidence_threshold: float = 0.7
    # Max characters of full text sent to the screening model (longer text is truncated)
    screening_max_fulltext_chars: int = 150_000
    # USD per million tokens by model name, for the AI cost estimates, e.g.
    # AI_MODEL_PRICES='{"claude-sonnet-5-5": {"input": 3, "output": 15,
    # "cache_read": 0.3, "cache_write": 3.75}}'. Models not listed are priced from
    # pydantic-ai's built-in price table; missing cache prices use the input price.
    ai_model_prices: dict[str, dict[str, float]] = {}

    # Billing: review passes paid through Stripe Checkout. Off = no limits
    # (development, self-hosting). Use Stripe test-mode keys until going live.
    billing_enabled: bool = False
    stripe_secret_key: Optional[str] = None
    stripe_webhook_secret: Optional[str] = None
    # Needs Stripe Tax set up in the Stripe dashboard first
    stripe_automatic_tax: bool = False
    # Public URL of the app, for links in emails and Stripe's return after payment
    public_app_url: str = "http://localhost:5173"

    # Unpaywall settings for full-text retrieval
    unpaywall_email: Optional[str] = None
    # Start full-text retrieval as soon as an article starts waiting for its full text
    fulltext_auto_retrieval: bool = True
    # Retrain the title/abstract relevance ranking after human decisions (prioritized screening)
    ranking_auto_retrain: bool = True

    # PubMed E-utilities settings
    pubmed_email: Optional[str] = None  # Required by NCBI for API usage
    pubmed_api_key: Optional[str] = None  # Optional, for higher rate limits


@lru_cache
def get_settings() -> Settings:
    return Settings()
