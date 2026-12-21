import json
from datetime import datetime
from typing import Any

from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()


class User(UserMixin, db.Model):
    """Modelo de usuário autenticado no sistema."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(180), unique=True, nullable=False, index=True)
    senha_hash = db.Column(db.String(256), nullable=False)
    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False)

    receitas_feitas = db.relationship(
        "HistoricoReceita",
        back_populates="usuario",
        cascade="all, delete-orphan",
        order_by="desc(HistoricoReceita.data_preparo)",
    )

    def definir_senha(self, senha_texto: str) -> None:
        """Gera e armazena o hash seguro da senha."""
        self.senha_hash = generate_password_hash(senha_texto)

    def verificar_senha(self, senha_texto: str) -> bool:
        """Valida a senha informada contra o hash salvo."""
        return check_password_hash(self.senha_hash, senha_texto)

    @property
    def primeiro_nome(self) -> str:
        partes = self.nome.strip().split()
        return partes[0] if partes else self.nome

    def __repr__(self) -> str:
        return f"<User {self.id} ({self.email})>"


class HistoricoReceita(db.Model):
    """Modelo para persistência das receitas preparadas pelo usuário."""

    __tablename__ = "historico_receitas"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)

    titulo = db.Column(db.String(200), nullable=False)
    tempo_preparo = db.Column(db.String(60), nullable=False, default="Não informado")
    porcoes = db.Column(db.String(60), nullable=False, default="Não informado")
    dificuldade = db.Column(db.String(40), nullable=False, default="Fácil")
    categoria = db.Column(db.String(40), nullable=False, default="possivel")

    ingredientes_json = db.Column(db.Text, nullable=False, default="[]")
    ingredientes_faltantes_json = db.Column(db.Text, nullable=False, default="[]")
    modo_preparo_json = db.Column(db.Text, nullable=False, default="[]")
    itens_identificados_json = db.Column(db.Text, nullable=False, default="[]")

    data_preparo = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)

    usuario = db.relationship("User", back_populates="receitas_feitas")

    @staticmethod
    def _carregar_lista(raw_json: str) -> list[str]:
        try:
            dados = json.loads(raw_json or "[]")
            if isinstance(dados, list):
                return [str(item) for item in dados]
        except (ValueError, TypeError):
            pass
        return []

    @property
    def ingredientes(self) -> list[str]:
        return self._carregar_lista(self.ingredientes_json)

    @property
    def ingredientes_faltantes(self) -> list[str]:
        return self._carregar_lista(self.ingredientes_faltantes_json)

    @property
    def modo_preparo(self) -> list[str]:
        return self._carregar_lista(self.modo_preparo_json)

    @property
    def itens_identificados(self) -> list[str]:
        return self._carregar_lista(self.itens_identificados_json)

    @property
    def data_formatada(self) -> str:
        return self.data_preparo.strftime("%d/%m/%Y às %H:%M")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "titulo": self.titulo,
            "tempo_preparo": self.tempo_preparo,
            "porcoes": self.porcoes,
            "dificuldade": self.dificuldade,
            "categoria": self.categoria,
            "ingredientes": self.ingredientes,
            "ingredientes_faltantes": self.ingredientes_faltantes,
            "modo_preparo": self.modo_preparo,
            "itens_identificados": self.itens_identificados,
            "data_preparo": self.data_formatada,
        }

    def __repr__(self) -> str:
        return f"<HistoricoReceita {self.id}: {self.titulo}>"


class CodigoVerificacao2FA(db.Model):
    """Armazena códigos temporários de autenticação em 2 fatores (2FA) por e-mail."""

    __tablename__ = "codigos_2fa"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    codigo_hash = db.Column(db.String(256), nullable=False)
    expira_em = db.Column(db.DateTime, nullable=False, index=True)
    tentativas = db.Column(db.Integer, default=0, nullable=False)
    usado = db.Column(db.Boolean, default=False, nullable=False)
    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False)

    def definir_codigo(self, codigo_texto: str) -> None:
        self.codigo_hash = generate_password_hash(codigo_texto)

    def verificar_codigo(self, codigo_texto: str) -> bool:
        return check_password_hash(self.codigo_hash, codigo_texto)

    def esta_expirado(self) -> bool:
        return datetime.now() > self.expira_em

    def __repr__(self) -> str:
        return f"<CodigoVerificacao2FA {self.id} user={self.user_id} usado={self.usado}>"


class BloqueioFotoAleatoria(db.Model):
    """Registra timeout temporário (5 min) quando o usuário envia fotos sem relação com comida."""

    __tablename__ = "bloqueios_foto_aleatoria"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    bloqueado_ate = db.Column(db.DateTime, nullable=False, index=True)
    motivo = db.Column(db.String(255), nullable=False, default="Envio de foto aleatória sem comida")
    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False)

    def segundos_restantes(self) -> int:
        delta = (self.bloqueado_ate - datetime.now()).total_seconds()
        return max(0, int(delta))

    def __repr__(self) -> str:
        return f"<BloqueioFotoAleatoria {self.id} user={self.user_id} ate={self.bloqueado_ate}>"
