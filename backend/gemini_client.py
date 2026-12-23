import json
import urllib.error
import urllib.request
from typing import Any, Dict

from config import Config
from tools import TOOL_DECLARATIONS

INTENT_SYSTEM_INSTRUCTION = (
    "You are an intent router for an SAP Analytics Cloud (SAC) AI Assistant. "
    "When the user asks about live SAC models, model metadata, dimensions, dimension properties, "
    "dimension member properties (such as product PR001 in Sales Model), or analytical FactData, "
    "call the single most appropriate approved read-only tool with the extracted parameters. "
    "For general questions unrelated to live SAC tenant data, answer concisely in plain text. "
    "Never invent URLs, HTTP methods, credentials, or SAC data values."
)


class GeminiError(Exception):
    """Raised when the Gemini intent request fails."""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def detect_intent_or_reply(config: Config, user_message: str) -> Dict[str, Any]:
    """
    Single-pass call to Google Gemini.

    STRICT DATA ISOLATION:
    - Sends ONLY the user's question + static approved read-only tool declarations.
    - NEVER receives SAC API responses, $metadata, member properties, or business values.
    - Returns either:
        {"type": "tool_call", "name": "<tool>", "args": {...}}
        or
        {"type": "text", "reply": "<plain text answer>"}
    """
    if not config.gemini_api_key:
        return {
            "type": "text",
            "reply": (
                f'Backend received your message: "{user_message}"\n\n'
                "GEMINI_API_KEY is not configured in backend/.env."
            ),
        }

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{config.gemini_model}:generateContent?key={config.gemini_api_key}"
    )

    system_text = f"{config.system_prompt}\n\n{INTENT_SYSTEM_INSTRUCTION}".strip()
    payload = {
        "system_instruction": {"parts": [{"text": system_text}]},
        "contents": [{"role": "user", "parts": [{"text": user_message}]}],
        "tools": [{"function_declarations": TOOL_DECLARATIONS}],
        "tool_config": {"function_calling_config": {"mode": "AUTO"}},
    }

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=config.request_timeout_sec) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        detail = err.read().decode("utf-8", errors="ignore")
        try:
            err_json = json.loads(detail)
            api_msg = (
                err_json.get("error", {}).get("message")
                if isinstance(err_json.get("error"), dict)
                else err_json.get("error")
            )
        except Exception:
            api_msg = None
        msg = (
            f"LLM API returned HTTP {err.code}: {api_msg}"
            if api_msg
            else f"LLM API returned HTTP {err.code}."
        )
        raise GeminiError(msg, status_code=502) from err
    except Exception as err:
        raise GeminiError(f"Could not reach Gemini API: {type(err).__name__}", status_code=502) from err

    candidates = data.get("candidates", [])
    if not candidates:
        raise GeminiError("Gemini returned no candidates.", status_code=502)

    parts = candidates[0].get("content", {}).get("parts", [])

    # Prefer structured functionCall intent if present (no second call back to Gemini!)
    for part in parts:
        fc = part.get("functionCall")
        if isinstance(fc, dict) and fc.get("name"):
            return {
                "type": "tool_call",
                "name": str(fc["name"]),
                "args": fc.get("args") if isinstance(fc.get("args"), dict) else {},
            }

    # Otherwise return plain text response
    text_chunks = [str(part.get("text", "")).strip() for part in parts if part.get("text")]
    reply = "\n".join(chunk for chunk in text_chunks if chunk).strip()
    if not reply:
        raise GeminiError("Gemini returned an empty response.", status_code=502)

    return {"type": "text", "reply": reply}
