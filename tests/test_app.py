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
    assert chamadas["generation_config"]["thinking_level"] == "low"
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

    # Simula uma nova instância serverless onde o SQLite /tmp e o contexto g começam vazios
    from flask import g

    with client.application.app_context():
        db.session.query(User).delete()
        db.session.commit()
        assert User.query.count() == 0
    g.pop("_login_user", None)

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

    # Reidratação não deve restaurar senha_hash verificável
    with client.application.app_context():
        reidratado = User.query.filter_by(email="vitor@mobile.com").first()
        assert reidratado is not None
        assert reidratado.senha_hash == "!rehydrated"
        assert reidratado.verificar_senha("senha123") is False


def test_security_headers_http(client):
    resp = client.get("/")
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "DENY"
    assert resp.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert resp.headers.get("Permissions-Policy") == "geolocation=(), microphone=(), camera=(self)"
    assert "Strict-Transport-Security" not in resp.headers

    resp_https = client.get("/", headers={"X-Forwarded-Proto": "https"})
    assert (
        resp_https.headers.get("Strict-Transport-Security")
        == "max-age=31536000; includeSubDomains"
    )


def test_sessao_nao_expoe_senha_hash(client):
    cadastrar_e_logar(client, nome="Seguranca", email="sec@teste.com", senha="MinhaSenha123")
    with client.session_transaction() as sess:
        snapshot = sess.get("user_snapshot")
        assert isinstance(snapshot, dict)
        assert snapshot.get("email") == "sec@teste.com"
        assert "senha_hash" not in snapshot


def test_protecao_csrf_habilitada():
    import re

    class CsrfTestConfig(TestConfig):
        CSRF_ENABLED = True

    app = create_app(CsrfTestConfig)
    with app.app_context():
        db.create_all()
        test_client = app.test_client()

        # 1. POST de cadastro sem token CSRF deve ser bloqueado com 403
        resp_sem_token = test_client.post(
            "/cadastro",
            data={
                "nome": "Sem Token",
                "email": "semtoken@teste.com",
                "senha": "segredo123",
                "confirmar_senha": "segredo123",
            },
        )
        assert resp_sem_token.status_code == 403

        # 2. Extrai token CSRF do meta tag na página inicial e envia formulário válido
        pagina_inicial = test_client.get("/")
        assert pagina_inicial.status_code == 200
        match = re.search(
            r'<meta\s+name="csrf-token"\s+content="([^"]+)"',
            pagina_inicial.data.decode("utf-8"),
        )
        assert match is not None
        csrf_token = match.group(1)

        resp_com_token = test_client.post(
            "/cadastro",
            data={
                "csrf_token": csrf_token,
                "nome": "Com Token",
                "email": "comtoken@teste.com",
                "senha": "segredo123",
                "confirmar_senha": "segredo123",
            },
            follow_redirects=False,
        )
        assert resp_com_token.status_code == 302

        # 3. POST na API JSON sem X-CSRF-Token deve ser bloqueado com 403 JSON
        resp_api_sem_csrf = test_client.post(
            "/api/receitas/marcar-feita",
            json={
                "titulo": "Teste CSRF",
                "ingredientes": ["Ovo"],
                "modo_preparo": ["Frite."],
            },
        )
        assert resp_api_sem_csrf.status_code == 403
        assert resp_api_sem_csrf.get_json()["ok"] is False

        # 4. POST na API JSON com X-CSRF-Token válido deve ser aceito (201)
        resp_api_com_csrf = test_client.post(
            "/api/receitas/marcar-feita",
            headers={"X-CSRF-Token": csrf_token},
            json={
                "titulo": "Teste CSRF OK",
                "ingredientes": ["Ovo"],
                "modo_preparo": ["Frite."],
            },
        )
        assert resp_api_com_csrf.status_code == 201
        assert resp_api_com_csrf.get_json()["ok"] is True

        db.session.remove()
        db.drop_all()


def test_bloqueio_open_redirect_no_login(client):
    cadastrar_e_logar(client, nome="Lucas", email="lucas@teste.com", senha="senha123")
    client.post("/logout")

    destinos_maliciosos = [
        "https://evil.example/phishing",
        "//evil.example/phishing",
        "/\\evil.example/phishing",
        "javascript:alert(1)",
    ]
    for destino in destinos_maliciosos:
        resp = client.post(
            f"/login?next={destino}",
            data={"email": "lucas@teste.com", "senha": "senha123"},
            follow_redirects=False,
        )
        assert resp.status_code == 302
        assert resp.headers["Location"].endswith("/sistema")
        client.post("/logout")

    # Destino interno legítimo deve continuar funcionando
    resp_ok = client.post(
        "/login?next=/historico",
        data={"email": "lucas@teste.com", "senha": "senha123"},
        follow_redirects=False,
    )
    assert resp_ok.status_code == 302
    assert resp_ok.headers["Location"].endswith("/historico")


