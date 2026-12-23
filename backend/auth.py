import base64
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from typing import Mapping, Optional

from config import Config

logger = logging.getLogger("sac_assistant.auth")


class AuthError(Exception):
    """Raised when a valid SAC authorization token cannot be obtained."""

    def __init__(self, message: str, status_code: int = 401):
        super().__init__(message)
        self.status_code = status_code


def resolve_sac_access_token(
    config: Config, request_headers: Optional[Mapping[str, str]] = None
) -> str:
    """
    Resolve an SAC Bearer token in memory without persisting it or logging it.

    Supported SAC_AUTH_MODE values:
      - "unconfigured" (default): fails closed with a clear setup message.
      - "delegated_token": expects a per-user delegated token in X-SAC-User-Token
        (3-legged OAuth / SAML 2.0 Bearer issued outside the widget JS secrets).
      - "client_credentials_dev": 2-legged OAuth strictly for isolated single-user
        dev/POC testing. Does NOT represent individual logged-in employees.
    """
    if not config.sac_base_url:
        raise AuthError(
            "SAC_BASE_URL is not configured yet in backend/.env. "
            "No live SAC call was executed.",
            status_code=503,
        )

    mode = config.sac_auth_mode

    if mode == "delegated_token":
        if not request_headers:
            raise AuthError(
                "Missing delegated user token for SAC access.",
                status_code=401,
            )
        token = request_headers.get("X-SAC-User-Token", "").strip()
        if token.lower().startswith("bearer "):
            token = token[7:].strip()
        if not token:
            raise AuthError(
                "Missing delegated user token (X-SAC-User-Token). Please sign in to SAC.",
                status_code=401,
            )
        return token

    if mode == "client_credentials_dev":
        if not (config.sac_token_url and config.sac_client_id and config.sac_client_secret):
            raise AuthError(
                "SAC OAuth client credentials are incomplete in backend/.env.",
                status_code=503,
            )
        if not config.sac_token_url.lower().startswith("https://"):
            raise AuthError("SAC_TOKEN_URL must use HTTPS.", status_code=503)

        logger.warning(
            "Using client_credentials_dev (2-legged technical account). "
            "This mode does NOT enforce individual employee permissions."
        )
        return _fetch_client_credentials_token(config)

    raise AuthError(
        "SAC authentication is not configured yet (SAC_AUTH_MODE=unconfigured). "
        "Confirm delegated OAuth or dev POC mode with your SAC administrator.",
        status_code=503,
    )


def _fetch_client_credentials_token(config: Config) -> str:
    """Exchange OAuth client credentials for a short-lived token held only for one request."""
    basic = base64.b64encode(
        f"{config.sac_client_id}:{config.sac_client_secret}".encode("utf-8")
    ).decode("ascii")
    body = urllib.parse.urlencode({"grant_type": "client_credentials"}).encode("utf-8")
    req = urllib.request.Request(
        config.sac_token_url,
        data=body,
        headers={
            "Authorization": f"Basic {basic}",
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=config.request_timeout_sec) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        logger.error("SAC token request failed with HTTP %s", err.code)
        raise AuthError(
            f"SAC authentication failed (HTTP {err.code}). Verify OAuth client settings.",
            status_code=401,
        ) from err
    except Exception as err:
        logger.error("SAC token request error: %s", type(err).__name__)
        raise AuthError(
            "Could not reach the SAC OAuth token endpoint.", status_code=502
        ) from err

    token = str(data.get("access_token", "")).strip()
    if not token:
        raise AuthError("SAC OAuth response did not include an access token.", status_code=502)
    return token
