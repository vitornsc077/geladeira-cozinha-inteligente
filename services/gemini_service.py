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
    tipo_falha: Optional[str] = Field(
        default=None,
        description=(
            "Quando sucesso=False: use 'leitura_imagem' se não houver alimentos visíveis ou a foto "
            "estiver ilegível; use 'falta_insumos' se houver poucos itens insuficientes para receitas. "
            "Quando sucesso=True, retorne string vazia ou null."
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
Você é um chef brasileiro prático. Analise a foto de ingredientes e retorne JSON estrito no schema, em português do Brasil.
Regras:
1. Liste APENAS alimentos realmente visíveis na foto.
2. Se a foto NÃO tiver nada a ver com comida/alimentos (ex: pessoa, selfie, objeto, tela, animal, paisagem, parede, foto aleatória) ou estiver totalmente ilegível sem alimentos: sucesso=false, tipo_falha="foto_aleatoria", motivo_falha="Não é permitido enviar fotos aleatórias que não tenham relação com comida.".
3. Se houver alimentos visíveis mas forem poucos/insuficientes para uma receita: sucesso=false, tipo_falha="falta_insumos", itens_identificados preenchido, motivo_falha curto.
4. Quando sucesso=true:
   - receitas_possiveis: exatamente 2 receitas práticas 100% com os itens da foto (+ água, sal, óleo). ingredientes_faltantes=[].
   - receitas_faltam_poucas: exatamente 2 receitas quase completas faltando 1 a 3 itens (liste-os em ingredientes_faltantes).
   - Seja objetivo: ingredientes curtos e modo_preparo em 3 a 5 passos diretos.
""".strip()


USER_PROMPT = (
    "Identifique os alimentos visíveis na foto e retorne o JSON com 2 receitas possíveis agora "
    "e 2 receitas onde faltam 1 a 3 itens. Se não houver alimentos legíveis ou faltarem insumos, retorne sucesso=false."
)

# Schema JSON plano (sem $defs / $ref / anyOf) para compilação instantânea e menor latência
RECEITA_SCHEMA = {
    "type": "object",
    "properties": {
        "titulo": {"type": "string"},
        "tempo_preparo": {"type": "string"},
        "porcoes": {"type": "string"},
        "dificuldade": {"type": "string"},
        "ingredientes": {"type": "array", "items": {"type": "string"}},
        "ingredientes_faltantes": {"type": "array", "items": {"type": "string"}},
        "modo_preparo": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "titulo",
        "tempo_preparo",
        "porcoes",
        "dificuldade",
        "ingredientes",
        "ingredientes_faltantes",
        "modo_preparo",
    ],
}

ANALISE_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "sucesso": {"type": "boolean"},
        "tipo_falha": {"type": "string"},
        "motivo_falha": {"type": "string"},
        "itens_identificados": {"type": "array", "items": {"type": "string"}},
        "receitas_possiveis": {"type": "array", "items": RECEITA_SCHEMA},
        "receitas_faltam_poucas": {"type": "array", "items": RECEITA_SCHEMA},
    },
    "required": [
        "sucesso",
        "itens_identificados",
        "receitas_possiveis",
        "receitas_faltam_poucas",
    ],
}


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

    # Otimização máxima de latência: flash-lite usa "minimal", Gemini 4 usa "low"
    if model_name.startswith("gemini-4-"):
        generation_config = {"thinking_level": "low", "max_output_tokens": 1400}
    else:
        generation_config = {"thinking_level": "minimal", "max_output_tokens": 1400}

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
                "schema": ANALISE_JSON_SCHEMA,
            },
            "generation_config": generation_config,
            "store": False,
        }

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
