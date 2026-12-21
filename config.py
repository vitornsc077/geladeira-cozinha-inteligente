import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


class Config:
    """Configurações principais da aplicação Flask."""

    SECRET_KEY = os.getenv("SECRET_KEY", "chave-dev-geladeira-cozinha-trocar-em-producao")

    # Banco de dados SQLite (usa /tmp na Vercel, onde o diretório do projeto é read-only)
    IS_VERCEL = bool(os.getenv("VERCEL"))
    if IS_VERCEL:
        INSTANCE_DIR = Path("/tmp")
    else:
        INSTANCE_DIR = BASE_DIR / "instance"
        INSTANCE_DIR.mkdir(parents=True, exist_ok=True)

    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{(INSTANCE_DIR / 'geladeira_cozinha.db').as_posix()}",
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Limite de upload (15 MB para fotos em alta resolução de celulares)
    MAX_CONTENT_LENGTH = 15 * 1024 * 1024
    ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "bmp", "gif"}

    # Configurações do Google Gemini
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()

    # Cookies de sessão seguros para acesso em rede local e HTTPS
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_HTTPONLY = True


class TestConfig(Config):
    """Configurações isoladas para execução de testes automatizados."""

    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SECRET_KEY = "test-secret-key"
    GEMINI_API_KEY = "test-api-key"
