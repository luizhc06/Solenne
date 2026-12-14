from cogs.chat import SYSTEM_PROMPT, identidade_do_autor
from cogs.search import PESQUISAR_WEB_DESCRICAO


def test_prompt_reusa_descricao_da_tool_pesquisar_web_sem_duplicar():
    """Regressao (auditoria): a explicacao de quando usar pesquisar_web tinha duas
    versoes escritas a mao - uma no SYSTEM_PROMPT e outra em PESQUISAR_WEB_DESCRICAO
    (a que a API de fato recebe, via tools.register em cogs/search.py) - e ja tinham
    divergido uma da outra. O SYSTEM_PROMPT agora reusa PESQUISAR_WEB_DESCRICAO em vez
    de reescreve-la, entao as duas nunca mais podem sair diferentes."""
    assert PESQUISAR_WEB_DESCRICAO in SYSTEM_PROMPT


def test_prompt_lista_moderacao_automatica_como_funcionalidade_real():
    """Regressao: o SYSTEM_PROMPT manda a Solenne negar qualquer coisa fora da lista de
    "funcionalidades reais", mas a moderacao automatica (flood -> apaga + timeout + DM pro
    dono, ver cogs/moderation.py e o embed de /help) e um recurso real dela. Sem aparecer
    aqui, ela podia negar em chat que modera o canal."""
    assert "moderacao automatica" in SYSTEM_PROMPT.lower()
    assert "timeout" in SYSTEM_PROMPT.lower()
    assert "dm pro dono" in SYSTEM_PROMPT.lower()


def test_prompt_lista_as_features_novas_desta_leva_como_reais():
    """Regressao (auditoria final da leva 0be6725->11a55e9): boas-vindas automatica
    (cogs/welcome.py), enquetes (cogs/polls.py: /enquete, /encerrarenquete, /enquetes) e
    nivel/XP (cogs/leveling.py: /rank, /leaderboard) foram adicionadas nesta leva mas nao
    entraram no SYSTEM_PROMPT nem no /help - exatamente o mesmo bug que o commit da98192
    corrigiu pra moderacao automatica 20 minutos antes, na mesma leva. Sem aparecer aqui,
    a Solenne nega ter essas funcionalidades reais se perguntada em chat."""
    prompt = SYSTEM_PROMPT.lower()
    assert "boas-vindas automatica" in prompt
    assert "/enquete" in prompt and "/encerrarenquete" in prompt and "/enquetes" in prompt
    assert "/rank" in prompt and "/leaderboard" in prompt


def test_prompt_emoji_restringe_so_o_texto_dela_nao_os_embeds_do_codigo():
    """Regressao (auditoria): a regra de "no maximo 1-2 emoji" fala do TEXTO que a
    Solenne escreve. Sem essa ressalva explicita, ela le como se valesse pra qualquer
    coisa que "represente a voz dela" - inclusive os embeds que o codigo monta (/help
    com um emoji por campo, cabecalhos de /noticias), que tem um padrao visual proprio
    e deliberado, nao regido por essa regra de escrita."""
    prompt = SYSTEM_PROMPT.lower()
    assert "no maximo 1 ou 2 por resposta" in prompt
    trecho = prompt[prompt.index("no maximo 1 ou 2 por resposta"):]
    assert "embeds fixos que o codigo monta" in trecho
    assert "/help" in trecho


def test_dono_e_tratado_em_segunda_pessoa():
    """Reclamacao do dono (06/09/2026): ela "nao reconhece que eu sou o dono". O ID batia
    e o prompt ja dizia isso - o que faltava era desfazer a terceira pessoa do resto do
    SYSTEM_PROMPT, que fazia ela responder "as series que o Rizu acompanha" PRO Rizu."""
    texto = identidade_do_autor(True)
    assert "VEIO do dono de verdade" in texto
    assert "segunda pessoa" in texto
    assert "Nao peca que ele prove quem e" in texto


def test_nao_dono_continua_sendo_avisado_que_nao_e():
    """A correcao nao pode virar porta de entrada: quem nao e dono continua marcado."""
    texto = identidade_do_autor(False)
    assert "NAO veio do dono" in texto
    assert "segunda pessoa" not in texto


def test_prompt_nao_afirma_que_a_lista_de_anime_e_fixa_no_codigo():
    """Ela respondeu que /anime e "uma lista fixa configurada no meu codigo". Nao e:
    cogs/anime.py consulta a conta AniList do dono na hora e le a lista "assistindo"."""
    assert "NAO e uma lista fixa" in SYSTEM_PROMPT
    assert "consulta a conta AniList do Rizu" in SYSTEM_PROMPT


def test_prompt_lista_comandos_de_emoji_e_figurinha_como_reais():
    """Regressao: /addemoji, /removeemoji, /addfigurinha e /removefigurinha
    (cogs/admin.py) foram adicionados mas, se nao entrarem no SYSTEM_PROMPT, a Solenne
    nega ter essas funcionalidades reais se perguntada em chat - mesmo bug que o teste
    acima (test_prompt_lista_as_features_novas_desta_leva_como_reais) cobre pra outra
    leva de comandos."""
    prompt = SYSTEM_PROMPT.lower()
    assert "/addemoji" in prompt
    assert "/removeemoji" in prompt
    assert "/addfigurinha" in prompt
    assert "/removefigurinha" in prompt


def test_prompt_lista_todo_slash_command_registrado():
    """O prompt manda ela negar o que nao estiver na lista, entao comando novo fora dela
    vira "nao tenho essa funcao" no chat (ja aconteceu com enquete, emoji e /youtube)."""
    import importlib
    import re

    from bot import EXTENSIONS

    faltando = [
        cmd.name
        for ext in EXTENSIONS
        for obj in vars(importlib.import_module(ext)).values()
        for cmd in getattr(obj, "__cog_app_commands__", ())
        if not re.search(rf"/{cmd.name}\b", SYSTEM_PROMPT)
    ]
    assert not faltando, f"fora do SYSTEM_PROMPT: {faltando}"


def test_prompt_conhece_o_conversor_de_links():
    """13/12/2026: perguntaram do embed do Instagram e ela disse que nao tinha essa funcao."""
    assert "Instagram" in SYSTEM_PROMPT


class _Anexo:
    def __init__(self, filename, content_type):
        self.filename, self.content_type = filename, content_type


class _Msg:
    def __init__(self, content="", attachments=()):
        self.content, self.attachments = content, list(attachments)


def test_resposta_a_video_leva_o_anexo_pro_modelo():
    """13/12/2026: responderam a um video com "da pra virar gif?" e ela disse que nao
    tinha nada anexado - o modelo so recebia o texto de quem a chamou."""
    from cogs.chat import descrever_anexos_e_links

    bloco = descrever_anexos_e_links(_Msg("olha isso", [_Anexo("clip.mp4", "video/mp4")]), "respondida")
    assert "clip.mp4 (video/mp4)" in bloco
    assert 'texto: "olha isso"' in bloco


def test_resposta_a_link_do_instagram_ja_traz_o_link_de_embed():
    from cogs.chat import descrever_anexos_e_links

    bloco = descrever_anexos_e_links(_Msg("https://www.instagram.com/reel/abc/"), "respondida")
    assert "kkinstagram.com/reel/abc/" in bloco


def test_mensagem_sem_nada_nao_gera_bloco():
    from cogs.chat import descrever_anexos_e_links

    assert descrever_anexos_e_links(_Msg(""), "respondida") == ""
    assert descrever_anexos_e_links(_Msg("so texto"), "nesta", com_texto=False) == ""