def test_fluxo_2fa_por_email_completo():
    """Garante que o 2FA bloqueia acesso antes do código, valida erros e libera com o código certo."""

    class TwoFactorTestConfig(TestConfig):
        TWO_FACTOR_ENABLED = True

    app = create_app(TwoFactorTestConfig)
    with app.app_context():
        db.create_all()
        client = app.test_client()

        codigo_enviado = {}

        def fake_envio(*, destinatario, nome, codigo, config, minutos_validade=10):
            from services.email_service import ResultadoEnvioEmail

            codigo_enviado["destinatario"] = destinatario
            codigo_enviado["codigo"] = codigo
            return ResultadoEnvioEmail(enviado_real=True, provedor="resend")

        with patch("routes.auth.enviar_codigo_2fa_email", side_effect=fake_envio):
            # 1. Cadastro dispara 2FA em vez de logar direto
            resp_cad = client.post(
                "/cadastro",
                data={
                    "nome": "Vitor 2FA",
                    "email": "vitor2fa@teste.com",
                    "senha": "senha123",
                    "confirmar_senha": "senha123",
                },
                follow_redirects=False,
            )
            assert resp_cad.status_code == 302
            assert "/verificar-2fa" in resp_cad.headers["Location"]
            assert codigo_enviado["destinatario"] == "vitor2fa@teste.com"
            assert len(codigo_enviado["codigo"]) == 6

            # 2. Ainda não pode acessar /sistema sem confirmar o código
            resp_bloqueado = client.get("/sistema", follow_redirects=False)
            assert resp_bloqueado.status_code == 302

            # 3. Código incorreto retorna 401
            resp_errado = client.post(
                "/verificar-2fa",
                data={"codigo": "000000" if codigo_enviado["codigo"] != "000000" else "999999"},
                follow_redirects=False,
            )
            assert resp_errado.status_code == 401

            # 4. Código correto libera acesso ao /sistema
            resp_ok = client.post(
                "/verificar-2fa",
                data={"codigo": codigo_enviado["codigo"]},
                follow_redirects=True,
            )
            assert resp_ok.status_code == 200
            assert "Olá, Vitor!".encode("utf-8") in resp_ok.data

        db.session.remove()
        db.drop_all()


def test_timeout_5_minutos_foto_aleatoria(client):
    """Foto sem comida aplica timeout de 5 min no banco e bloqueia novos envios."""
    cadastrar_e_logar(client, nome="Teste Timeout", email="timeout@teste.com", senha="senha123")

    resultado_aleatorio = AnaliseCozinhaResultado(
        sucesso=False,
        tipo_falha="foto_aleatoria",
        motivo_falha="Não é permitido enviar fotos aleatórias que não tenham relação com comida.",
        itens_identificados=[],
    )

    with patch(
        "routes.cozinha.analisar_ingredientes_e_sugerir_receitas",
        return_value=resultado_aleatorio,
    ):
        resp = client.post(
            "/identificar",
            data={"foto": (criar_imagem_teste(), "selfie.jpg")},
            content_type="multipart/form-data",
        )

    assert resp.status_code == 429
    html = resp.data.decode("utf-8")
    assert "Não é permitido mandar fotos aleatórias" in html
    assert "countdown-bloqueio" in html

    # Mesmo recarregando /identificar ou tentando novo POST, continua bloqueado
    resp_get = client.get("/identificar")
    assert resp_get.status_code == 200
    assert "countdown-bloqueio" in resp_get.data.decode("utf-8")

    resp_post_bloqueado = client.post(
        "/identificar",
        data={"foto": (criar_imagem_teste(), "outra.jpg")},
        content_type="multipart/form-data",
    )
    assert resp_post_bloqueado.status_code == 429


def test_decompression_bomb_e_limites_payload(client):

    from services.image_service import ImageProcessingError, processar_imagem_upload
    from werkzeug.datastructures import FileStorage

    # Verifica limite MAX_IMAGE_PIXELS e tratamento de DecompressionBombError
    assert Image.MAX_IMAGE_PIXELS == 25_000_000
    arquivo_fake = FileStorage(
        stream=criar_imagem_teste(), filename="bomba.jpg", content_type="image/jpeg"
    )
    with patch(
        "services.image_service.Image.open",
        side_effect=Image.DecompressionBombError("muitos pixels"),
    ):
        with pytest.raises(ImageProcessingError):
            processar_imagem_upload(arquivo_fake, extensoes_permitidas={"jpg", "jpeg"})

    # Verifica que upload da galeria sem MIME (comum no Android) é aceito pelo Pillow
    arquivo_android = FileStorage(
        stream=criar_imagem_teste(),
        filename="IMG_20261221",
        content_type="application/octet-stream",
    )
    img_ok = processar_imagem_upload(arquivo_android, extensoes_permitidas={"jpg", "jpeg", "png"})
    assert img_ok.largura > 0 and img_ok.altura > 0

    # Verifica limites de tamanho no payload de /api/receitas/marcar-feita
    cadastrar_e_logar(client, nome="Limites", email="limites@teste.com", senha="senha123")
    resp = client.post(
        "/api/receitas/marcar-feita",
        json={
            "titulo": "A" * 500,
            "ingredientes": [f"Ingrediente {i} " + "x" * 200 for i in range(100)],
            "modo_preparo": [f"Passo {i} " + "y" * 700 for i in range(100)],
        },
    )
    assert resp.status_code == 201
    dados = resp.get_json()["receita"]
    assert len(dados["titulo"]) == 200
    assert len(dados["ingredientes"]) == 50
    assert len(dados["ingredientes"][0]) == 150
    assert len(dados["modo_preparo"]) == 50
    assert len(dados["modo_preparo"][0]) == 500


