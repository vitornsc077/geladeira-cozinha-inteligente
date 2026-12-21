import re
import secrets
import time
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from flask import (
    Blueprint,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user, login_required, login_user, logout_user

from models import CodigoVerificacao2FA, User, db
from services.email_service import enviar_codigo_2fa_email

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


def _mascarar_email(email: str) -> str:
    """Mascara o e-mail para exibição segura na tela de 2FA (ex: vi***@gmail.com)."""
    if "@" not in email:
        return email
    usuario_parte, dominio = email.split("@", 1)
    if len(usuario_parte) <= 2:
        visivel = usuario_parte[0] + "*"
    else:
        visivel = usuario_parte[:2] + "***"
    return f"{visivel}@{dominio}"


def _limpar_estado_2fa() -> None:
    for chave in (
        "pending_2fa_user_id",
        "pending_2fa_remember",
        "pending_2fa_next",
        "pending_2fa_sent_at",
        "pending_2fa_demo_code",
    ):
        session.pop(chave, None)


def _salvar_sessao_usuario(usuario: User, lembrar: bool = True) -> None:
    """Autentica o usuário e registra snapshot assinado na sessão para resiliência serverless."""
    login_user(usuario, remember=lembrar)
    session.permanent = True
    session["user_snapshot"] = {
        "id": usuario.id,
        "nome": usuario.nome,
        "email": usuario.email,
    }


def _emitir_e_enviar_codigo_2fa(usuario: User) -> tuple[bool, str | None]:
    """
    Invalida códigos anteriores, cria novo código de 6 dígitos (hash no banco)
    e envia por e-mail (ou modo demonstração caso SMTP/Resend não estejam configurados).
    """
    CodigoVerificacao2FA.query.filter_by(user_id=usuario.id, usado=False).update(
        {"usado": True}
    )

    codigo = f"{secrets.randbelow(1_000_000):06d}"
    minutos = int(current_app.config.get("TWO_FACTOR_EXPIRATION_MINUTES", 10))

    registro = CodigoVerificacao2FA(
        user_id=usuario.id,
        expira_em=datetime.now() + timedelta(minutes=minutos),
    )
    registro.definir_codigo(codigo)
    db.session.add(registro)
    db.session.commit()

    resultado = enviar_codigo_2fa_email(
        destinatario=usuario.email,
        nome=usuario.primeiro_nome,
        codigo=codigo,
        config=current_app.config,
        minutos_validade=minutos,
    )

    session["pending_2fa_sent_at"] = int(time.time())

    if resultado.enviado_real:
        session.pop("pending_2fa_demo_code", None)
        return True, None

    if resultado.provedor == "demo":
        session["pending_2fa_demo_code"] = codigo
        return True, codigo

    # Provedor real configurado (Resend/SMTP), mas falhou no envio
    current_app.logger.error("Erro ao enviar 2FA (%s): %s", resultado.provedor, resultado.detalhe)
    session.pop("pending_2fa_demo_code", None)
    return False, None


def _iniciar_desafio_2fa(usuario: User, lembrar: bool, proxima: str | None = None):
    """Armazena estado pendente de 2FA na sessão e redireciona para a tela de verificação."""
    session["pending_2fa_user_id"] = usuario.id
    session["pending_2fa_remember"] = bool(lembrar)
    session["pending_2fa_next"] = proxima if _url_redirecionamento_seguro(proxima) else ""

    enviado, codigo_demo = _emitir_e_enviar_codigo_2fa(usuario)
    if not enviado:
        flash(
            "Não foi possível enviar o código para seu e-mail agora. Tente reenviar em instantes.",
            "erro",
        )
    elif codigo_demo:
        flash("Código de verificação gerado em modo de teste.", "info")
    else:
        flash(
            f"Enviamos um código de 6 dígitos para {_mascarar_email(usuario.email)}.",
            "info",
        )
    return redirect(url_for("auth.verificar_2fa"))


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
    """Autentica um usuário existente com e-mail e senha (+ 2FA por e-mail)."""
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

    proxima = request.args.get("next")
    if current_app.config.get("TWO_FACTOR_ENABLED", True):
        return _iniciar_desafio_2fa(usuario, lembrar=lembrar, proxima=proxima)

    _salvar_sessao_usuario(usuario, lembrar=lembrar)
    flash(f"Bem-vindo(a) de volta, {usuario.primeiro_nome}!", "sucesso")

    if _url_redirecionamento_seguro(proxima):
        return redirect(proxima)
    return redirect(url_for("cozinha.sistema"))


@auth_bp.route("/cadastro", methods=["GET", "POST"])
def cadastro():
    """Cria uma nova conta, armazena senha criptografada no banco e solicita 2FA."""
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

    if current_app.config.get("TWO_FACTOR_ENABLED", True):
        return _iniciar_desafio_2fa(novo_usuario, lembrar=True)

    _salvar_sessao_usuario(novo_usuario, lembrar=True)
    flash(f"Conta criada com sucesso! Bem-vindo(a), {novo_usuario.primeiro_nome}.", "sucesso")
    return redirect(url_for("cozinha.sistema"))


@auth_bp.route("/verificar-2fa", methods=["GET", "POST"])
def verificar_2fa():
    """Valida o código de 6 dígitos enviado por e-mail para concluir o acesso."""
    if current_user.is_authenticated:
        return redirect(url_for("cozinha.sistema"))

    pending_user_id = session.get("pending_2fa_user_id")
    if not pending_user_id:
        flash("Faça login novamente para receber um novo código de verificação.", "info")
        return redirect(url_for("auth.inicio"))

    usuario = db.session.get(User, int(pending_user_id))
    if usuario is None:
        _limpar_estado_2fa()
        flash("Sessão de verificação expirada. Faça login novamente.", "erro")
        return redirect(url_for("auth.inicio"))

    if request.method == "GET":
        return render_template(
            "verificar_2fa.html",
            email_mascarado=_mascarar_email(usuario.email),
            codigo_demo=session.get("pending_2fa_demo_code"),
        )

    codigo_informado = re.sub(r"\D", "", request.form.get("codigo", ""))
    if len(codigo_informado) != 6:
        flash("Digite os 6 números do código enviado para o seu e-mail.", "erro")
        return (
            render_template(
                "verificar_2fa.html",
                email_mascarado=_mascarar_email(usuario.email),
                codigo_demo=session.get("pending_2fa_demo_code"),
            ),
            400,
        )

    registro = (
        CodigoVerificacao2FA.query.filter_by(user_id=usuario.id, usado=False)
        .order_by(CodigoVerificacao2FA.criado_em.desc())
        .first()
    )

    if registro is None or registro.esta_expirado():
        if registro is not None:
            registro.usado = True
            db.session.commit()
        flash("Este código expirou. Clique em 'Reenviar código' para receber um novo.", "erro")
        return (
            render_template(
                "verificar_2fa.html",
                email_mascarado=_mascarar_email(usuario.email),
                codigo_demo=session.get("pending_2fa_demo_code"),
            ),
            400,
        )

    max_tentativas = int(current_app.config.get("TWO_FACTOR_MAX_ATTEMPTS", 5))
    if registro.tentativas >= max_tentativas:
        registro.usado = True
        db.session.commit()
        flash("Muitas tentativas incorretas. Solicite um novo código.", "erro")
        return (
            render_template(
                "verificar_2fa.html",
                email_mascarado=_mascarar_email(usuario.email),
                codigo_demo=session.get("pending_2fa_demo_code"),
            ),
            429,
        )

    if not registro.verificar_codigo(codigo_informado):
        registro.tentativas += 1
        restantes = max(0, max_tentativas - registro.tentativas)
        if restantes == 0:
            registro.usado = True
            db.session.commit()
            flash("Código bloqueado após várias tentativas. Clique em 'Reenviar código'.", "erro")
            return (
                render_template(
                    "verificar_2fa.html",
                    email_mascarado=_mascarar_email(usuario.email),
                    codigo_demo=session.get("pending_2fa_demo_code"),
                ),
                429,
            )
        db.session.commit()
        flash(f"Código incorreto. Você ainda tem {restantes} tentativa(s).", "erro")
        return (
            render_template(
                "verificar_2fa.html",
                email_mascarado=_mascarar_email(usuario.email),
                codigo_demo=session.get("pending_2fa_demo_code"),
            ),
            401,
        )

    registro.usado = True
    db.session.commit()

    lembrar = bool(session.get("pending_2fa_remember", True))
    proxima = session.get("pending_2fa_next")
    _limpar_estado_2fa()

    _salvar_sessao_usuario(usuario, lembrar=lembrar)
    flash(f"Verificação concluída! Bem-vindo(a), {usuario.primeiro_nome}.", "sucesso")

    if _url_redirecionamento_seguro(proxima):
        return redirect(proxima)
    return redirect(url_for("cozinha.sistema"))


@auth_bp.route("/verificar-2fa/reenviar", methods=["POST"])
def reenviar_2fa():
    """Reenvia um novo código 2FA respeitando cooldown anti-spam."""
    pending_user_id = session.get("pending_2fa_user_id")
    if not pending_user_id:
        return redirect(url_for("auth.inicio"))

    usuario = db.session.get(User, int(pending_user_id))
    if usuario is None:
        _limpar_estado_2fa()
        return redirect(url_for("auth.inicio"))

    cooldown = int(current_app.config.get("TWO_FACTOR_RESEND_COOLDOWN_SECONDS", 30))
    ultimo_envio = int(session.get("pending_2fa_sent_at") or 0)
    agora = int(time.time())
    if agora - ultimo_envio < cooldown:
        espera = cooldown - (agora - ultimo_envio)
        flash(f"Aguarde {espera}s antes de pedir um novo código.", "info")
        return redirect(url_for("auth.verificar_2fa"))

    enviado, codigo_demo = _emitir_e_enviar_codigo_2fa(usuario)
    if not enviado:
        flash("Não foi possível reenviar o código agora. Tente novamente em instantes.", "erro")
    elif codigo_demo:
        flash("Novo código de teste gerado.", "info")
    else:
        flash(f"Novo código enviado para {_mascarar_email(usuario.email)}.", "sucesso")
    return redirect(url_for("auth.verificar_2fa"))


@auth_bp.route("/verificar-2fa/cancelar", methods=["POST"])
def cancelar_2fa():
    """Cancela o desafio 2FA pendente e volta para a tela de login."""
    _limpar_estado_2fa()
    return redirect(url_for("auth.inicio"))


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    """Encerra a sessão do usuário atual."""
    logout_user()
    session.pop("user_snapshot", None)
    _limpar_estado_2fa()
    flash("Você saiu da sua conta com segurança.", "info")
    return redirect(url_for("auth.inicio"))
