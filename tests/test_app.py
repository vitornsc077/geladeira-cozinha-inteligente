from io import BytesIO
from unittest.mock import patch

import pytest
from PIL import Image

from app import create_app
from config import TestConfig
from models import HistoricoReceita, User, db
from services.gemini_service import AnaliseCozinhaResultado, ReceitaSugerida


def criar_imagem_teste(cor=(40, 180, 99), tamanho=(320, 240)) -> BytesIO:
    """Gera uma imagem JPEG válida em memória para simular envio da câmera do celular."""
    img = Image.new("RGB", tamanho, color=cor)
    buf = BytesIO()
    img.save(buf, format="JPEG")
    buf.seek(0)
    return buf


@pytest.fixture()
def client():
    app = create_app(TestConfig)
    with app.app_context():
        db.create_all()
        yield app.test_client()
        db.session.remove()
        db.drop_all()


def cadastrar_e_logar(client, nome="Ana Cozinheira", email="ana@teste.com", senha="segredo123"):
    return client.post(
        "/cadastro",
        data={
            "nome": nome,
            "email": email,
            "senha": senha,
            "confirmar_senha": senha,
        },
        follow_redirects=True,
    )


def test_fluxo_autenticacao_completo(client):
    # Usuário anônimo acessa tela inicial de login/cadastro
    resp = client.get("/")
    assert resp.status_code == 200
    assert b"Geladeira &amp; Cozinha" in resp.data
    assert b"Inteligente" in resp.data

    # Acesso protegido redireciona para login
    resp_protegido = client.get("/sistema", follow_redirects=False)
    assert resp_protegido.status_code == 302

    # Cadastro cria conta com senha criptografada e redireciona para o sistema
    resp_cad = cadastrar_e_logar(client)
    assert resp_cad.status_code == 200
    assert "Olá, Ana!".encode("utf-8") in resp_cad.data

    # Verifica hash seguro no banco
    with client.application.app_context():
        user = User.query.filter_by(email="ana@teste.com").first()
        assert user is not None
        assert user.senha_hash != "segredo123"
        assert user.verificar_senha("segredo123")

    # Logout e login inválido
    client.post("/logout", follow_redirects=True)
    resp_invalido = client.post(
        "/login",
        data={"email": "ana@teste.com", "senha": "errada"},
        follow_redirects=True,
    )
    assert resp_invalido.status_code == 401
    assert "E-mail ou senha inválidos".encode("utf-8") in resp_invalido.data

    # Login válido redireciona para a tela do sistema
    resp_ok = client.post(
        "/login",
        data={"email": "ana@teste.com", "senha": "segredo123"},
        follow_redirects=True,
    )
    assert resp_ok.status_code == 200
    assert "Identificar os itens que você tem".encode("utf-8") in resp_ok.data


def test_identificar_fluxo_deu_errado(client):
    cadastrar_e_logar(client)

    resultado_erro = AnaliseCozinhaResultado(
        sucesso=False,
        tipo_falha="leitura_imagem",
        motivo_falha="Não identificamos alimentos visíveis nesta foto.",
        itens_identificados=[],
    )

    with patch(
        "routes.cozinha.analisar_ingredientes_e_sugerir_receitas",
        return_value=resultado_erro,
    ):
        resp = client.post(
            "/identificar",
            data={"foto": (criar_imagem_teste(), "mesa_vazia.jpg")},
            content_type="multipart/form-data",
        )

    assert resp.status_code == 200
    assert "Falha na leitura da imagem".encode("utf-8") in resp.data
    assert "Tentar Novamente".encode("utf-8") in resp.data


def test_identificar_fluxo_sucesso_marcar_feita_e_historico(client):
    cadastrar_e_logar(client)

    resultado_sucesso = AnaliseCozinhaResultado(
        sucesso=True,
        itens_identificados=["Ovos", "Tomate", "Queijo muçarela"],
        receitas_possiveis=[
            ReceitaSugerida(
                titulo="Omelete Caprese Rápido",
                tempo_preparo="12 min",
                porcoes="1 porção",
                dificuldade="Fácil",
                ingredientes=["3 ovos", "1 tomate picado", "50g de queijo muçarela", "Sal a gosto"],
                ingredientes_faltantes=[],
                modo_preparo=[
                    "Bata os ovos com sal em uma tigela.",
                    "Despeje na frigideira untada e adicione tomate e queijo.",
                    "Dobre ao meio e sirva quente.",
                ],
            )
        ],
        receitas_faltam_poucas=[
            ReceitaSugerida(
                titulo="Shakshuka Cremosa",
                tempo_preparo="25 min",
                porcoes="2 porções",
                dificuldade="Médio",
                ingredientes=["4 ovos", "3 tomates", "1 cebola", "Páprica doce", "Queijo muçarela"],
                ingredientes_faltantes=["Cebola", "Páprica doce"],
                modo_preparo=[
                    "Refogue a cebola com os tomates picados e páprica.",
                    "Quebre os ovos sobre o molho e tampe até firmar.",
                    "Finalize com queijo muçarela por cima.",
                ],
            )
        ],
    )

    with patch(
        "routes.cozinha.analisar_ingredientes_e_sugerir_receitas",
        return_value=resultado_sucesso,
    ):
        resp = client.post(
            "/identificar",
            data={"foto": (criar_imagem_teste(), "geladeira.jpg")},
            content_type="multipart/form-data",
        )

    assert resp.status_code == 200
    html = resp.data.decode("utf-8")
    assert "Receitas Possíveis" in html
    assert "Faltam Poucas Coisas" in html
    assert "Omelete Caprese Rápido" in html
    assert "Shakshuka Cremosa" in html
    assert "Falta: Cebola" in html
    assert "Marcar como feita" in html

    # Marca a receita como feita via API
    resp_save = client.post(
        "/api/receitas/marcar-feita",
        json={
            "titulo": "Omelete Caprese Rápido",
            "tempo_preparo": "12 min",
            "porcoes": "1 porção",
            "dificuldade": "Fácil",
            "categoria": "possivel",
            "ingredientes": ["3 ovos", "1 tomate picado", "50g de queijo muçarela"],
            "ingredientes_faltantes": [],
            "modo_preparo": ["Bata os ovos.", "Cozinhe na frigideira."],
            "itens_identificados": ["Ovos", "Tomate", "Queijo muçarela"],
        },
    )
    assert resp_save.status_code == 201
    assert resp_save.get_json()["ok"] is True

    # Verifica persistência no banco e exibição na página de histórico
    with client.application.app_context():
        assert HistoricoReceita.query.count() == 1

    resp_hist = client.get("/historico")
    assert resp_hist.status_code == 200
    assert "Omelete Caprese Rápido".encode("utf-8") in resp_hist.data
    assert "Ver modo de preparo".encode("utf-8") in resp_hist.data


