"""Post diário no grupo do Telegram (tópico geral) do O ÚLTIMO OXIDE.

Todo dia a partir das 10:00 (America/Sao_Paulo, UTC-3 como no resto do
bot) posta uma mensagem curta de vendas, sorteando entre as 3 mensagens exatas que o Douglas
mandou em 2026-12-17 (verbatim; link do bot no fim, exceto a de contas Oxide, que direciona ao WhatsApp do Douglas). O destino é o chat_id já salvo em receipts.json (mesmo grupo do
tópico Comprovante), postado SEM message_thread_id, ou seja, no tópico
geral. Se ainda não houver grupo salvo, o bot aprende o grupo quando vê
mensagem nele ou quando o admin manda /grupoaqui no grupo, e avisa o
Douglas no privado (uma vez por dia) enquanto não estiver configurado.

Estado em daily_post.json no DATA_DIR: group_chat_id, last_posted_date
(evita duplicar em restart/redeploy) e last_notified_date.
Admin pode forçar o post de hoje com /postdiario.

Além do texto, posta 1x/dia a tabela de preço iOS (imagem em assets/),
alternando ATHENA e ULTIMA por dia (paridade da data, persistida em
last_table_date/last_table_key p/ não duplicar em restart). Admin força
a tabela de hoje com /tabelahoje. Falha da imagem avisa o Douglas no
privado e não quebra o texto diário (e vice-versa).
"""
import json
import logging
import os
import random
from datetime import datetime, timedelta, timezone

import receipts
from config import ADMIN_TELEGRAM_ID, DATA_DIR

log = logging.getLogger("oultimooxide-daily-post")

STATE_FILE = os.path.join(DATA_DIR, "daily_post.json")
BOT_LINK = "https://t.me/oultimooxide_bot"
WHATSAPP_LINK = "https://wa.me/5549999617665"  # Douglas, contas Oxide level
POST_HOUR = 10  # America/Sao_Paulo
BR_TZ = timezone(timedelta(hours=-3))
ASSETS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "assets")
# Só os mods iOS que o Douglas vende: ATHENA e ULTIMA.
TABLES = [
    ("athena", "ATHENA OXIDE", "tabela-athena-ios.png"),
    ("ultima", "ULTIMA OXIDE", "tabela-ultima-ios.png"),
]


def _load() -> dict:
    try:
        with open(STATE_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save(state: dict) -> None:
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh)
    os.replace(tmp, STATE_FILE)


def remember_group(chat_id: int) -> None:
    """Guarda o grupo oficial quando o bot vê mensagem nele."""
    if not chat_id or chat_id > 0:
        return
    state = _load()
    if state.get("group_chat_id") != chat_id:
        state["group_chat_id"] = chat_id
        _save(state)


def group_chat_id() -> int | None:
    state = _load()
    chat_id = state.get("group_chat_id") or receipts.load().get("chat_id")
    try:
        return int(chat_id) if chat_id else None
    except (TypeError, ValueError):
        return None


