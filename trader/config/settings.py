"""
Application settings loaded from environment variables.
In development: reads from .env file.
In production: reads from environment variables (GitHub Actions secrets / Vercel env vars).
"""
import logging
from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # LLM APIs
    anthropic_api_key: str = Field(default="", description="Anthropic API key")
    gemini_api_key: str = Field(default="", description="Google Gemini API key")

    # Local LLM fallback (Ollama)
    # Used automatically when anthropic_api_key / gemini_api_key are not set.
    # ollama_base_url: the HTTP address of your Ollama server.
    #   Local:  http://localhost:11434
    #   Remote: http://<server-ip>:11434
    # ollama_model: any model you have pulled, e.g. "llama3.2:3b", "qwen2.5:7b", "mistral"
    ollama_base_url: str = Field(default="http://localhost:11434", description="Ollama server URL")
    ollama_model: str = Field(default="llama3.2:3b", description="Default Ollama model for local inference")
    # Increase this if your hardware is slow (gemma4 / large models may need 300 s+).
    # connect_timeout is always 5 s (fast fail if server unreachable).
    ollama_read_timeout: int = Field(default=300, description="Ollama inference timeout in seconds")

    # Broker (Phase 2 only)
    kite_api_key: str = Field(default="")
    kite_api_secret: str = Field(default="")
    kite_access_token: str = Field(default="")

    # Reddit
    reddit_client_id: str = Field(default="")
    reddit_client_secret: str = Field(default="")
    reddit_user_agent: str = Field(default="nse-llm-trader/1.0")

    # Database (Supabase / PostgreSQL)
    database_url: str = Field(
        default="postgresql://postgres:postgres@localhost:5432/postgres",
        description="PostgreSQL / Supabase connection URL",
    )

    # Agent model configuration
    # Use prefixes: "google/", "anthropic/", "ollama/" to select backend.
    # Agents automatically fall back to Ollama if the corresponding API key is missing.
    agent_model_news_sentiment: str = Field(
        default="google/gemini-2.5-flash",
        description="Model for Agent 1: News & Sentiment Analyst",
    )
    agent_model_technical: str = Field(
        default="google/gemini-2.5-flash",
        description="Model for Agent 2: Technical Analyst",
    )
    agent_model_fundamentals: str = Field(
        default="google/gemini-2.5-flash",
        description="Model for Agent 3: Fundamentals Analyst",
    )
    agent_model_bull_bear: str = Field(
        default="google/gemini-2.5-flash",
        description="Model for Agent 4: Bull vs Bear Debate",
    )
    agent_model_portfolio_manager: str = Field(
        default="google/gemini-2.5-flash",
        description="Model for Agent 5: Portfolio Manager (primary / self-consistency samples)",
    )
    agent_model_portfolio_manager_escalation: str = Field(
        default="google/gemini-2.5-flash",
        description="Model for Agent 5 escalation when confidence < threshold",
    )

    # App behaviour
    paper_trading_mode: bool = Field(default=True)
    initial_capital_inr: float = Field(default=1_000_000.0)
    max_position_pct: float = Field(default=0.15)
    max_open_positions: int = Field(default=5)
    max_hold_days: int = Field(default=15)
    circuit_breaker_drawdown: float = Field(default=0.10)
    daily_llm_budget_usd: float = Field(default=1.00)

    # Autopilot & Gate rules
    autopilot_enabled: bool = Field(default=True)
    autopilot_max_position_pct: float = Field(default=0.10)
    min_rr: float = Field(default=2.0)
    min_score: float = Field(default=3.5)
    event_window_days: int = Field(default=2)
    event_unknown_policy: Literal["block", "allow"] = Field(default="block")
    weekly_loss_brake: float = Field(default=0.03)
    min_avg_traded_value_cr: float = Field(default=5.0)
    max_research_candidates: int = Field(default=8)
    stop_method: Literal["swing_low_or_atr", "atr_only", "swing_low_only"] = Field(
        default="swing_low_or_atr"
    )

    # Slack alerts
    slack_webhook_url: str = Field(default="")
    slack_alerts_enabled: bool = Field(default=False)
    dashboard_base_url: str = Field(default="http://localhost:3000")

    # Multi-instance isolation
    instance_id: str = Field(default="main")

    # FastAPI / Dashboard Auth
    api_key: str = Field(default="changeme-local-dev")
    environment: Literal["development", "staging", "production"] = Field(
        default="development"
    )

    # Logging
    log_level: str = Field(default="INFO")
    log_file: str = Field(default="logs/trader.log")

    # Dry-run (no DB writes, no fills)
    dry_run: bool = Field(default=False)

    # Full end-to-end mock mode (mock market data, news, events, and LLM responses)
    is_mock: bool = Field(default=False)

    # Optional trade date override (yyyy-mm-dd) for backfill / manual runs
    trade_date: str = Field(default="")

    # Screening mode: legacy (default) | shadow | deterministic
    screen_mode: Literal["legacy", "shadow", "deterministic"] = Field(default="legacy")

    # Full-EQ EOD archive backend: postgres (default) | parquet (rolling GitHub Release asset)
    eod_store_backend: Literal["postgres", "parquet"] = Field(default="postgres")
    eod_archive_local_path: str = Field(default="data/eod_bars.parquet")
    eod_archive_max_sessions: int = Field(default=520)
    eod_archive_repo: str = Field(default="")
    eod_archive_release_tag: str = Field(default="eod-archive")
    eod_archive_asset_name: str = Field(default="eod_bars.parquet")
    eod_archive_token: str = Field(default="")

    # NSE Bhavcopy market-bar store (Option A)
    bhavcopy_enabled: bool = Field(default=True)
    bhavcopy_lookback_days: int = Field(default=300)
    bhavcopy_poll_attempts: int = Field(default=1)
    bhavcopy_poll_interval_seconds: float = Field(default=0.0)

    # Schema retry behaviour
    agent_schema_retry_enabled: bool = Field(default=True)

    # Weekly review optional LLM narrative (strictly off by default)
    weekly_review_llm_narrative: bool = Field(default=False)
    weekly_review_narrative_model: str = Field(default="google/gemini-2.5-flash")

    @field_validator(
        "agent_model_news_sentiment",
        "agent_model_technical",
        "agent_model_fundamentals",
        "agent_model_bull_bear",
        "agent_model_portfolio_manager",
        "agent_model_portfolio_manager_escalation",
        mode="before",
    )
    @classmethod
    def empty_model_uses_default(cls, v: object, info) -> object:
        # Unset GitHub Actions secrets pass empty string ""; keep class default instead of falling back to Ollama.
        if isinstance(v, str) and not v.strip():
            return cls.model_fields[info.field_name].default
        return v

    @field_validator("paper_trading_mode")
    @classmethod
    def paper_mode_must_be_true_in_phase1(cls, v: bool) -> bool:
        # Enforcement is done at runtime in daily_run.py; here we just pass through.
        return v

    @property
    def max_position_value_inr(self) -> float:
        return self.initial_capital_inr * self.max_position_pct


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()

