from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuration read from environment variables (or from .env locally)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_database_url: str
    datos_database_url: str
    # "local": rules, no AI (works without internet or keys). "gemini": the Gemini API.
    # "ollama": an LLM running locally with Ollama (no key or quota).
    modelo_lenguaje: Literal["local", "gemini", "ollama"] = "local"
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5-coder:7b"
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.5-flash"
    limite_filas: int = 500
    timeout_consulta_ms: int = 5000
    cors_origenes: list[str] = ["http://localhost:5173"]
