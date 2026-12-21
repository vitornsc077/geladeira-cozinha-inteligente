import os
from datetime import timedelta
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _normalizar_database_url(url: str) -> str:
    """Ajusta URLs Postgres da Vercel/Neon para o dialeto SQLAlchemy."""
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+psycopg://", 1)
    if url.startswith("postgresql://") and "+psycopg" not in url:
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


DEFAULT_SECRET_KEY = "chave-dev-geladeira-cozinha-trocar-em-producao"


class Config:
    """Configurações principais da aplicação Flask."""

    SECRET_KEY = os.getenv("SECRET_KEY", DEFAULT_SECRET_KEY)
    CSRF_ENABLED = True

    # Banco de dados: usa DATABASE_URL / POSTGRES_URL se configurado;
    # caso contrário usa SQLite (/tmp na Vercel, instance/ localmente)
    IS_VERCEL = bool(os.getenv("VERCEL"))
    _env_db_url = (os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or "").strip()
    USING_EPHEMERAL_SQLITE = IS_VERCEL and not _env_db_url

    if _env_db_url:
        SQLALCHEMY_DATABASE_URI = _normalizar_database_url(_env_db_url)
    elif IS_VERCEL:
        INSTANCE_DIR = Path("/tmp")
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{(INSTANCE_DIR / 'geladeira_cozinha.db').as_posix()}"
    else:
        INSTANCE_DIR = BASE_DIR / "instance"
        INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{(INSTANCE_DIR / 'geladeira_cozinha.db').as_posix()}"

    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    # Limite de upload (15 MB para fotos em alta resolução de celulares)
    MAX_CONTENT_LENGTH = 15 * 1024 * 1024
    ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "jfif", "webp", "bmp", "gif"}

    # Configurações do Google Gemini
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()

    # Autenticação em 2 fatores (2FA) por e-mail
    TWO_FACTOR_ENABLED = os.getenv("TWO_FACTOR_ENABLED", "1").strip().lower() not in {
        "0",
        "false",
        "no",
    }
    TWO_FACTOR_EXPIRATION_MINUTES = 10
    TWO_FACTOR_MAX_ATTEMPTS = 5
    TWO_FACTOR_RESEND_COOLDOWN_SECONDS = 30

    # Provedor de e-mail (Resend API ou SMTP)
    RESEND_API_KEY = os.getenv("RESEND_API_KEY", "").strip()
    EMAIL_FROM = os.getenv("EMAIL_FROM", "").strip()
    SMTP_HOST = os.getenv("SMTP_HOST", "").strip()
    SMTP_PORT = int(os.getenv("SMTP_PORT", "587").strip() or "587")
    SMTP_USER = os.getenv("SMTP_USER", "").strip()
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "").strip()

    # Cookies de sessão compatíveis com mobile (iOS Safari / Chrome Android) e HTTPS da Vercel
    PERMANENT_SESSION_LIFETIME = timedelta(days=30)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = IS_VERCEL
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_SECURE = IS_VERCEL
    REMEMBER_COOKIE_DURATION = timedelta(days=30)


class TestConfig(Config):
    """Configurações isoladas para execução de testes automatizados."""

    TESTING = True
    CSRF_ENABLED = False
    TWO_FACTOR_ENABLED = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SECRET_KEY = "test-secret-key"
    GEMINI_API_KEY = "test-api-key"
