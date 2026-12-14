import asyncio
import logging
import tempfile
from pathlib import Path

import json

import discord
from discord import app_commands
from discord.ext import commands

import tools
from utils import thinking_embed, safe_edit_original

log = logging.getLogger("hermes-bot")

FFMPEG_TIMEOUT_SECONDS = 90
# Anexo maior que isso nem baixa - poupa disco/tempo num arquivo que quase certo
# nao ia caber de volta no Discord de qualquer jeito.
MAX_INPUT_BYTES = 100 * 1024 * 1024
# Fallback pra quando o comando roda fora de um guild (nao deveria acontecer, o
# bot trava em um unico servidor - ver ALLOWED_GUILD_ID - mas guild.filesize_limit
# e a fonte de verdade real quando disponivel).
DEFAULT_FILESIZE_LIMIT = 10 * 1024 * 1024

AUDIO_CODECS = {"mp3": "libmp3lame", "wav": "pcm_s16le", "m4a": "aac"}



class FFmpegError(Exception):
    pass


def build_gif_filter(fps: int, width: int, imagem: bool = False) -> str:
    """Cadeia de filtros do ffmpeg compartilhada pelas duas passadas do GIF -
    funcao pura pra poder testar sem invocar o ffmpeg de verdade."""
    # fps= numa imagem parada descarta o unico quadro e a paleta sai vazia (ffmpeg 7).
    escala = f"scale={width}:-1:flags=lanczos"
    return escala if imagem else f"fps={fps},{escala}"


def build_palettegen_cmd(input_path: str, palette_path: str, filter_str: str, duration: float) -> list[str]:
    return [
        "-t", str(duration), "-i", input_path,
        "-vf", f"{filter_str},palettegen=stats_mode=diff",
        palette_path,
    ]


def build_paletteuse_cmd(input_path: str, palette_path: str, output_path: str, filter_str: str, duration: float) -> list[str]:
    return [
        "-t", str(duration), "-i", input_path, "-i", palette_path,
        "-filter_complex", f"{filter_str}[x];[x][1:v]paletteuse=dither=bayer",
        output_path,
    ]


def build_audio_extract_cmd(input_path: str, output_path: str, fmt: str) -> list[str]:
    codec = AUDIO_CODECS[fmt]
    cmd = ["-i", input_path, "-vn", "-acodec", codec]
    if fmt == "mp3":
        cmd += ["-b:a", "128k"]
    cmd.append(output_path)
    return cmd


