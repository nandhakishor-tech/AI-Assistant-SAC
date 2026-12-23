import logging
import time
import uuid

from flask import Blueprint, current_app, jsonify, request

from auth import AuthError, resolve_sac_access_token
from gemini_client import GeminiError, detect_intent_or_reply
from sac_client import SACClient, SACClientError
from tools import execute_read_only_tool
from validator import ValidationError, validate_tool_params

logger = logging.getLogger("sac_assistant.routes")


def create_blueprint() -> Blueprint:
    bp = Blueprint("chat_api", __name__)

    @bp.get("/")
    def health():
        cfg = current_app.config["APP_CONFIG"]
        return jsonify(
            {
                "status": "ok",
                "llm_mode": "gemini" if cfg.gemini_api_key else "unconfigured",
                "sac_auth_mode": cfg.sac_auth_mode,
                "sac_configured": cfg.sac_configured,
                "read_only": True,
                "sac_data_sent_to_gemini": False,
            }
        )

    @bp.post("/chat")
    def chat():
        cfg = current_app.config["APP_CONFIG"]
        request_id = uuid.uuid4().hex[:8]
        start = time.perf_counter()

        body = request.get_json(silent=True) or {}
        message = str(body.get("message", "")).strip()
        if not message:
            return jsonify({"error": "Message cannot be empty."}), 400

        logger.info("request_id=%s event=chat_received msg_len=%d", request_id, len(message))

        # 1. Single-pass Gemini call: intent identification or plain non-SAC answer.
        #    NO SAC data or metadata is ever sent to Gemini.
        try:
            intent = detect_intent_or_reply(cfg, message)
        except GeminiError as err:
            logger.error(
                "request_id=%s event=gemini_error status=%d duration_ms=%.1f",
                request_id,
                err.status_code,
                (time.perf_counter() - start) * 1000,
            )
            return jsonify({"error": str(err)}), err.status_code

        if intent["type"] == "text":
            logger.info(
                "request_id=%s event=text_reply status=200 duration_ms=%.1f",
                request_id,
                (time.perf_counter() - start) * 1000,
            )
            return jsonify({"reply": intent["reply"]})

        # 2. Independent Flask security validation (allowlist + strict parameter checks)
        tool_name = intent["name"]
        try:
            validated_params = validate_tool_params(
                tool_name, intent.get("args"), max_rows=cfg.sac_max_rows
            )
        except ValidationError as err:
            logger.warning(
                "request_id=%s event=validation_rejected tool=%s status=400",
                request_id,
                tool_name,
            )
            return jsonify({"error": f"Request rejected by security validator: {err}"}), 400

        # 3. Resolve authorized SAC token (fails closed if unconfigured or unauthorized)
        try:
            token = resolve_sac_access_token(cfg, request.headers)
        except AuthError as err:
            logger.warning(
                "request_id=%s event=sac_auth_blocked tool=%s auth_mode=%s status=%d",
                request_id,
                tool_name,
                cfg.sac_auth_mode,
                err.status_code,
            )
            return jsonify({"error": str(err)}), err.status_code

        # 4. Execute live read-only SAC DES operation in RAM only & format deterministically
        try:
            client = SACClient(cfg, token)
            reply, row_count = execute_read_only_tool(tool_name, client, validated_params)
        except SACClientError as err:
            logger.warning(
                "request_id=%s event=sac_error tool=%s status=%d upstream_status=%s duration_ms=%.1f",
                request_id,
                tool_name,
                err.status_code,
                err.upstream_status,
                (time.perf_counter() - start) * 1000,
            )
            return jsonify({"error": str(err)}), err.status_code
        except Exception as err:
            logger.error(
                "request_id=%s event=unexpected_error tool=%s error_type=%s duration_ms=%.1f",
                request_id,
                tool_name,
                type(err).__name__,
                (time.perf_counter() - start) * 1000,
            )
            return jsonify({"error": "Unexpected backend error while processing SAC request."}), 500
        finally:
            # Drop reference to token explicitly; raw SAC payloads go out of scope immediately
            token = ""

        # Metadata-only audit log — zero SAC payload or sensitive user data
        logger.info(
            "request_id=%s event=sac_tool_ok tool=%s row_count=%d status=200 duration_ms=%.1f",
            request_id,
            tool_name,
            row_count,
            (time.perf_counter() - start) * 1000,
        )
        return jsonify({"reply": reply})

    return bp
