"""Post diário no grupo do Telegram (tópico geral) do O ÚLTIMO OXIDE.

Todo dia a partir das 10:00 (America/Sao_Paulo, UTC-3 como no resto do
bot) posta uma mensagem curta de vendas, girando entre 7 textos, com
preços puxados de PLANS (config.py) — se o preço mudar, o post muda
junto. O destino é o chat_id já salvo em receipts.json (mesmo grupo do
tópico Comprovante), postado SEM message_thread_id, ou seja, no tópico
geral. Se ainda não houver grupo salvo, o bot aprende o grupo quando vê
mensagem nele ou quando o admin manda /grupoaqui no grupo, e avisa o
Douglas no privado (uma vez por dia) enquanto não estiver configurado.

Estado em daily_post.json no DATA_DIR: group_chat_id, last_posted_date
(evita duplicar em restart/redeploy) e last_notified_date.
Admin pode forçar o post de hoje com /postdiario.
"""
import json
import logging
import os
from datetime import datetime, timedelta, timezone

import receipts
from config import ADMIN_TELEGRAM_ID, DATA_DIR, PLANS

log = logging.getLogger("oultimooxide-daily-post")

STATE_FILE = os.path.join(DATA_DIR, "daily_post.json")
BOT_LINK = "https://t.me/oultimooxide_bot"
POST_HOUR = 10  # America/Sao_Paulo
BR_TZ = timezone(timedelta(hours=-3))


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


def _price(plan_id: str) -> str:
    value = float(PLANS[plan_id]["price"])
    if value == int(value):
        return f"R$ {int(value)}"
    return "R$ " + f"{value:.2f}".replace(".", ",")


def _prices_line() -> str:
    return (f"🔑 Teste {_price('teste')} · 24h {_price('24h')} · "
            f"7 dias {_price('7d')} · 15 dias {_price('15d')} · "
            f"30 dias {_price('30d')}")


def _gmail_line() -> str:
    return (f"📧 Gmail: 1 por {_price('gmail')} · "
            f"lote com 10 por {_price('gmail10')}")


def message_for(day) -> str:
    """Texto do dia: gira entre 7 variantes pelo dia do ano."""
    prices = _prices_line()
    gmail = _gmail_line()
    buy = f"🛒 Comprar com entrega automática no Pix:\n{BOT_LINK}"
    variants = [
        ("🔥 Bom dia, família O ÚLTIMO OXIDE! 🔥\n"
         "Oferta rolando nas keys AQUA pra Oxide 👇\n"
         f"{prices}\n{gmail}\n{buy}"),
        ("🚀 Loja aberta, rapaziada!\n"
         "Key AQUA pra Oxide com entrega automática depois do Pix 👇\n"
         f"{prices}\n{gmail}\n{buy}"),
        ("💰 Preço de hoje no O ÚLTIMO OXIDE 👇\n"
         f"{prices}\n{gmail}\n"
         "Pagou no Pix, a key chega na hora no bot.\n"
         f"{buy}"),
        ("👋 Passando pra lembrar: tem key e Gmail na loja!\n"
         f"{prices}\n{gmail}\n{buy}\n"
         "❓ Dúvida? Pergunta aqui no grupo que a gente responde."),
        ("🎮 Bora jogar Oxide hoje?\n"
         "Keys AQUA nos planos 👇\n"
         f"{prices}\n{gmail}\n{buy}"),
        ("🤝 Indica um amigo e ganha desconto!\n"
         "A cada 2 indicações que comprarem, R$ 10 de desconto na key "
         "de 7, 15 ou 30 dias. Pega teu link com /indicacao no bot.\n"
         f"{prices}\n{gmail}\n{buy}"),
        ("🔥 O ÚLTIMO OXIDE na área! 🔥\n"
         "Atendimento e suporte aqui no grupo, compra automática no bot 👇\n"
         f"{prices}\n{gmail}\n{buy}"),
    ]
    return variants[day.timetuple().tm_yday % len(variants)]


async def _notify_admin(bot, state: dict, text: str, today: str) -> None:
    if state.get("last_notified_date") == today or not ADMIN_TELEGRAM_ID:
        return
    state["last_notified_date"] = today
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


async def maybe_post(bot) -> None:
    """Chamado a cada minuto pelo loop existente; posta 1x/dia >= 10h."""
    now_br = datetime.now(BR_TZ)
    if now_br.hour < POST_HOUR:
        return
    state = _load()
    today = now_br.date().isoformat()
    if state.get("last_posted_date") == today:
        return
    # Se falhou, tenta de novo no máximo 1x por hora (sem spam de API).
    last_attempt = state.get("last_attempt_at") or ""
    if last_attempt.startswith(today) and \
            last_attempt[11:13] == f"{now_br.hour:02d}":
        return
    state["last_attempt_at"] = now_br.isoformat(timespec="minutes")
    _save(state)
    await post_now(bot)
