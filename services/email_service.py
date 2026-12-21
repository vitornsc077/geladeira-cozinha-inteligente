import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage

import requests


@dataclass(frozen=True)
class ResultadoEnvioEmail:
    """Resultado da tentativa de envio do código 2FA por e-mail."""

    enviado_real: bool
    provedor: str
    detalhe: str = ""


def provedor_email_configurado(config: dict) -> bool:
    """Verifica se há Resend API ou SMTP configurado nas variáveis de ambiente."""
    if config.get("RESEND_API_KEY"):
        return True
    return bool(
        config.get("SMTP_HOST")
        and config.get("SMTP_USER")
        and config.get("SMTP_PASSWORD")
    )


def _montar_corpo_email(nome: str, codigo: str, minutos_validade: int = 10) -> tuple[str, str]:
    """Gera versão texto plano e HTML limpa do e-mail de verificação 2FA."""
    texto = (
        f"Olá, {nome}!\n\n"
        f"Seu código de verificação para entrar no Geladeira & Cozinha Inteligente é:\n\n"
        f"    {codigo}\n\n"
        f"Este código expira em {minutos_validade} minutos.\n"
        f"Se você não solicitou este acesso, ignore este e-mail."
    )

    html = f"""
    <div style="font-family: 'Courier New', monospace; background:#123322; padding:28px; color:#261E1B;">
      <div style="max-width:460px; margin:0 auto; background:#F3E8D8; border-radius:20px; padding:28px; border:1px solid #DFCBB2;">
        <p style="font-size:12px; font-weight:bold; color:#8A5A00; margin:0 0 8px;">GELADEIRA &amp; COZINHA</p>
        <h2 style="margin:0 0 12px; font-size:20px; color:#261E1B;">Código de verificação</h2>
        <p style="font-size:14px; color:#6E5F57; line-height:1.5;">
          Olá, <strong>{nome}</strong>! Use o código abaixo para concluir seu acesso:
        </p>
        <div style="margin:22px 0; padding:16px; background:#FAF4EA; border:1px solid #DFCBB2; border-radius:14px; text-align:center;">
          <span style="font-size:32px; font-weight:800; letter-spacing:8px; color:#261E1B;">{codigo}</span>
        </div>
        <p style="font-size:12px; color:#6E5F57; margin:0;">
          Válido por {minutos_validade} minutos. Se não foi você, apenas ignore esta mensagem.
        </p>
      </div>
    </div>
    """.strip()

    return texto, html


def enviar_codigo_2fa_email(
    *,
    destinatario: str,
    nome: str,
    codigo: str,
    config: dict,
    minutos_validade: int = 10,
) -> ResultadoEnvioEmail:
    """
    Envia o código de 6 dígitos por e-mail via Resend API ou SMTP.
    Caso nenhum provedor esteja configurado, retorna modo demonstração sem falhar.
    """
    assunto = f"{codigo} é seu código — Geladeira & Cozinha"
    texto, html = _montar_corpo_email(nome, codigo, minutos_validade)

    # 1. Provedor Resend (API HTTP — ideal para Vercel)
    resend_key = (config.get("RESEND_API_KEY") or "").strip()
    if resend_key:
        remetente = (
            config.get("EMAIL_FROM") or "Geladeira & Cozinha <onboarding@resend.dev>"
        ).strip()
        try:
            resp = requests.post(
                "https://api.resend.com/emails",
                headers={
                    "Authorization": f"Bearer {resend_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "from": remetente,
                    "to": [destinatario],
                    "subject": assunto,
                    "text": texto,
                    "html": html,
                },
                timeout=12,
            )
            if 200 <= resp.status_code < 300:
                return ResultadoEnvioEmail(enviado_real=True, provedor="resend")
            return ResultadoEnvioEmail(
                enviado_real=False,
                provedor="resend",
                detalhe=f"Erro HTTP {resp.status_code} ao enviar via Resend.",
            )
        except requests.RequestException as exc:
            return ResultadoEnvioEmail(
                enviado_real=False,
                provedor="resend",
                detalhe=f"Falha de rede no Resend: {exc}",
            )

    # 2. Provedor SMTP (Gmail, Outlook, Brevo, etc.)
    smtp_host = (config.get("SMTP_HOST") or "").strip()
    smtp_user = (config.get("SMTP_USER") or "").strip()
    smtp_password = (config.get("SMTP_PASSWORD") or "").strip()
    if smtp_host and smtp_user and smtp_password:
        smtp_port = int(config.get("SMTP_PORT") or 587)
        remetente = (config.get("EMAIL_FROM") or smtp_user).strip()

        msg = EmailMessage()
        msg["Subject"] = assunto
        msg["From"] = remetente
        msg["To"] = destinatario
        msg.set_content(texto)
        msg.add_alternative(html, subtype="html")

        try:
            contexto = ssl.create_default_context()
            if smtp_port == 465:
                with smtplib.SMTP_SSL(
                    smtp_host, smtp_port, context=contexto, timeout=12
                ) as server:
                    server.login(smtp_user, smtp_password)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(smtp_host, smtp_port, timeout=12) as server:
                    server.ehlo()
                    server.starttls(context=contexto)
                    server.ehlo()
                    server.login(smtp_user, smtp_password)
                    server.send_message(msg)
            return ResultadoEnvioEmail(enviado_real=True, provedor="smtp")
        except Exception as exc:
            return ResultadoEnvioEmail(
                enviado_real=False,
                provedor="smtp",
                detalhe=f"Falha ao enviar via SMTP: {exc}",
            )

    # 3. Sem provedor configurado -> modo demonstração para não bloquear o usuário
    return ResultadoEnvioEmail(
        enviado_real=False,
        provedor="demo",
        detalhe="Configure SMTP_* ou RESEND_API_KEY para enviar códigos reais por e-mail.",
    )