MESSAGES = [
    '🔥🚀 COMECE O WIPE DO JEITO CERTO! 🚀🔥\n\n🔑 Garanta já sua KEY MENSAL e venha conhecer o MOD do Último Oxide Cheats! 💥 Prepare-se para o próximo wipe e confira nossos planos!\n\n⚡ Não deixe para última hora! 📩 Chama no privado, adquira sua Key e saiba mais!\n\n💣 Último Oxide Cheats — sua próxima experiência começa aqui!',
    '🔥 AQUA MENU — OXIDE 🔥\n\n⚡ LISTA COMPLETA DE RECURSOS\n\n👁️ 1. VISUAIS (ESP)\n\n- 🦴 Esqueleto 3D\n- 🎨 Cor ao ficar visível\n- 👤 Nomes dos jogadores\n- 📍 Linhas (Tracer)\n- 🔫 Arma na mão (ícone)\n- 😴 Mostrar jogadores dormindo\n- 🚫 Ignorar aliados\n\n🤖 2. BOTS E ANIMAIS\n\n- 🤖 ESP Bots e Cientistas\n- 🐺 ESP Animais Selvagens\n\n📡 3. ALERTAS E RADAR\n\n- 🎯 Alerta de Mira Inimiga\n- 🗺️ Mini-Radar (Mapa 2D)\n\n🎒 4. ITENS E RECURSOS\n\n- 💣 ESP C4 e Bazooka (7 cores)\n- 🛡️ ESP Armadura e Mochila (5 itens)\n- 💀 Cadáver Inimigo (Caveira)\n- 🌿 Cânhamo\n- 🍄 Cogumelo\n- 🍒 Cereja (Baga)\n- 🎃 Abóbora\n- 🎒 Itens Caídos (Mochila)\n- 🔑 Cartão-chave e Piñata\n\n🎯 5. MIRA (AIM)\n\n- 🎯 Aim por memória\n- 🔮 Bala Mágica (Magic Bullet)\n- 🔫 Tiro Automático\n- ⏱️ Stop Time\n\n⚙️ Prioridade de Alvo\n\n- 🎯 Aim no Inimigo Mais Próximo\n- 👁️ Aim Só em Alvos Visíveis\n- ⚔️ Priorizar Inimigo que Mira em Você\n- 🎯 Zona de Tiro Automático (FOV do Magic)\n\n⏱️ Stop Time\n\n- Ativar Stop Time\n- Alcance do Auto Stop Time\n- Alcance de Aim do Stop Time\n- 👊 Magic Melee (Golpe Silencioso na Cabeça)\n- 📏 Alcance Extra\n\n🎯 Balística\n\n- 🚀 Antecipação (Alvo + Movimento Próprio)\n- 📉 Compensação de Queda\n\n🌾 6. AUTO FARM\n\n🪨 Coleta Automática de Recursos\n\n- Enxofre\n- Metal\n- Pedra\n- Madeira\n\n🔄 Movimento e Respawn Automáticos\n\n- Respawn Automático\n- Movimento Automático até Minério / Árvore\n\n🔁 Loop de EXP\n\n- Suicídio com Machado Quebrado\n- Respawn\n\n🎮 CONTROLES\n\n- 🔫 ATIRAR ou ESPAÇO: atirar\n- 🎯 ADS ou Z: mirar\n- 🔄 R: recarregar\n- 🎵 M: música\n\n🔥 AQUA MENU — RECURSOS E CONFIGURAÇÕES PARA OXIDE',
    '🚨💎 𝐔́𝐋𝐓𝐈𝐌𝐎 𝐎𝐗𝐈𝐃𝐄 𝐂𝐇𝐄𝐀𝐓𝐒 💎🚨\n\n🔥 CONTA PARA OXIDE DISPONÍVEIS! 🔥\n\n🎮 Vários níveis disponíveis!\n💰 Preços acessíveis!\n⚡ Compra rápida e atendimento no privado!\n\n👀 Tá procurando uma conta? Aqui pode estar a sua!\n\n📩 CHAMA NO WHATSAPP E GARANTE A SUA!\n\n💎🔥 Não perde tempo, aproveita!\n\n✨ 𝐔́𝐋𝐓𝐈𝐌𝐎 𝐎𝐗𝐈𝐃𝐄 𝐂𝐇𝐄𝐀𝐓𝐒 ✨',
]


def message_for(day=None) -> str:
    """Sorteia uma das 3 mensagens do Douglas; link completo no fim.

    A mensagem de contas Oxide level direciona ao WhatsApp do Douglas
    (conta level não é vendida no bot); as outras levam ao bot.
    """
    text = random.choice(MESSAGES)
    if "CONTA PARA OXIDE" in text:
        if WHATSAPP_LINK not in text:
            text = text.rstrip() + "\n\n📲 Chama no WhatsApp: " + WHATSAPP_LINK
    elif BOT_LINK not in text:
        text = text.rstrip() + "\n\n" + BOT_LINK
    return text