def test_gemini_service_interactions_api_e_normalizacao():
    from types import SimpleNamespace
    from services.gemini_service import analisar_ingredientes_e_sugerir_receitas

    json_mock = AnaliseCozinhaResultado(
        sucesso=True,
        itens_identificados=["Banana", "Aveia", "Ovos"],
        receitas_possiveis=[
            ReceitaSugerida(
                titulo="Panqueca de Banana com Aveia",
                tempo_preparo="10 min",
                porcoes="1 porção",
                dificuldade="Fácil",
                ingredientes=["1 banana", "2 colheres de aveia", "1 ovo"],
                ingredientes_faltantes=["item indevido que deve ser limpo"],
                modo_preparo=["Amasse a banana, misture ovo e aveia.", "Doure na frigideira."],
            )
        ],
        receitas_faltam_poucas=[
            ReceitaSugerida(
                titulo="Bolo de Banana com Canela",
                tempo_preparo="35 min",
                porcoes="6 porções",
                dificuldade="Fácil",
                ingredientes=["2 bananas", "1 xícara de aveia", "2 ovos", "Canela", "Fermento"],
                ingredientes_faltantes=["Canela", "Fermento"],
                modo_preparo=["Misture tudo e leve ao forno por 30 minutos."],
            )
        ],
    ).model_dump_json()

    chamadas = {}

    class FakeInteractions:
        def create(self, **kwargs):
            chamadas.update(kwargs)
            return SimpleNamespace(output_text=json_mock)

    class FakeClient:
        def __init__(self, api_key, http_options=None):
            chamadas["api_key"] = api_key
            chamadas["http_options"] = http_options
            self.interactions = FakeInteractions()

    with patch("services.gemini_service.genai.Client", FakeClient):
        res = analisar_ingredientes_e_sugerir_receitas(
            image_bytes=b"fake-jpeg-bytes",
            api_key="chave-teste",
            model_name="gemini-4-hydrogen",
        )

    assert chamadas["api_key"] == "chave-teste"
    assert chamadas["model"] == "gemini-4-hydrogen"
    assert chamadas["generation_config"] == {"thinking_level": "low"}
    assert chamadas["store"] is False
    assert chamadas["response_format"]["type"] == "text"
    assert chamadas["response_format"]["mime_type"] == "application/json"
    assert res.sucesso is True
    assert res.receitas_possiveis[0].ingredientes_faltantes == []
    assert res.receitas_faltam_poucas[0].ingredientes_faltantes == ["Canela", "Fermento"]


def test_isolamento_de_historico_entre_usuarios(client):
    # Usuário 1 salva uma receita
    cadastrar_e_logar(client, nome="Carlos", email="carlos@teste.com", senha="senha123")
    resp_save = client.post(
        "/api/receitas/marcar-feita",
        json={
            "titulo": "Arroz de Forno Especial",
            "tempo_preparo": "30 min",
            "porcoes": "4 porções",
            "dificuldade": "Fácil",
            "categoria": "possivel",
            "ingredientes": ["Arroz", "Queijo"],
            "modo_preparo": ["Misture e asse."],
        },
    )
    receita_id = resp_save.get_json()["receita"]["id"]
    client.post("/logout")

    # Usuário 2 não pode ver nem excluir a receita do Usuário 1
    cadastrar_e_logar(client, nome="Beatriz", email="beatriz@teste.com", senha="senha123")
    resp_hist = client.get("/historico")
    assert b"Arroz de Forno Especial" not in resp_hist.data

    client.post(f"/historico/{receita_id}/excluir", follow_redirects=True)
    with client.application.app_context():
        assert db.session.get(HistoricoReceita, receita_id) is not None


def test_sessao_resiliente_mobile_e_serverless_vercel(client):
    """Simula troca de IP no mobile (4G/5G) e cold-start serverless limpando /tmp na Vercel."""
    client.application.config["USING_EPHEMERAL_SQLITE"] = True
    cadastrar_e_logar(client, nome="Vitor Mobile", email="vitor@mobile.com", senha="senha123")

    # Simula uma nova instância serverless onde o SQLite /tmp começou vazio
    with client.application.app_context():
        db.session.query(User).delete()
        db.session.commit()
        assert User.query.count() == 0

    # Simula requisição vindo de outro IP mobile via proxy da Vercel
    resp = client.get(
        "/identificar",
        headers={
            "X-Forwarded-For": "177.22.33.44",
            "X-Forwarded-Proto": "https",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 200
    assert "Identificar Ingredientes".encode("utf-8") in resp.data


