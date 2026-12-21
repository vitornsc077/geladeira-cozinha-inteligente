import re
from urllib.parse import urlsplit

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user

from models import User, db

auth_bp = Blueprint("auth", __name__)

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _url_redirecionamento_seguro(destino: str | None) -> bool:
    """Garante que o destino de redirect seja estritamente relativo ao próprio host."""
    if not destino or "\\" in destino:
        return False
    partes = urlsplit(destino)
    return (
        partes.scheme == ""
        and partes.netloc == ""
        and partes.path.startswith("/")
        and not partes.path.startswith("//")
    )


def _salvar_sessao_usuario(usuario: User, lembrar: bool = True) -> None:
    """Autentica o usuário e registra snapshot assinado na sessão para resiliência serverless."""
    login_user(usuario, remember=lembrar)
    session.permanent = True
    session["user_snapshot"] = {
        "id": usuario.id,
        "nome": usuario.nome,
        "email": usuario.email,
    }


@auth_bp.route("/", methods=["GET"])
def inicio():
    """Primeira tela: redireciona autenticados ou pergunta se o usuário já possui conta."""
    if current_user.is_authenticated:
        return redirect(url_for("cozinha.sistema"))
    aba = request.args.get("aba", "login")
    if aba not in {"login", "cadastro"}:
        aba = "login"
    return render_template("auth.html", aba_ativa=aba)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Autentica um usuário existente com e-mail e senha."""
    if current_user.is_authenticated:
        return redirect(url_for("cozinha.sistema"))

    if request.method == "GET":
        return render_template("auth.html", aba_ativa="login")

    email = request.form.get("email", "").strip().lower()
    senha = request.form.get("senha", "")
    lembrar = bool(request.form.get("lembrar"))

    if not email or not senha:
        flash("Informe seu e-mail e sua senha para entrar.", "erro")
        return render_template("auth.html", aba_ativa="login", email_login=email), 400

    usuario = User.query.filter_by(email=email).first()
    if usuario is None or not usuario.verificar_senha(senha):
        flash("E-mail ou senha inválidos. Verifique seus dados e tente novamente.", "erro")
        return render_template("auth.html", aba_ativa="login", email_login=email), 401

    _salvar_sessao_usuario(usuario, lembrar=lembrar)
    flash(f"Bem-vindo(a) de volta, {usuario.primeiro_nome}!", "sucesso")

    proxima = request.args.get("next")
    if _url_redirecionamento_seguro(proxima):
        return redirect(proxima)
    return redirect(url_for("cozinha.sistema"))


@auth_bp.route("/cadastro", methods=["GET", "POST"])
def cadastro():
    """Cria uma nova conta, armazena senha criptografada no banco e libera acesso."""
    if current_user.is_authenticated:
        return redirect(url_for("cozinha.sistema"))

    if request.method == "GET":
        return render_template("auth.html", aba_ativa="cadastro")

    nome = request.form.get("nome", "").strip()
    email = request.form.get("email", "").strip().lower()
    senha = request.form.get("senha", "")
    confirmar_senha = request.form.get("confirmar_senha", "")

    erros = []
    if len(nome) < 2:
        erros.append("Informe seu nome completo (mínimo de 2 caracteres).")
    if not EMAIL_REGEX.match(email):
        erros.append("Informe um endereço de e-mail válido.")
    if len(senha) < 6:
        erros.append("A senha deve ter pelo menos 6 caracteres.")
    if confirmar_senha and senha != confirmar_senha:
        erros.append("As senhas digitadas não conferem.")

    if not erros and User.query.filter_by(email=email).first() is not None:
        erros.append("Já existe uma conta cadastrada com este e-mail. Tente fazer login.")

    if erros:
        for mensagem in erros:
            flash(mensagem, "erro")
        return (
            render_template(
                "auth.html",
                aba_ativa="cadastro",
                nome_cadastro=nome,
                email_cadastro=email,
            ),
            400,
        )

    novo_usuario = User(nome=nome, email=email)
    novo_usuario.definir_senha(senha)

    db.session.add(novo_usuario)
    db.session.commit()

    _salvar_sessao_usuario(novo_usuario, lembrar=True)
    flash(f"Conta criada com sucesso! Bem-vindo(a), {novo_usuario.primeiro_nome}.", "sucesso")
    return redirect(url_for("cozinha.sistema"))


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    """Encerra a sessão do usuário atual."""
    logout_user()
    session.pop("user_snapshot", None)
    flash("Você saiu da sua conta com segurança.", "info")
    return redirect(url_for("auth.inicio"))