async def _notify_admin(bot, state: dict, text: str, today: str,
                        field: str = "last_notified_date") -> None:
    if state.get(field) == today or not ADMIN_TELEGRAM_ID:
        return
    state[field] = today
    _save(state)
    try:
        await bot.send_message(chat_id=int(ADMIN_TELEGRAM_ID), text=text)
    except Exception:
        log.exception("Falha ao avisar admin sobre post diário")


async def post_now(bot, force: bool = False) -> tuple[bool, str]:
    """Posta a mensagem de hoje no grupo geral. Retorna (ok, motivo)."""
    now_br = datetime.now(BR_TZ)
    today = now_br.date().isoformat()
    state = _load()
    if not force and state.get("last_posted_date") == today:
        return False, "já postado hoje"
    chat_id = group_chat_id()
    if not chat_id:
        await _notify_admin(
            bot, state,
            "⚠️ Post diário do grupo: ainda não sei qual é o grupo. "
            "Manda /grupoaqui dentro do grupo (tópico geral) que eu "
            "passo a postar todo dia às 10h.", today)
        return False, "grupo não configurado"
    try:
        await bot.send_message(chat_id=chat_id,
                               text=message_for(now_br.date()))
    except Exception:
        log.exception("Falha no post diário do grupo")
        await _notify_admin(
            bot, state,
            "⚠️ Não consegui postar a mensagem diária no grupo. "
            "Confere se o bot continua admin do grupo e manda "
            "/grupoaqui no tópico geral.", today)
        return False, "falha ao enviar"
    state = _load()
    state["group_chat_id"] = chat_id
    state["last_posted_date"] = today
    _save(state)
    return True, "postado"


def table_for(day) -> tuple[str, str, str]:
    """Tabela do dia: alterna ATHENA/ULTIMA pela paridade da data."""
    return TABLES[day.toordinal() % len(TABLES)]


def table_caption(label: str) -> str:
    return (f"🍎 {label} iOS — O ÚLTIMO OXIDE CHEATS\n"
            "1 dia R$ 14,90 · 7 dias R$ 54,90 · 30 dias R$ 99,90\n"
            "🔐 Certificado GBOX/ESIGN: R$ 29,90\n"
            f"Comprar: {BOT_LINK}")


async def post_table_now(bot, force: bool = False) -> tuple[bool, str]:
    """Posta a tabela iOS de hoje (imagem) no grupo geral."""
    now_br = datetime.now(BR_TZ)
    today = now_br.date().isoformat()
    state = _load()
    if not force and state.get("last_table_date") == today:
        return False, "tabela já postada hoje"
    key, label, filename = table_for(now_br.date())
    path = os.path.join(ASSETS_DIR, filename)
    chat_id = group_chat_id()
    if not chat_id:
        await _notify_admin(
            bot, state,
            "⚠️ Tabela diária iOS: ainda não sei qual é o grupo. "
            "Manda /grupoaqui dentro do grupo (tópico geral).",
            today, field="last_table_notified_date")
        return False, "grupo não configurado"
    if not os.path.isfile(path):
        log.error("Tabela diária: arquivo não encontrado: %s", path)
        await _notify_admin(
            bot, state,
            f"⚠️ Tabela diária iOS: arquivo {filename} não encontrado "
            "no servidor. Me avisa que eu arrumo.",
            today, field="last_table_notified_date")
        return False, "arquivo da tabela não encontrado"
    try:
        with open(path, "rb") as fh:
            await bot.send_photo(chat_id=chat_id, photo=fh,
                                 caption=table_caption(label))
    except Exception:
        log.exception("Falha ao postar tabela diária iOS")
        await _notify_admin(
            bot, state,
            "⚠️ Não consegui postar a tabela diária iOS no grupo. "
            "Confere se o bot continua admin do grupo e manda "
            "/grupoaqui no tópico geral.",
            today, field="last_table_notified_date")
        return False, "falha ao enviar"
    state = _load()
    state["group_chat_id"] = chat_id
    state["last_table_date"] = today
    state["last_table_key"] = key
    _save(state)
    return True, label


