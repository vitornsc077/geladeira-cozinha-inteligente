import json

from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required

from models import HistoricoReceita, db
from services.gemini_service import GeminiServiceError, analisar_ingredientes_e_sugerir_receitas
from services.image_service import ImageProcessingError, processar_imagem_upload

cozinha_bp = Blueprint("cozinha", __name__)


@cozinha_bp.route("/sistema", methods=["GET"])
@login_required
def sistema():
    """Tela principal do sistema após login com as duas funções centrais."""
    total_receitas = HistoricoReceita.query.filter_by(user_id=current_user.id).count()
    ultima_receita = (
        HistoricoReceita.query.filter_by(user_id=current_user.id)
        .order_by(HistoricoReceita.data_preparo.desc())
        .first()
    )
    return render_template(
        "sistema.html",
        total_receitas=total_receitas,
        ultima_receita=ultima_receita,
    )


@cozinha_bp.route("/identificar", methods=["GET", "POST"])
@login_required
def identificar():
    """Captura de imagem pela câmera/galeria, análise pela IA e exibição das receitas."""
    if request.method == "GET":
        return render_template("identificar.html", estado="captura")

    arquivo = request.files.get("foto")
    if arquivo is None or not arquivo.filename:
        return (
            render_template(
                "identificar.html",
                estado="erro",
                tipo_falha="leitura_imagem",
                mensagem_erro="Nenhuma foto foi enviada. Tire uma foto ou escolha uma imagem da galeria.",
            ),
            400,
        )

    try:
        imagem_processada = processar_imagem_upload(
            arquivo,
            extensoes_permitidas=current_app.config["ALLOWED_IMAGE_EXTENSIONS"],
        )
    except ImageProcessingError as exc:
        return (
            render_template(
                "identificar.html",
                estado="erro",
                tipo_falha="leitura_imagem",
                mensagem_erro=str(exc),
            ),
            400,
        )

    try:
        resultado = analisar_ingredientes_e_sugerir_receitas(
            image_bytes=imagem_processada.jpeg_bytes,
            api_key=current_app.config["GEMINI_API_KEY"],
            model_name=current_app.config["GEMINI_MODEL"],
        )
    except GeminiServiceError as exc:
        return (
            render_template(
                "identificar.html",
                estado="erro",
                tipo_falha="erro_ia",
                mensagem_erro=str(exc),
                foto_preview=imagem_processada.preview_data_uri,
            ),
            503,
        )

    if not resultado.sucesso:
        return render_template(
            "identificar.html",
            estado="erro",
            tipo_falha=resultado.tipo_falha or "falta_insumos",
            mensagem_erro=(
                resultado.motivo_falha
                or "Não foi possível identificar ingredientes suficientes na foto para gerar receitas."
            ),
            itens_identificados=resultado.itens_identificados,
            foto_preview=imagem_processada.preview_data_uri,
        )

    mapa_receitas = {}
    for idx, receita in enumerate(resultado.receitas_possiveis):
        mapa_receitas[f"possivel-{idx}"] = {
            **receita.model_dump(),
            "categoria": "possivel",
        }
    for idx, receita in enumerate(resultado.receitas_faltam_poucas):
        mapa_receitas[f"faltam-{idx}"] = {
            **receita.model_dump(),
            "categoria": "faltam_poucos",
        }

    receitas_payload = {
        "itens_identificados": resultado.itens_identificados,
        "mapa": mapa_receitas,
    }

    return render_template(
        "identificar.html",
        estado="sucesso",
        resultado=resultado,
        receitas_payload=receitas_payload,
        foto_preview=imagem_processada.preview_data_uri,
    )


@cozinha_bp.route("/api/receitas/marcar-feita", methods=["POST"])
@login_required
def marcar_receita_como_feita():
    """Salva uma receita marcada como feita no histórico do usuário logado."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "erro": "Dados da receita inválidos."}), 400

    titulo = str(payload.get("titulo", "")).strip()
    if not titulo:
        return jsonify({"ok": False, "erro": "O título da receita é obrigatório."}), 400

    ingredientes = payload.get("ingredientes") or []
    ingredientes_faltantes = payload.get("ingredientes_faltantes") or []
    modo_preparo = payload.get("modo_preparo") or []
    itens_identificados = payload.get("itens_identificados") or []

    if not isinstance(ingredientes, list) or not isinstance(modo_preparo, list):
        return (
            jsonify({"ok": False, "erro": "Ingredientes e modo de preparo devem ser listas."}),
            400,
        )

    categoria = str(payload.get("categoria", "possivel")).strip()
    if categoria not in {"possivel", "faltam_poucos"}:
        categoria = "possivel"

    registro = HistoricoReceita(
        user_id=current_user.id,
        titulo=titulo[:200],
        tempo_preparo=str(payload.get("tempo_preparo", "Não informado"))[:60],
        porcoes=str(payload.get("porcoes", "Não informado"))[:60],
        dificuldade=str(payload.get("dificuldade", "Fácil"))[:40],
        categoria=categoria,
        ingredientes_json=json.dumps([str(i) for i in ingredientes], ensure_ascii=False),
        ingredientes_faltantes_json=json.dumps(
            [str(i) for i in ingredientes_faltantes], ensure_ascii=False
        ),
        modo_preparo_json=json.dumps([str(p) for p in modo_preparo], ensure_ascii=False),
        itens_identificados_json=json.dumps(
            [str(i) for i in itens_identificados], ensure_ascii=False
        ),
    )

    db.session.add(registro)
    db.session.commit()

    return (
        jsonify(
            {
                "ok": True,
                "mensagem": f'"{registro.titulo}" foi salva no seu histórico!',
                "receita": registro.to_dict(),
            }
        ),
        201,
    )


@cozinha_bp.route("/historico", methods=["GET"])
@login_required
def historico():
    """Lista todas as receitas já preparadas pelo usuário logado."""
    receitas = (
        HistoricoReceita.query.filter_by(user_id=current_user.id)
        .order_by(HistoricoReceita.data_preparo.desc())
        .all()
    )
    receitas_dados = [r.to_dict() for r in receitas]
    return render_template(
        "historico.html",
        receitas=receitas,
        receitas_dados=receitas_dados,
    )


@cozinha_bp.route("/historico/<int:receita_id>/excluir", methods=["POST"])
@login_required
def excluir_historico(receita_id: int):
    """Permite ao usuário remover uma receita do seu próprio histórico."""
    receita = HistoricoReceita.query.filter_by(
        id=receita_id, user_id=current_user.id
    ).first()
    if receita is None:
        flash("Receita não encontrada no seu histórico.", "erro")
        return redirect(url_for("cozinha.historico"))

    titulo = receita.titulo
    db.session.delete(receita)
    db.session.commit()
    flash(f'Receita "{titulo}" removida do histórico.', "info")
    return redirect(url_for("cozinha.historico"))
