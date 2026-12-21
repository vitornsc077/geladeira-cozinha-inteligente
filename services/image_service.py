import base64
from dataclasses import dataclass
from io import BytesIO
from typing import Iterable

from PIL import Image, ImageOps, UnidentifiedImageError
from werkzeug.datastructures import FileStorage

# Limite defensivo contra ataques de bomba de descompressão (DoS por RAM/CPU)
Image.MAX_IMAGE_PIXELS = 25_000_000


class ImageProcessingError(Exception):
    """Erro disparado quando a imagem enviada não pode ser lida ou processada."""


@dataclass(frozen=True)
class ImagemProcessada:
    """Representa uma foto tratada pronta para envio à IA e exibição em preview."""

    jpeg_bytes: bytes
    preview_data_uri: str
    largura: int
    altura: int


def _extensao_valida(filename: str, extensoes_permitidas: Iterable[str]) -> bool:
    if "." not in filename:
        return False
    ext = filename.rsplit(".", 1)[1].strip().lower()
    return ext in set(extensoes_permitidas)


def _converter_para_rgb(imagem: Image.Image) -> Image.Image:
    """Converte imagens com transparência ou paleta para RGB com fundo branco."""
    if imagem.mode == "RGB":
        return imagem

    if imagem.mode in ("RGBA", "LA") or (
        imagem.mode == "P" and "transparency" in imagem.info
    ):
        imagem_rgba = imagem.convert("RGBA")
        fundo = Image.new("RGB", imagem_rgba.size, (255, 255, 255))
        fundo.paste(imagem_rgba, mask=imagem_rgba.split()[-1])
        return fundo

    return imagem.convert("RGB")


def processar_imagem_upload(
    arquivo: FileStorage,
    extensoes_permitidas: Iterable[str],
    dimensao_maxima: int = 640,
) -> ImagemProcessada:
    """
    Valida, corrige rotação EXIF, redimensiona e comprime em JPEG a foto enviada pelo celular.
    """
    filename = (arquivo.filename or "").strip()
    mimetype = (arquivo.mimetype or "").strip().lower()

    # Em alguns celulares Android/iOS, fotos da galeria chegam com mimetype vazio
    # ou application/octet-stream; deixamos o Pillow validar os bytes reais da imagem.
    if (
        mimetype
        and not mimetype.startswith("image/")
        and mimetype != "application/octet-stream"
        and not _extensao_valida(filename, extensoes_permitidas)
    ):
        raise ImageProcessingError(
            "Formato de arquivo não suportado. Envie uma imagem JPG, PNG ou WEBP."
        )

    conteudo_bruto = arquivo.read()
    if not conteudo_bruto:
        raise ImageProcessingError(
            "O arquivo de imagem está vazio. Tire uma nova foto ou selecione outra imagem."
        )

    try:
        with Image.open(BytesIO(conteudo_bruto)) as img_original:
            # Corrige orientação de fotos verticais tiradas na câmera do celular
            img_corrigida = ImageOps.exif_transpose(img_original)
            img_rgb = _converter_para_rgb(img_corrigida)

            if img_rgb.width < 60 or img_rgb.height < 60:
                raise ImageProcessingError(
                    "A imagem está muito pequena ou com baixa resolução. Tire uma foto mais nítida."
                )

            # Redimensiona proporcionalmente para envio rápido e nítido ao Gemini
            img_rgb.thumbnail((dimensao_maxima, dimensao_maxima), Image.Resampling.LANCZOS)
            largura_final, altura_final = img_rgb.size

            buffer_ia = BytesIO()
            img_rgb.save(buffer_ia, format="JPEG", quality=85, optimize=True)
            jpeg_bytes = buffer_ia.getvalue()

            # Gera miniatura leve para exibir junto ao resultado no navegador do celular
            img_preview = img_rgb.copy()
            img_preview.thumbnail((640, 640), Image.Resampling.LANCZOS)
            buffer_preview = BytesIO()
            img_preview.save(buffer_preview, format="JPEG", quality=78, optimize=True)
            preview_b64 = base64.b64encode(buffer_preview.getvalue()).decode("ascii")
            preview_data_uri = f"data:image/jpeg;base64,{preview_b64}"

            return ImagemProcessada(
                jpeg_bytes=jpeg_bytes,
                preview_data_uri=preview_data_uri,
                largura=largura_final,
                altura=altura_final,
            )
    except ImageProcessingError:
        raise
    except Image.DecompressionBombError as exc:
        raise ImageProcessingError(
            "A imagem enviada possui resolução excessivamente alta e não pode ser processada com segurança."
        ) from exc
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ImageProcessingError(
            "Não foi possível ler a imagem enviada. Verifique se o arquivo é uma foto válida e tente novamente."
        ) from exc
