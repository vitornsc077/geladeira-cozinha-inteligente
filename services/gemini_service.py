import base64
from typing import Literal, Optional

from google import genai
from pydantic import BaseModel, Field, ValidationError


class GeminiServiceError(Exception):
    """Erro técnico ao se comunicar com a API do Google Gemini."""


class ReceitaSugerida(BaseModel):
    """Estrutura de uma receita sugerida pela Inteligência Artificial."""

    titulo: str = Field(
        description="Nome claro e apetitoso da receita em português do Brasil."
    )
    tempo_preparo: str = Field(
        description="Tempo total estimado de preparo, ex: '20 min' ou '45 min'."
    )
    porcoes: str = Field(
        description="Rendimento estimado, ex: '2 porções' ou '4 porções'."
    )
    dificuldade: str = Field(
        description="Nível de dificuldade: 'Fácil', 'Médio' ou 'Difícil'."
    )
    ingredientes: list[str] = Field(
        description="Lista completa dos ingredientes necessários com quantidades sugeridas."
    )
    ingredientes_faltantes: list[str] = Field(
        default_factory=list,
        description=(
            "Para receitas da lista 'receitas_faltam_poucas', liste de 1 a 3 ingredientes "
            "específicos que NÃO aparecem na foto. Para 'receitas_possiveis', retorne lista vazia []."
        ),
    )
    modo_preparo: list[str] = Field(
        description="Lista ordenada de passos claros e objetivos para preparar a receita."
    )


class AnaliseCozinhaResultado(BaseModel):
    """Resposta JSON estruturada da análise multimodal da foto da geladeira/ingredientes."""

    sucesso: bool = Field(
        description=(
            "True somente se a foto mostrar alimentos/ingredientes reais identificáveis "
            "e suficientes para sugerir pelo menos uma receita. "
            "False se não houver comida, a imagem estiver borrada/escura/ilegível ou houver insumos insuficientes."
        )
    )
    tipo_falha: Optional[Literal["leitura_imagem", "falta_insumos"]] = Field(
        default=None,
        description=(
            "Quando sucesso=False: use 'leitura_imagem' se não houver alimentos visíveis ou a foto "
            "estiver ilegível; use 'falta_insumos' se houver poucos itens insuficientes para receitas. "
            "Quando sucesso=True, retorne null."
        ),
    )
    motivo_falha: Optional[str] = Field(
        default=None,
        description=(
            "Quando sucesso=False, explicação amigável e direta em português do Brasil sobre o problema "
            "e como tirar uma foto melhor. Quando sucesso=True, retorne null."
        ),
    )
    itens_identificados: list[str] = Field(
        default_factory=list,
        description="Lista concisa dos alimentos/ingredientes claramente visíveis na foto, em português.",
    )
    receitas_possiveis: list[ReceitaSugerida] = Field(
        default_factory=list,
        description=(
            "De 2 a 3 receitas saborosas e objetivas que podem ser preparadas INTEGRALMENTE com os itens identificados "
            "(assumindo apenas água, sal e óleo/azeite básicos). ingredientes_faltantes deve ser []."
        ),
    )
    receitas_faltam_poucas: list[ReceitaSugerida] = Field(
        default_factory=list,
        description=(
            "De 2 a 3 receitas quase completas usando os itens da foto, onde faltam apenas de 1 a 3 "
            "ingredientes (liste exatamente quais faltam em ingredientes_faltantes)."
        ),
    )


SYSTEM_INSTRUCTION = """
Você é um Chef de Cozinha brasileiro experiente e especialista em visão computacional para alimentos.
Sua tarefa é analisar uma foto enviada por um usuário (interior da geladeira, despensa, bancada ou ingredientes)
e retornar um JSON estritamente aderente ao schema fornecido, sempre em português do Brasil.

Regras rigorosas de análise:
1. Identifique APENAS alimentos e ingredientes realmente visíveis na imagem. Nunca invente ingredientes que não estejam lá.
2. Caso a foto NÃO contenha alimentos (ex: objeto aleatório, parede, tela, pessoa, documento) ou esteja muito escura,
   borrada ou ilegível, defina:
   - sucesso = false
   - tipo_falha = "leitura_imagem"
   - motivo_falha = explicação educada e clara do motivo.
3. Caso a imagem contenha apenas 1 ingrediente muito limitado (ex: só uma garrafa de água ou só sal) que não permita
   montar receitas coerentes, defina:
   - sucesso = false
   - tipo_falha = "falta_insumos"
   - itens_identificados = os itens vistos
   - motivo_falha = explicação clara informando que faltam insumos mínimos para gerar receitas.
4. Quando houver alimentos suficientes (sucesso = true):
   - Liste todos os itens identificados com nomes claros em português (ex: "Ovos", "Tomate", "Queijo muçarela").
   - Em `receitas_possiveis`: sugira de 2 a 4 receitas práticas que podem ser feitas 100% com os itens da foto
     (assumindo apenas básicos universais de cozinha: água, sal, pimenta e um fio de óleo/azeite). Deixe `ingredientes_faltantes` vazio.
   - Em `receitas_faltam_poucas`: sugira de 2 a 4 receitas ótimas onde faltam APENAS de 1 a 3 ingredientes extras
     para ficarem completas, preenchendo `ingredientes_faltantes` com esses 1 a 3 itens faltantes de forma bem clara.
   - Escreva receitas práticas, realistas para o dia a dia no Brasil, com quantidades aproximadas e passo a passo objetivo.
""".strip()


USER_PROMPT = (
    "Analise cuidadosamente esta foto de ingredientes/geladeira. "
    "Identifique os alimentos visíveis e sugira primeiro as receitas possíveis de fazer agora "
    "e depois as receitas para as quais faltam apenas 1 a 3 ingredientes. "
    "Se não houver comida legível ou faltarem insumos mínimos, informe o problema claramente."
)