async def maybe_post(bot) -> None:
    """Chamado a cada minuto pelo loop existente; posta 1x/dia >= 10h.

    Texto aleatório e tabela iOS são independentes: um já postado (ou
    falhando) não impede o outro. Falha tenta de novo no máximo 1x/hora.
    """
    now_br = datetime.now(BR_TZ)
    if now_br.hour < POST_HOUR:
        return
    today = now_br.date().isoformat()
    for done_field, attempt_field, poster in (
            ("last_posted_date", "last_attempt_at", post_now),
            ("last_table_date", "last_table_attempt_at", post_table_now)):
        state = _load()
        if state.get(done_field) == today:
            continue
        last_attempt = state.get(attempt_field) or ""
        if last_attempt.startswith(today) and \
                last_attempt[11:13] == f"{now_br.hour:02d}":
            continue
        state[attempt_field] = now_br.isoformat(timespec="minutes")
        _save(state)
        try:
            await poster(bot)
        except Exception:
            log.exception("Falha no post diário (%s)", done_field)

ANNOUNCEMENTS = {
    "iphone": (
        "🍎🔥 NOVIDADE NA O ÚLTIMO OXIDE CHEATS 🔥🍎\n\n"
        "Agora temos MOD PARA iPHONE! 📱💀\n\n"
        "ATHENA OXIDE iOS\n"
        "✅ 1 dia — R$ 14,90\n"
        "✅ 7 dias — R$ 54,90\n"
        "✅ 30 dias — R$ 99,90\n\n"
        "🔐 Certificado GBOX/ESIGN — R$ 29,90\n\n"
        "Pagamento via Pix, entrega rápida e suporte no grupo.\n"
        "Chama no bot e garante a tua key:\n"
        "👉 https://t.me/oultimooxide_bot\n\n"
        "Grupo oficial: https://t.me/outimooxidechets"
    ),
    "cry4me": (
        "🤖🔥 NOVIDADE NA O ÚLTIMO OXIDE CHEATS 🔥🤖\n\n"
        "Agora temos CRY4ME OXIDE para ANDROID! 📱💀\n\n"
        "CRY4ME OXIDE ANDROID\n"
        "✅ 1 dia — R$ 25\n"
        "✅ 7 dias — R$ 79\n"
        "✅ 30 dias — R$ 149\n\n"
        "Pagamento via Pix, entrega rápida e suporte no grupo.\n"
        "Chama no bot e garante a tua key:\n"
        "👉 https://t.me/oultimooxide_bot\n\n"
        "Grupo oficial: https://t.me/outimooxidechets"
    ),
    "magic": (
        "🪄🔥 NOVIDADE NA O ÚLTIMO OXIDE CHEATS 🔥🪄\n\n"
        "Agora temos MAGIC OXIDE para ANDROID! 📱💀\n\n"
        "MAGIC OXIDE ANDROID\n"
        "✅ 1 dia — R$ 35\n"
        "✅ 7 dias — R$ 99\n"
        "✅ 15 dias — R$ 169\n\n"
        "Pagamento via Pix, entrega rápida e suporte no grupo.\n"
        "Chama no bot e garante a tua key:\n"
        "👉 https://t.me/oultimooxide_bot\n\n"
        "Grupo oficial: https://t.me/outimooxidechets"
    ),
}


async def post_announcement(bot, key: str) -> tuple[bool, str]:
    """Posta anúncio de mod novo no grupo geral (mesmo destino do diário)."""
    text = ANNOUNCEMENTS.get(key)
    if not text:
        return False, "anúncio desconhecido"
    chat_id = group_chat_id()
    if not chat_id:
        return False, ("grupo não configurado (manda /grupoaqui "
                       "dentro do grupo, no tópico geral)")
    try:
        await bot.send_message(chat_id=chat_id, text=text)
    except Exception:
        log.exception("Falha ao postar anúncio %s no grupo", key)
        return False, "falha ao enviar (confere se o bot é admin do grupo)"
    return True, "postado"

