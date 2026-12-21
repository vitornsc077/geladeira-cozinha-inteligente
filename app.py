import os
import secrets

from flask import Flask, abort, current_app, flash, jsonify, redirect, request, session, url_for
from flask_login import LoginManager
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.middleware.proxy_fix import ProxyFix

from config import Config, DEFAULT_SECRET_KEY
from models import User, db
from routes.auth import auth_bp
from routes.cozinha import cozinha_bp
from utils.network import obter_ip_local

CSRF_PROTECTED_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _obter_csrf_token() -> str:
    """Gera (se necessário) e retorna o token CSRF armazenado na sessão."""
    token = session.get("_csrf_token")
    if not isinstance(token, str) or len(token) < 32:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token

login_manager = LoginManager()
login_manager.login_view = "auth.inicio"
login_manager.login_message = "Faça login ou crie sua conta para acessar o sistema."
login_manager.login_message_category = "info"
# "basic" evita deslogar no mobile (4G/5G e proxy da Vercel onde o IP varia entre requisições)
login_manager.session_protection = "basic"


@login_manager.user_loader
def load_user(user_id: str) -> User | None:
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return None

    usuario = db.session.get(User, uid)
    if usuario is not None:
        return usuario

    # Em ambiente serverless efêmero (SQLite em /tmp na Vercel sem banco externo),
    # reidrata o usuário a partir do cookie de sessão assinado com SECRET_KEY
    # caso a requisição caia em outra instância serverless.
    if current_app.config.get("USING_EPHEMERAL_SQLITE"):
        snap = session.get("user_snapshot")
        if isinstance(snap, dict) and snap.get("id") == uid and snap.get("email"):
            existente = User.query.filter_by(email=snap["email"]).first()
            if existente is not None:
                return existente
            reidratado = User(
                id=uid,
                nome=str(snap.get("nome", "Usuário")),
                email=str(snap["email"]),
                senha_hash="!rehydrated",
            )
            db.session.add(reidratado)
            db.session.commit()
            return reidratado

    return None


def create_app(config_class: type[Config] = Config) -> Flask:
    """Application Factory do sistema Geladeira & Cozinha Inteligente."""
    app = Flask(__name__)
    app.config.from_object(config_class)

    if (
        not app.config.get("TESTING")
        and app.config.get("SECRET_KEY") == DEFAULT_SECRET_KEY
    ):
        if app.config.get("IS_VERCEL"):
            app.logger.error(
                "ALERTA DE SEGURANÇA: SECRET_KEY padrão em uso em produção! "
                "Configure a variável de ambiente SECRET_KEY imediatamente."
            )
        else:
            app.logger.warning(
                "SECRET_KEY padrão em uso. Defina uma SECRET_KEY forte no arquivo .env antes de publicar."
            )

    # Respeita cabeçalhos X-Forwarded-For / X-Forwarded-Proto do proxy reverso (Vercel / ngrok)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

    db.init_app(app)
    login_manager.init_app(app)

    app.jinja_env.globals["csrf_token"] = _obter_csrf_token

    @app.before_request
    def _proteger_csrf():
        if not app.config.get("CSRF_ENABLED", True):
            return None
        if request.method not in CSRF_PROTECTED_METHODS:
            return None

        token_sessao = session.get("_csrf_token")
        token_enviado = (
            request.headers.get("X-CSRF-Token")
            or request.form.get("csrf_token")
            or ""
        )
        if (
            not isinstance(token_sessao, str)
            or not token_sessao
            or not isinstance(token_enviado, str)
            or not secrets.compare_digest(token_sessao, token_enviado)
        ):
            if request.path.startswith("/api/") or request.is_json:
                return (
                    jsonify(
                        {
                            "ok": False,
                            "erro": "Token CSRF inválido ou ausente. Recarregue a página e tente novamente.",
                        }
                    ),
                    403,
                )
            abort(403)
        return None

    @app.after_request
    def _adicionar_headers_seguranca(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "geolocation=(), microphone=(), camera=(self)"
        )
        if request.is_secure:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response

    app.register_blueprint(auth_bp)
    app.register_blueprint(cozinha_bp)

    @app.errorhandler(RequestEntityTooLarge)
    def handle_file_too_large(_error):
        flash(
            "A foto enviada é muito grande (máximo 15 MB). Tente tirar outra foto ou escolher uma imagem menor.",
            "erro",
        )
        return redirect(url_for("cozinha.identificar"))

    with app.app_context():
        db.create_all()

    return app


app = create_app()


if __name__ == "__main__":
    host = "0.0.0.0"
    port = 5000
    ip_local = obter_ip_local()

    print("\n" + "=" * 64)
    print("  GELADEIRA & COZINHA INTELIGENTE — SERVIDOR INICIADO")
    print("=" * 64)
    print(f"  Computador (local):  http://127.0.0.1:{port}")
    print(f"  Celular (Wi-Fi):     http://{ip_local}:{port}")
    print("-" * 64)
    print("  Conecte seu celular na mesma rede Wi-Fi e abra o link acima.")
    print("  Para acesso externo via HTTPS, veja as instruções de ngrok no README.md.")
    print("=" * 64 + "\n")

    app.run(host=host, port=port, debug=os.getenv("FLASK_DEBUG") == "1")
