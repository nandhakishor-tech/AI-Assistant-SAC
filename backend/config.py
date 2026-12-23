import logging
import os
from dataclasses import dataclass, field
from typing import List

try:
    from dotenv import load_dotenv

    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except ImportError:
    pass


def setup_logging(level_name: str = "INFO") -> logging.Logger:
    """Configure metadata-only logging (never log tokens, secrets, or SAC payloads)."""
    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    return logging.getLogger("sac_assistant")


def _parse_origins(raw: str) -> List[str]:
    if not raw.strip():
        # Local development fallback (covers file:// chat-widget.html and localhost)
        return ["http://localhost", "http://127.0.0.1", "null"]
    return [item.strip().rstrip("/") for item in raw.split(",") if item.strip()]


@dataclass(frozen=True)
class Config:
    # Server
    port: int = field(default_factory=lambda: int(os.getenv("PORT", "5000")))
    debug: bool = field(
        default_factory=lambda: os.getenv("FLASK_DEBUG", "false").lower() == "true"
    )
    log_level: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO"))
    allowed_origins_raw: str = field(
        default_factory=lambda: os.getenv("ALLOWED_ORIGINS", "")
    )

    # Gemini (intent understanding & general non-SAC questions only)
    gemini_api_key: str = field(
        default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip()
    )
    gemini_model: str = field(
        default_factory=lambda: os.getenv(
            "GEMINI_MODEL", "gemini-flash-lite-latest"
        ).strip()
    )
    system_prompt: str = field(
        default_factory=lambda: os.getenv(
            "SYSTEM_PROMPT",
            "You are a helpful AI assistant inside SAP Analytics Cloud. Give clear, concise answers.",
        ).strip()
    )
    request_timeout_sec: int = field(
        default_factory=lambda: int(os.getenv("REQUEST_TIMEOUT_SEC", "30"))
    )

    # SAC Data Export Service (DES) — read-only live access, zero persistence
    sac_base_url: str = field(
        default_factory=lambda: os.getenv("SAC_BASE_URL", "").strip().rstrip("/")
    )
    sac_namespace: str = field(
        default_factory=lambda: os.getenv("SAC_NAMESPACE", "sac").strip()
    )
    # Supported values: "unconfigured" | "delegated_token" | "client_credentials_dev"
    sac_auth_mode: str = field(
        default_factory=lambda: os.getenv("SAC_AUTH_MODE", "unconfigured").strip().lower()
    )
    sac_token_url: str = field(
        default_factory=lambda: os.getenv("SAC_TOKEN_URL", "").strip()
    )
    sac_client_id: str = field(
        default_factory=lambda: os.getenv("SAC_CLIENT_ID", "").strip()
    )
    sac_client_secret: str = field(
        default_factory=lambda: os.getenv("SAC_CLIENT_SECRET", "").strip()
    )
    sac_max_rows: int = field(
        default_factory=lambda: min(max(int(os.getenv("SAC_MAX_ROWS", "50")), 1), 100)
    )

    @property
    def allowed_origins(self) -> List[str]:
        return _parse_origins(self.allowed_origins_raw)

    @property
    def cors_configured(self) -> bool:
        return bool(self.allowed_origins_raw.strip())

    @property
    def sac_configured(self) -> bool:
        if not self.sac_base_url:
            return False
        if self.sac_auth_mode == "delegated_token":
            return True
        if self.sac_auth_mode == "client_credentials_dev":
            return bool(self.sac_token_url and self.sac_client_id and self.sac_client_secret)
        return False


def load_config() -> Config:
    return Config()