async def _run_ffmpeg(args: list[str]) -> None:
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    try:
        _, stderr = await asyncio.wait_for(proc.communicate(), timeout=FFMPEG_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise FFmpegError("o ffmpeg demorou demais e foi cancelado")
    if proc.returncode != 0:
        # Corta o stderr - ffmpeg as vezes despeja bastante coisa, e so o fim
        # costuma ter a linha de erro real.
        raise FFmpegError(stderr.decode(errors="replace")[-800:])


def guild_filesize_limit(interaction: discord.Interaction) -> int:
    if interaction.guild is not None:
        return interaction.guild.filesize_limit
    return DEFAULT_FILESIZE_LIMIT


async def _validate_attachment(
    interaction: discord.Interaction, video: discord.Attachment, aceita_imagem: bool = False
) -> str | None:
    """Devolve uma mensagem de erro amigavel, ou None se o anexo parece valido."""
    tipos = ("video/", "image/") if aceita_imagem else ("video/",)
    if video.content_type and not video.content_type.startswith(tipos):
        o_que = "video nem imagem" if aceita_imagem else "video"
        return f"Isso ai parece ser `{video.content_type}`, nao {o_que}. Anexa o arquivo certo."
    if video.size > MAX_INPUT_BYTES:
        mb = MAX_INPUT_BYTES // (1024 * 1024)
        return f"Esse video tem mais de {mb}MB, nao vou nem tentar baixar. Manda um menor."
    return None


async def gerar_gif(anexo: discord.Attachment, pasta: str, duracao: int = 8, fps: int = 12, largura: int = 480) -> str:
    """Baixa o anexo e converte em GIF dentro de `pasta`. Usado pelo /paragif e pelo chat."""
    entrada = str(Path(pasta) / f"input{Path(anexo.filename).suffix or '.mp4'}")
    paleta = str(Path(pasta) / "palette.png")
    saida = str(Path(pasta) / "output.gif")
    await anexo.save(entrada)
    filtro = build_gif_filter(fps, largura, imagem=(anexo.content_type or "").startswith("image/"))
    await _run_ffmpeg(build_palettegen_cmd(entrada, paleta, filtro, duracao))
    await _run_ffmpeg(build_paletteuse_cmd(entrada, paleta, saida, filtro, duracao))
    return saida


class VideoToolsCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    # Imagem tambem: vira GIF de um quadro so, pra poder favoritar no seletor de GIFs do Discord.
    @app_commands.command(name="paragif", description="Converte um video ou imagem anexado em GIF")
    @app_commands.rename(video="arquivo")
    @app_commands.describe(
        video="O video ou a imagem",
        duracao="Segundos do inicio do video a converter (padrao 8)",
        fps="Quadros por segundo do GIF (padrao 12)",
        largura="Largura do GIF em pixels (padrao 480)",
    )
    async def paragif(
        self,
        interaction: discord.Interaction,
        video: discord.Attachment,
        duracao: app_commands.Range[int, 2, 20] = 8,
        fps: app_commands.Range[int, 4, 20] = 12,
        largura: app_commands.Range[int, 120, 640] = 480,
    ):
        erro = await _validate_attachment(interaction, video, aceita_imagem=True)
        if erro:
            await interaction.response.send_message(erro, ephemeral=True)
            return

        await interaction.response.send_message(
            embed=thinking_embed("🎞️ Convertendo pra GIF...")
        )

        try:
            with tempfile.TemporaryDirectory() as tmp:
                output_path = await gerar_gif(video, tmp, duracao, fps, largura)

                size = Path(output_path).stat().st_size
                limit = guild_filesize_limit(interaction)
                if size > limit:
                    await safe_edit_original(
                        interaction,
                        content=(
                            f"O GIF ficou com {size / 1024 / 1024:.1f}MB, passou do limite deste servidor "
                            f"({limit / 1024 / 1024:.0f}MB). Tenta com `duracao`, `fps` ou `largura` menores."
                        ),
                        embed=None,
                    )
                    return

                # Envio direto (nao safe_edit_original): o fallback do helper pra token
                # expirado so repassa content/embeds/view, nao attachments - usar ele
                # aqui derrubaria o GIF em silencio se o token tivesse expirado.
                await interaction.edit_original_response(
                    content=None, embed=None,
                    attachments=[discord.File(output_path, filename="convertido.gif")],
                )
        except FFmpegError:
            log.exception("Erro do ffmpeg ao converter %s pra GIF", video.filename)
            await safe_edit_original(
                interaction,
                content="Deu erro ao converter esse video pra GIF. Confere se o arquivo nao esta corrompido.",
                embed=None,
            )
        except discord.HTTPException:
            log.exception("Erro ao baixar/enviar anexo em /paragif")
            await safe_edit_original(
                interaction, content="Deu erro baixando ou mandando o arquivo, tenta de novo.", embed=None
            )

    @app_commands.command(name="extrairaudio", description="Extrai o audio de um video anexado")
    @app_commands.describe(video="O arquivo de video", formato="Formato do audio de saida")
    @app_commands.choices(formato=[
        app_commands.Choice(name="mp3", value="mp3"),
        app_commands.Choice(name="wav", value="wav"),
        app_commands.Choice(name="m4a", value="m4a"),
    ])
    async def extrairaudio(
        self,
        interaction: discord.Interaction,
        video: discord.Attachment,
        formato: app_commands.Choice[str] = None,
    ):
        fmt = formato.value if formato else "mp3"

        erro = await _validate_attachment(interaction, video)
        if erro:
            await interaction.response.send_message(erro, ephemeral=True)
            return

        await interaction.response.send_message(
            embed=thinking_embed("🎧 Extraindo o audio...")
        )

        try:
            with tempfile.TemporaryDirectory() as tmp:
                input_path = str(Path(tmp) / f"input{Path(video.filename).suffix or '.mp4'}")
                output_path = str(Path(tmp) / f"output.{fmt}")

                await video.save(input_path)
                await _run_ffmpeg(build_audio_extract_cmd(input_path, output_path, fmt))

                size = Path(output_path).stat().st_size
                limit = guild_filesize_limit(interaction)
                if size > limit:
                    await safe_edit_original(
                        interaction,
                        content=(
                            f"O audio ficou com {size / 1024 / 1024:.1f}MB, passou do limite deste servidor "
                            f"({limit / 1024 / 1024:.0f}MB). Tenta um video mais curto."
                        ),
                        embed=None,
                    )
                    return

                # Envio direto - ver comentario equivalente em /paragif sobre attachments
                # nao passarem pelo fallback do safe_edit_original.
                await interaction.edit_original_response(
                    content=None, embed=None,
                    attachments=[discord.File(output_path, filename=f"audio.{fmt}")],
                )
        except FFmpegError:
            log.exception("Erro do ffmpeg ao extrair audio de %s", video.filename)
            await safe_edit_original(
                interaction,
                content="Deu erro ao extrair o audio desse video. Confere se o arquivo nao esta corrompido.",
                embed=None,
            )
        except discord.HTTPException:
            log.exception("Erro ao baixar/enviar anexo em /extrairaudio")
            await safe_edit_original(
                interaction, content="Deu erro baixando ou mandando o arquivo, tenta de novo.", embed=None
            )



def _escolher_anexo(anexos) -> discord.Attachment | None:
    """O primeiro video ou imagem: a mensagem de quem pediu vem antes da respondida."""
    for a in anexos:
        if (a.content_type or "").startswith(("video/", "image/")):
            return a
    return None


@tools.register(
    name="converter_em_gif",
    description=(
        "Converte em GIF o video ou a imagem anexado na mensagem atual ou na mensagem a que a "
        "pessoa respondeu, e manda o GIF no canal. Use quando pedirem pra transformar isso em "
        "GIF. Imagem parada vira GIF de um quadro so (bom pra favoritar no Discord)."
    ),
    parameters={"type": "object", "properties": {}},
)
async def tool_converter_em_gif() -> tools.ToolResult:
    ctx = tools.current_context()
    anexo = _escolher_anexo(ctx.anexos if ctx else ())
    if ctx is None or ctx.canal is None or anexo is None:
        return tools.ToolResult(json.dumps({"erro": "nao tem video nem imagem anexado nesta mensagem nem na respondida"}))
    if anexo.size > MAX_INPUT_BYTES:
        return tools.ToolResult(json.dumps({"erro": f"arquivo maior que {MAX_INPUT_BYTES // (1024 * 1024)}MB"}))
    try:
        with tempfile.TemporaryDirectory() as tmp:
            saida = await gerar_gif(anexo, tmp)
            limite = getattr(getattr(ctx.canal, "guild", None), "filesize_limit", DEFAULT_FILESIZE_LIMIT)
            if Path(saida).stat().st_size > limite:
                return tools.ToolResult(json.dumps({"erro": "o GIF passou do limite de tamanho do servidor; sugira o /paragif com duracao ou largura menores"}))
            await ctx.canal.send(file=discord.File(saida, filename=f"{Path(anexo.filename).stem or 'convertido'}.gif"))
    except FFmpegError:
        log.exception("Erro do ffmpeg ao converter %s pra GIF pelo chat", anexo.filename)
        return tools.ToolResult(json.dumps({"erro": "o arquivo nao converteu, pode estar corrompido"}))
    return tools.ToolResult(json.dumps({"ok": True, "gif_enviado_no_canal": anexo.filename}, ensure_ascii=False))


async def setup(bot: commands.Bot):
    await bot.add_cog(VideoToolsCog(bot))
