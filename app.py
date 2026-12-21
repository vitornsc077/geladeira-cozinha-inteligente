from flask import Flask, flash, redirect, url_for
from flask_login import LoginManager
from werkzeug.exceptions import RequestEntityTooLarge

from config import Config
from models import User, db
from routes.auth import auth_bp
from routes.cozinha import cozinha_bp
from utils.network import obter_ip_local

login_manager = LoginManager()
login_manager.login_view = "auth.inicio"
login_manager.login_message = "Faça login ou crie sua conta para acessar o sistema."
login_manager.login_message_category = "info"
login_manager.session_protection = "strong"


@login_manager.user_loader
def load_user(user_id: str) -> User | None:
    try:
        return db.session.get(User, int(user_id))
    except (TypeError, ValueError):
        return None


def create_app(config_class: type[Config] = Config) -> Flask:
    """Application Factory do sistema Geladeira & Cozinha Inteligente."""
    app = Flask(__name__)
    app.config.from_object(config_class)

    db.init_app(app)
    login_manager.init_app(app)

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

    app.run(host=host, port=port, debug=True)
