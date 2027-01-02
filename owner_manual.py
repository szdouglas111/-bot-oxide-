"""Manual do dono (só Douglas): ensina a mexer no bot.

Determinístico, sem IA: quando o DONO pergunta como faz algo no bot
(ex.: "como adiciono o Athena?", "esqueci o comando"), responde o
passo a passo curto com o comando pronto pra copiar. Cliente comum
nunca recebe isto — quem chama confere is_admin antes, e as funções
daqui também recebem o flag e devolvem None pra não-dono.

No grupo, comando admin não é exposto: o dono é mandado pro privado.
"""
import re
import unicodedata

import delivery_files


def _norm(text: str) -> str:
    t = unicodedata.normalize("NFKD", (text or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


# ---------------- textos do manual (curtos, comando copiável) ----------------

_GERAL = """👑 MANUAL DO DONO — Douglas, é só perguntar "como faço...?" aqui no privado que eu te ensino. Atalhos:

📦 Ver estoque: /estoque
💵 Saldo dos fornecedores: /saldo (ou pergunta aqui "qual é o saldo do Aqua?" / "qual é o saldo do MultiPanel?")
🔌 Aqua (saldo da carteira e venda automatica teste/24h/7d/15d/30d + contas level): /aqua
🌐 MultiPanel (saldo, produtos e venda automatica Athena Android/iPhone + certificado + outros jogos): /multipanel\n🎮 Menu do cliente separado por plataforma: /start > 🤖 Android (Aqua root, Athena sem root, outros jogos Android) ou 🍎 iPhone (Athena/Ultima iOS, certificado, outros jogos iPhone); atalhos /android, /iphone, /outrosjogos. Outros jogos: venda automatica pelo saldo do MultiPanel; estoque manual opcional com /addkey PLANO SUA-KEY (planos no /estoque)
🔑 Adicionar key: /addkey PLANO SUA-KEY
   Planos: teste, 24h, 7d, 15d, 30d
🤖 Athena Android sem root: /addkey aa1 SUA-KEY (aa7 = 7 dias, aa30 = 30 dias)
🍎 iPhone: /addkey athena1 SUA-KEY · /addkey ultima1 SUA-KEY · /addkey certificado CODIGO
📧 Gmail: /addkey gmail EMAIL:SENHA · vários: /addlote + lista
🗑️ Tirar a última adicionada: /removerultima PLANO · várias de uma vez: /removerultima PLANO QUANTIDADE (ex.: /removerultima gmail 2)
🔑 Pegar 1 key do estoque pra ti (tira do estoque e te manda a key aqui no privado): /pegar PLANO (ex.: /pegar aqua30 = Aqua 30 dias; sem plano, /pegar lista o estoque)
🧠 Ensinar a IA: /ensinar texto (ou prints com legenda /ensinar)
📚 Ver ensinamentos: /ensinamentos · tirar: /desensinar NUMERO
🤝 Revendedor: /solicitacoes · /revendedores · /revendedor_add ID · /revendedor_remove ID
📊 Vendas 24h: /resumo · testar IA: /ia
📣 Painel dos divulgadores, só pra ti (total a pagar na semana, ranking de quem mais trouxe cliente novo, quem ainda não escolheu desconto/dinheiro e quem não vendeu): /divulgadores
📣 Postar no grupo: /postdiario · /tabelahoje · /anuncioiphone
📦 Aplicativos dos mods (salvar/ver o que falta): /apps — manda o arquivo aqui no privado com a legenda do mod (ex.: drip, athena android); vídeo: legenda + video

⚠️ Key, Gmail e token só aqui no privado — nunca no grupo.
💰 Mudar preço ou botão: pede pra Muse subir (não tem comando pra isso)."""

_ATHENA_ANDROID = """🤖 Adicionar Athena Android (sem root), Douglas:
1) Compra a key no painel
2) Aqui no privado, manda um destes (troca SUA-KEY pela key comprada):
/addkey aa1 SUA-KEY
/addkey aa7 SUA-KEY
/addkey aa30 SUA-KEY
(aa1 = 1 dia, aa7 = 7 dias, aa30 = 30 dias)
3) Confere se entrou: /estoque
⚠️ Só aqui no privado, nunca manda key no grupo."""

_IPHONE = """🍎 Adicionar mod de iPhone, Douglas:
Athena iOS (1/7/30 dias):
/addkey athena1 SUA-KEY
/addkey athena7 SUA-KEY
/addkey athena30 SUA-KEY
Ultima iOS (1/7/30 dias):
/addkey ultima1 SUA-KEY
/addkey ultima7 SUA-KEY
/addkey ultima30 SUA-KEY
Certificado GBOX/ESIGN:
/addkey certificado CODIGO
Depois confere: /estoque
⚠️ Só aqui no privado, nunca manda key no grupo."""

_KEY_AQUA = """🔑 Key AQUA (root), Douglas:
Venda automatica ligada: com saldo na carteira Aqua (vê em /aqua) o bot compra e entrega sozinho, sem repor estoque na mao. /addkey continua valendo como reserva manual.
Adicionar na mao:
Manda aqui no privado, trocando PLANO e SUA-KEY:
/addkey PLANO SUA-KEY
Planos: teste, 24h, 7d, 15d, 30d
Exemplo: /addkey 7d SUA-KEY
💡 Pode colar o texto inteiro do fornecedor depois do plano que eu extraio só a key e guardo o Gmail bônus junto.
Depois confere: /estoque
⚠️ Só aqui no privado, nunca manda key no grupo."""

_GMAIL = """📧 Adicionar Gmail, Douglas:
Um só:
/addkey gmail EMAIL:SENHA
Vários de uma vez: manda /addlote e cola a lista inteira (um EMAIL:SENHA ou EMAIL|SENHA por linha).
O lote de 10 sai desse mesmo estoque, não adiciona separado.
Depois confere: /estoque
⚠️ Só aqui no privado, nunca manda Gmail/senha no grupo."""

_ESTOQUE = """📦 Mexer no estoque, Douglas:
Ver quanto tem de cada plano: /estoque
Adicionar key: /addkey PLANO SUA-KEY
Tirar a última que entrou (errou?): /removerultima PLANO
Várias de uma vez: /removerultima PLANO QUANTIDADE
Exemplos: /removerultima aa1 · /removerultima gmail 2
Pegar 1 key do estoque pra ti (sai do estoque e vem pra ti): /pegar PLANO (ex.: /pegar aqua30)
Planos: teste, 24h, 7d, 15d, 30d, gmail, aa1/aa7/aa30, athena1/7/30, ultima1/7/30, certificado + outros jogos (nomes no /estoque)"""

_REMOVER = """🗑️ Tirar key do estoque, Douglas:
Remove a ÚLTIMA que entrou naquele plano:
/removerultima PLANO
Pra tirar várias de uma vez, põe a quantidade no final:
/removerultima PLANO QUANTIDADE
Exemplos: /removerultima teste · /removerultima aa1 · /removerultima gmail 2
Se a key tinha Gmail bônus pareado, ele sai junto.
Depois confere: /estoque"""

_PEGAR = """🔑 Pegar key do estoque pra ti, Douglas:
Manda aqui no privado:
/pegar PLANO
Exemplos: /pegar aqua30 (Aqua 30 dias) · /pegar aqua7 · /pegar aqua15 · /pegar aqua1 (24h) · /pegar teste · /pegar gmail · /pegar aa30 · /pegar athena30 · /pegar ultima30 · /pegar certificado
Ele tira 1 key daquele plano do estoque manual (o Gmail bônus pareado sai junto) e te manda a key aqui no privado, com quantas restaram.
Sem plano, /pegar lista o que tem em estoque.
⚠️ Só aqui no privado, nunca no grupo."""

_ENSINAR = """🧠 Ensinar a IA, Douglas:
Por texto: /ensinar e o texto que ela deve aprender
Por print: manda a foto aqui no privado com a legenda /ensinar
Muitos prints: álbuns seguidos de até 10 fotos, cada um com legenda /ensinar — junto até 50 prints num ensinamento só. Espera eu confirmar que aprendi.
Encaminhar post de outro canal aqui no privado também ensina sozinho.
Ver tudo: /ensinamentos
Tirar um: /desensinar NUMERO
Repetido eu não salvo de novo, te aviso o número que já existe."""

_REVENDEDOR = """🤝 Revendedores, Douglas:
Ver quem pediu pra ser revendedor: /solicitacoes
(aprova/recusa nos botões; aprovado compra o pacote de entrada de R$ 179,60 pra liberar)
Ver revendedores atuais: /revendedores
Liberar direto (sem pacote): /revendedor_add ID
Tirar revendedor: /revendedor_remove ID
(ID = número do Telegram da pessoa)"""

_POSTAR = """📣 Postar no grupo, Douglas (manda aqui no privado):
Post do dia agora: /postdiario
Tabela iOS de hoje: /tabelahoje
Anúncio iPhone: /anuncioiphone
Anúncio Cry4me: /anunciocry4me
Anúncio Magic: /anunciomagic
Se eu disser que o grupo não está salvo: manda /grupoaqui no grupo, no tópico geral, e tenta de novo."""

_VIDEO = """📦 Aplicativos e vídeos de entrega, Douglas:
Pra salvar o aplicativo de um mod: manda o arquivo aqui no meu privado com a legenda simples do mod. Eu respondo "salvo" e ele passa a ir junto de toda key daquele mod (key, aplicativo, tutorial ARCANJO MOD e vídeo).
Vídeo de instalação: manda o vídeo com a mesma legenda + video (ex.: drip video).
Ver o que já está salvo e o que falta: /apps
Legendas (uma por mod):
""" + delivery_files.caption_list_text() + """
Tracex Kernel iPhone: legenda tracex, só o arquivo IPA non-jailbreak (iOS 14 até 27.2.1). O arquivo .tipa é só jailbreak, não manda esse.
AQUA Menu: legenda aqua. Ele atualiza seguido, então quando sair versão nova manda de novo com a legenda aqua pra trocar.
Arquivo sem legenda eu tento reconhecer pelo nome (KernelSU, DirtyFrag, AquaTempSU, root-my-android, Zygisk-Next, spooferfixautoban.zip). Vídeo sem legenda continua sendo o da entrega Aqua.
Mod que ainda não tem aplicativo salvo: o cliente recebe o canal de arquivos e qual arquivo procurar, sem promessa — salva o arquivo aqui que ele passa a receber direto."""

_RESUMO = """📊 Ver como está a loja, Douglas:
Vendas das últimas 24h + estoque: /resumo
Estoque detalhado: /estoque
Testar se a IA está respondendo: /ia"""

_PRECO = """💰 Mudar preço ou botão, Douglas:
Isso não tem comando aqui — quem sobe é a Muse, com teu "pode subir".
Me fala o preço novo que eu passo pra ela conferir botão, Pix e IA de uma vez, pra não ficar preço velho em nenhum lugar."""

_GRUPO = ("👑 Douglas, isso é comando de dono — não exponho aqui no grupo. "
          "Me chama no privado (@oultimooxide_bot) e pergunta de novo, "
          "ou manda /manual lá, que eu te ensino passo a passo. 👊")

# Ordem importa: tópicos específicos antes dos genéricos.
_TOPICS = (
    (("athena android", "aa1", "aa7", "aa30", "sem root", "android sem"),
     _ATHENA_ANDROID),
    (("iphone", "ios", "ultima", "certificado", "gbox", "esign"),
     _IPHONE),
    (("gmail", "addlote", "lote de gmail", "lote gmail"), _GMAIL),
    (("ensinar", "ensinamento", "desensinar", "aprender", "aprende"),
     _ENSINAR),
    (("revendedor", "revenda", "solicitac"), _REVENDEDOR),
    (("pegar", "pega uma key", "key pra mim", "tirar do estoque pra mim"),
     _PEGAR),
    (("remover", "tirar a ultima", "tirar ultima", "apagar key",
      "excluir key", "removerultima"), _REMOVER),
    (("postar", "post diario", "postdiario", "tabela", "anuncio",
      "anunciar"), _POSTAR),
    (("apps", "aplicativo", "legenda", "arquivo de entrega",
      "trocar o arquivo", "apk de entrega", "video de instalacao",
      "video"), _VIDEO),
    (("resumo", "vendas", "quanto vendi", "testar a ia", "testar ia"),
     _RESUMO),
    (("preco", "mudar valor", "trocar valor", "aumentar", "baixar o"),
     _PRECO),
    (("athena", "mod athena"), _ATHENA_ANDROID),
    (("estoque",), _ESTOQUE),
    (("key", "chave", "aqua", "addkey"), _KEY_AQUA),
)

# Jeitos de o dono pedir ajuda pra mexer no bot.
_ASK_PATTERNS = (
    r"\bcomo (eu )?(faco|adiciono|ponho|coloco|mexo|adiciona|coloca|poe|troco|mudo|removo|tiro|posto|vejo|libero|boto|bota|insiro|insere|cadastro|cadastra|guardo|guarda|reponho|repoe|registro|registra|lanco|lanço|pego|pegar|retiro)\b",
    r"\bcomo (que )?(eu )?(faco|adiciono|ponho|coloco|mexo|troco|mudo|boto|insiro)\b",
    r"\bonde (eu )?(coloco|ponho|adiciono|boto)\b",
    r"\bqual (o )?comando (pra|para)\b",
    r"\bme ensina\b", r"\bensina (ai|aqui|como)\b",
    r"\besqueci\b", r"\bnao lembro\b", r"\bqual (e )?o comando\b",
    r"\bmanual\b", r"\bajuda ?dono\b", r"\bcomandos? (do|de) (dono|admin)\b",
    r"\bcomo mexer\b", r"\bcomo uso\b", r"\bcomo funciona o bot\b",
    r"\bo que (eu )?posso fazer\b",
)


def owner_manual_reply(text: str, is_owner: bool,
                       chat_type: str = "private") -> str | None:
    """Resposta do manual do dono, ou None se não é pedido do dono.

    Só o dono (is_owner) recebe; cliente comum = None sempre.
    No grupo, dono recebe só o aviso pra chamar no privado.
    """
    if not is_owner:
        return None
    low = _norm(text)
    if not low.strip() or low.strip().startswith("/"):
        return None
    if not any(re.search(p, low) for p in _ASK_PATTERNS):
        return None
    if chat_type != "private":
        return _GRUPO
    for words, answer in _TOPICS:
        if any(w in low for w in words):
            return answer
    return _GERAL


def owner_manual_command(is_owner: bool,
                         chat_type: str = "private") -> str | None:
    """/manual e /ajudadono: só dono; no grupo, só o aviso do privado."""
    if not is_owner:
        return None
    if chat_type != "private":
        return _GRUPO
    return _GERAL