def _normalizar_resultado(resultado: AnaliseCozinhaResultado) -> AnaliseCozinhaResultado:
    """Garante consistência das regras de negócio na resposta estruturada da IA."""
    itens_limpos = [item.strip() for item in resultado.itens_identificados if item.strip()]
    resultado.itens_identificados = itens_limpos

    if not resultado.sucesso:
        if not resultado.tipo_falha:
            resultado.tipo_falha = "falta_insumos" if itens_limpos else "leitura_imagem"
        if not resultado.motivo_falha:
            if resultado.tipo_falha == "leitura_imagem":
                resultado.motivo_falha = (
                    "Não foi possível identificar alimentos na foto. Tente tirar uma foto "
                    "mais nítida, bem iluminada e próxima dos ingredientes."
                )
            else:
                resultado.motivo_falha = (
                    "Os itens encontrados ainda não são suficientes para montar uma receita completa. "
                    "Tente incluir mais ingredientes na foto."
                )
        resultado.receitas_possiveis = []
        resultado.receitas_faltam_poucas = []
        return resultado

    # Garante separação correta entre receitas possíveis e faltando poucos itens
    possiveis: list[ReceitaSugerida] = []
    faltam_poucas: list[ReceitaSugerida] = []

    for receita in resultado.receitas_possiveis:
        receita.ingredientes_faltantes = []
        if receita.titulo.strip() and receita.modo_preparo:
            possiveis.append(receita)

    for receita in resultado.receitas_faltam_poucas:
        faltantes = [f.strip() for f in receita.ingredientes_faltantes if f.strip()]
        if not receita.titulo.strip() or not receita.modo_preparo:
            continue
        if len(faltantes) == 0:
            receita.ingredientes_faltantes = []
            possiveis.append(receita)
        elif len(faltantes) <= 3:
            receita.ingredientes_faltantes = faltantes
            faltam_poucas.append(receita)
        else:
            receita.ingredientes_faltantes = faltantes[:3]
            faltam_poucas.append(receita)

    resultado.receitas_possiveis = possiveis
    resultado.receitas_faltam_poucas = faltam_poucas

    if not itens_limpos or (not possiveis and not faltam_poucas):
        resultado.sucesso = False
        resultado.tipo_falha = "falta_insumos" if itens_limpos else "leitura_imagem"
        resultado.motivo_falha = (
            "Não encontramos insumos suficientes na imagem para sugerir receitas seguras. "
            "Tente fotografar os ingredientes mais de perto ou adicionar mais itens."
        )

    return resultado


def analisar_ingredientes_e_sugerir_receitas(
    image_bytes: bytes,
    api_key: str,
    model_name: str = "gemini-3.5-flash-lite",
    timeout_ms: int = 35_000,
) -> AnaliseCozinhaResultado:
    """
    Envia a imagem processada para o Google Gemini via SDK oficial `google-genai`
    (Interactions API) e retorna os ingredientes identificados e receitas em JSON estruturado.
    """
    if not api_key:
        raise GeminiServiceError(
            "Chave da API do Gemini não configurada. Defina GEMINI_API_KEY no arquivo .env "
            "e reinicie o servidor."
        )

    image_b64 = base64.b64encode(image_bytes).decode("ascii")

    # Otimização de latência: modelos Gemini 4 usam thinking_level="high" por padrão;
    # forçamos "low" para resposta rápida no celular. Modelos flash-lite já usam "minimal".
    generation_config = None
    if model_name.startswith("gemini-4-"):
        generation_config = {"thinking_level": "low"}

    try:
        client = genai.Client(api_key=api_key, http_options={"timeout": timeout_ms})
        kwargs = {
            "model": model_name,
            "system_instruction": SYSTEM_INSTRUCTION,
            "input": [
                {"type": "text", "text": USER_PROMPT},
                {
                    "type": "image",
                    "data": image_b64,
                    "mime_type": "image/jpeg",
                },
            ],
            "response_format": {
                "type": "text",
                "mime_type": "application/json",
                "schema": AnaliseCozinhaResultado.model_json_schema(),
            },
            "store": False,
        }
        if generation_config:
            kwargs["generation_config"] = generation_config

        interaction = client.interactions.create(**kwargs)
    except Exception as exc:
        detalhe = str(exc).lower()
        if "timeout" in detalhe or "timed out" in detalhe or "deadline" in detalhe:
            raise GeminiServiceError(
                "A análise demorou mais do que o esperado. Tente novamente com uma foto mais próxima e nítida."
            ) from exc
        if "api key" in detalhe or "api_key" in detalhe or "401" in detalhe or "403" in detalhe:
            raise GeminiServiceError(
                "A chave GEMINI_API_KEY parece inválida ou sem permissão. Verifique seu arquivo .env."
            ) from exc
        if "quota" in detalhe or "429" in detalhe or "rate" in detalhe:
            raise GeminiServiceError(
                "Limite temporário de requisições da API do Gemini atingido. Aguarde alguns segundos e tente novamente."
            ) from exc
        raise GeminiServiceError(
            "Não foi possível se comunicar com a Inteligência Artificial agora. Verifique sua conexão e tente novamente."
        ) from exc

    raw_output = (interaction.output_text or "").strip()
    if not raw_output:
        raise GeminiServiceError(
            "A Inteligência Artificial retornou uma resposta vazia. Tente enviar a foto novamente."
        )

    try:
        resultado = AnaliseCozinhaResultado.model_validate_json(raw_output)
    except ValidationError as exc:
        raise GeminiServiceError(
            "Não foi possível interpretar o formato da resposta da IA. Tente novamente."
        ) from exc

    return _normalizar_resultado(resultado)
