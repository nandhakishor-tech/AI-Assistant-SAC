from flask import Flask
from flask_cors import CORS

from config import load_config, setup_logging
from routes import create_blueprint


def create_app() -> Flask:
    cfg = load_config()
    logger = setup_logging(cfg.log_level)

    app = Flask(__name__)
    app.config["APP_CONFIG"] = cfg

    if not cfg.cors_configured:
        logger.warning(
            "ALLOWED_ORIGINS is not set; allowing localhost/file:// origins for local dev. "
            "Set ALLOWED_ORIGINS in backend/.env before deploying to SAC."
        )
    CORS(app, resources={r"/*": {"origins": cfg.allowed_origins}})

    app.register_blueprint(create_blueprint())

    logger.info(
        "Initialized SAC AI Assistant (llm=%s, sac_auth_mode=%s, sac_configured=%s, read_only=True)",
        "gemini" if cfg.gemini_api_key else "unconfigured",
        cfg.sac_auth_mode,
        cfg.sac_configured,
    )
    return app


app = create_app()

if __name__ == "__main__":
    cfg = app.config["APP_CONFIG"]
    app.run(host="0.0.0.0", port=cfg.port, debug=cfg.debug)
