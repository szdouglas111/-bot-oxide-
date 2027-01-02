"""Bot de vendas ARCANJO MOD (@oultimooxide_bot).

Fluxo:
  /start -> mostra os planos (botões)
  cliente escolhe um plano -> bot cria o Pix no Mercado Pago
  (copia e cola + QR code) e aguarda o pagamento
  webhook do Mercado Pago confirma -> bot envia a key automaticamente

Rodar: python bot.py   (com as variáveis de ambiente do .env.example)
O webhook (webhook.py) precisa rodar junto, com URL pública.
"""
import asyncio
import base64
import io
import logging
import os
import re
import time
import unicodedata
from datetime import datetime, timedelta, timezone

import requests
from telegram import (BotCommand, BotCommandScopeAllPrivateChats,
                      BotCommandScopeDefault, InlineKeyboardButton,
                      InlineKeyboardMarkup, MenuButtonCommands, Update)
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler,
                          ContextTypes, MessageHandler, filters)

import ai_chat
import aqua_api
import aqua_integration
import daily_post
import divulgadores
import delivery_files
import keys_store
import multipanel_api
import multipanel_integration
import receipts
import orders_store
import owner_manual
import referrals
import resellers
import reseller_applications
from config import (ADMIN_TELEGRAM_ID, PLANS, REFERRAL_NOTE,
                    RESELLER_PACKAGE_LABEL, RESELLER_PACKAGE_PLAN_ID,
                    RESELLER_PACKAGE_PLANS, RESELLER_PACKAGE_PRICE,
                    IOS_MODS, OTHER_GAMES, OTHER_GAME_MODS, MOD_DESCRIPTIONS,
                    PLAN_DISPLAY_NAMES, RESELLER_PRICES, VISIBLE_ONLY_MODS, is_admin,
                    resolve_plan_id,
                    validate_config)
from payments import create_pix_payment, extract_pix_data

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("oultimooxide")


def plans_keyboard(user_id=None, plan_ids=None) -> InlineKeyboardMarkup:
    buttons = []
    for plan_id, p in PLANS.items():
        if plan_ids is not None and plan_id not in plan_ids:
            continue
        if plan_ids is None and (p.get("ios") or p.get("android_sem_root")
                                 or p.get("other_game")):
            continue  # iPhone, Athena Android e outros jogos: seção própria
        price = f"{p['price']:.2f}".replace(".", ",")
        if plan_id == "teste":
            label = f"🔑 COMPRAR KEY TESTE 1 DIA · R$ {price}"
        elif plan_id == "gmail":
            label = f"📧 COMPRAR 1 GMAIL · R$ {price}"
        elif plan_id == "gmail10":
            label = f"📧 COMPRAR LOTE 10 GMAILS · R$ {price}"
        elif p.get("ios"):
            label = f"🍎 {p['label'].upper()} · R$ {price}"
        elif p.get("android_sem_root"):
            label = f"🤖 ATHENA — Acesso {p['duration']} · R$ {price}"
        elif plan_id == "24h":
            label = f"🔑 COMPRAR KEY DE 24 HORAS · R$ {price}"
        else:
            label = f"🔑 COMPRAR KEY DE {p['duration'].upper()} · R$ {price}"
        buttons.append([InlineKeyboardButton(
            label, callback_data=f"plan:{plan_id}",
            api_kwargs={"style": "success"})])
    if plan_ids is not None:
        return InlineKeyboardMarkup(buttons)
    # Menu principal por plataforma (pedido do Douglas 2026-12-25):
    # uma parte só Android, outra só iPhone. Gmail/revenda/grupo/
    # suporte continuam no principal (não são de plataforma).
    buttons = [
        [InlineKeyboardButton(
            "🤖 Android — hacks para Android",
            callback_data="platform_android",
            api_kwargs={"style": "success"})],
        [InlineKeyboardButton(
            "🍎 iPhone — hacks para iPhone",
            callback_data="ios_menu",
            api_kwargs={"style": "success"})],
    ]
    for plan_id in ("gmail", "gmail10"):
        price = f"{PLANS[plan_id]['price']:.2f}".replace(".", ",")
        label = (f"📧 COMPRAR 1 GMAIL · R$ {price}" if plan_id == "gmail"
                 else f"📧 COMPRAR LOTE 10 GMAILS · R$ {price}")
        buttons.append([InlineKeyboardButton(
            label, callback_data=f"plan:{plan_id}",
            api_kwargs={"style": "success"})])
    buttons.append([InlineKeyboardButton(
        "👤 Contas level Oxide", callback_data="contas_menu",
        api_kwargs={"style": "success"})])
    if user_id is not None and resellers.is_reseller(user_id):
        buttons.append([InlineKeyboardButton(
            "🤝 Área do revendedor", callback_data="revenda_menu")])
    else:
        buttons.append([InlineKeyboardButton(
            "🤝 Quero ser revendedor", callback_data="app_start")])
    buttons.append([InlineKeyboardButton(
        "👥 Grupo oficial", url="https://t.me/outimooxidechets")])
    buttons.append([InlineKeyboardButton("❓ Suporte", callback_data="support")])
    return InlineKeyboardMarkup(buttons)


def _back_main_row(back_callback: str):
    return [InlineKeyboardButton("⬅️ Voltar", callback_data=back_callback),
            InlineKeyboardButton("🏠 Menu principal", callback_data="back_start")]


def _mod_status_suffix(mod_id: str) -> str:
    """Rotulo de status no botao: comprador novo ve de cara se o
    mod esta em atualizacao (bloqueado ou liberado p/ guardar key)."""
    if mod_id in VISIBLE_ONLY_MODS:
        return (" — 🔧 EM ATUALIZAÇÃO"
                if "EM ATUALIZAÇÃO" in VISIBLE_ONLY_MODS[mod_id]
                else " — em breve")
    plans = OTHER_GAME_MODS.get(mod_id, (None,) * 4)[3] or {}
    if any(PLANS[pid].get("updating") for pid, _ in plans.values()):
        return " — 🔧 EM ATUALIZAÇÃO"
    if any(PLANS[pid].get("updating_released")
           for pid, _ in plans.values()):
        return " — 🔧 em atualização (pode guardar a key)"
    return ""


def android_keyboard() -> InlineKeyboardMarkup:
    """Seção Android: só produto Android (Aqua root, Athena sem
    root e outros jogos Android). Nada de iPhone aqui."""
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(
            "🔑 AQUA OXIDE Android — COM ROOT",
            callback_data="aqua_menu",
            api_kwargs={"style": "success"})],
        [InlineKeyboardButton(
            "🤖 ATHENA OXIDE Android — SEM ROOT — 🔧 em atualização (pode guardar a key)",
            callback_data="athena_android_menu",
            api_kwargs={"style": "success"})],
        [InlineKeyboardButton(
            "🔥 CRY4ME OXIDE Android — 🔧 EM ATUALIZAÇÃO",
            callback_data="og_mod:cry4me_oxide_android")],
        [InlineKeyboardButton(
            "✨ MAGIC OXIDE Android — 🔧 EM ATUALIZAÇÃO",
            callback_data="og_mod:magic_oxide_android")],
        [InlineKeyboardButton(
            "⚡ ETACHEAT OXIDE Android — 🔧 EM ATUALIZAÇÃO",
            callback_data="og_mod:etacheat_oxide_android")],
        [InlineKeyboardButton(
            "🌪️ VIENTO OXIDE Android — 🔧 EM ATUALIZAÇÃO",
            callback_data="og_mod:viento_oxide_android")],
        [InlineKeyboardButton(
            "🦁 LEBRO OXIDE Android — 🔧 EM ATUALIZAÇÃO",
            callback_data="og_mod:lebro_oxide_android")],
        [InlineKeyboardButton(
            "🎮 Outros jogos — Android",
            callback_data="og_menu:android",
            api_kwargs={"style": "success"})],
        _back_main_row("back_start"),
    ])


def aqua_keyboard() -> InlineKeyboardMarkup:
    kb = plans_keyboard(plan_ids=("teste", "24h", "7d", "15d", "30d"))
    buttons = list(kb.inline_keyboard)
    buttons.append(_back_main_row("platform_android"))
    return InlineKeyboardMarkup(buttons)


def ios_keyboard() -> InlineKeyboardMarkup:
    buttons = []
    for mod_id, mod_name in IOS_MODS.items():
        buttons.append([InlineKeyboardButton(
            f"🍎 {mod_name} OXIDE iOS — 🔧 em atualização (pode guardar a key)", callback_data=f"ios_mod:{mod_id}")])
    buttons.append([InlineKeyboardButton(
        "🍎 TRACEX KERNEL OXIDE iOS",
        callback_data="og_mod:tracex_kernel_oxide_ios",
        api_kwargs={"style": "success"})])
    price = f"{PLANS['certificado']['price']:.2f}".replace(".", ",")
    buttons.append([InlineKeyboardButton(
        f"🔐 Certificado GBOX/ESIGN · R$ {price}",
        callback_data="plan:certificado",
        api_kwargs={"style": "success"})])
    for _mid, _lbl in (("sapphire_oxide_ios", "💎 SAPPHIRE OXIDE iPhone — 🔧 EM ATUALIZAÇÃO"),
                       ("tracex_oxide_ios", "🎯 TRACEX OXIDE iPhone — 🔧 EM ATUALIZAÇÃO"),
                       ("jarvis_oxide_ios", "🛡️ JARVIS OXIDE iPhone — 🔧 EM ATUALIZAÇÃO"),
                       ("aq_oxide_ios", "🔷 AQ OXIDE iPhone — 🔧 EM ATUALIZAÇÃO")):
        buttons.append([InlineKeyboardButton(
            _lbl, callback_data=f"og_mod:{_mid}")])
    buttons.append([InlineKeyboardButton(
        "🎮 Outros jogos — iPhone",
        callback_data="og_menu:ios",
        api_kwargs={"style": "success"})])
    buttons.append(_back_main_row("back_start"))
    return InlineKeyboardMarkup(buttons)


def ios_mod_keyboard(mod_id: str) -> InlineKeyboardMarkup:
    buttons = []
    for days in (1, 7, 30):
        plan_id = f"{mod_id}{days}"
        p = PLANS[plan_id]
        price = f"{p['price']:.2f}".replace(".", ",")
        buttons.append([InlineKeyboardButton(
            f"🍎 {IOS_MODS[mod_id]} — {p['duration']} · R$ {price} · 🔧 em atualização",
            callback_data=f"plan:{plan_id}")])
    buttons.append(_back_main_row("ios_menu"))
    return InlineKeyboardMarkup(buttons)


def athena_android_keyboard() -> InlineKeyboardMarkup:
    buttons = []
    for days in (1, 7, 30):
        plan_id = f"athenaandroid{days}"
        p = PLANS[plan_id]
        price = f"{p['price']:.2f}".replace(".", ",")
        buttons.append([InlineKeyboardButton(
            f"🤖 ATHENA — {p['duration']} · R$ {price} · 🔧 em atualização",
            callback_data=f"plan:{plan_id}")])
    buttons.append(_back_main_row("platform_android"))
    return InlineKeyboardMarkup(buttons)


OTHER_GAMES_MENU_TEXT = (
    "🎮 OUTROS JOGOS\nPasso 1 de 3: escolha seu aparelho\n\n"
    "Seu celular é Android ou iPhone? Toque na sua plataforma "
    "pra ver só os mods dela.\n\n"
    "⚠️ Nenhum mod é 100% seguro: não garantimos que não dá ban.")


def other_games_text(platform: str) -> str:
    if platform == "ios":
        return (
            "🍎 iPhone › Outros jogos\nPasso 2 de 3: escolha o jogo\n\n"
            "Escolha o jogo. Pagamento via Pix e entrega automática "
            "aqui no bot.\n\n"
            "🍎 Mod de iPhone precisa de certificado GBOX/ESIGN "
            "vendido separado (seção 🍎 iPhone), sem jailbreak.\n"
            "⚠️ Nenhum mod é 100% seguro: não garantimos que não dá ban.")
    return (
        "🤖 Android › Outros jogos\nPasso 2 de 3: escolha o jogo\n\n"
        "Escolha o jogo. Pagamento via Pix e entrega automática "
        "aqui no bot.\n\n"
        "⚠️ Nenhum mod é 100% seguro: não garantimos que não dá ban.")


def _games_for_platform(platform: str):
    return [(gid, name) for gid, name in OTHER_GAMES
            if gid != "oxide" and any(g == gid and plat == platform
                   for g, _l, plat, _p in OTHER_GAME_MODS.values())]


def other_games_keyboard(platform: str | None = None) -> InlineKeyboardMarkup:
    if platform not in ("android", "ios"):
        # /outrosjogos pergunta a plataforma primeiro.
        return InlineKeyboardMarkup([
            [InlineKeyboardButton(
                "🤖 Outros jogos — Android",
                callback_data="og_menu:android",
                api_kwargs={"style": "success"})],
            [InlineKeyboardButton(
                "🍎 Outros jogos — iPhone",
                callback_data="og_menu:ios",
                api_kwargs={"style": "success"})],
            _back_main_row("back_start"),
        ])
    buttons = [[InlineKeyboardButton(
        f"🎮 {name}", callback_data=f"og_game:{game_id}:{platform}",
        api_kwargs={"style": "success"})]
        for game_id, name in _games_for_platform(platform)]
    back = "platform_android" if platform == "android" else "ios_menu"
    buttons.append(_back_main_row(back))
    return InlineKeyboardMarkup(buttons)


def other_game_mods_keyboard(game_id: str,
                             platform: str | None = None) -> InlineKeyboardMarkup:
    buttons = []
    for mod_id, (game, label, plat, _plans) in OTHER_GAME_MODS.items():
        if game != game_id:
            continue
        if platform in ("android", "ios") and plat != platform:
            continue  # Android nunca vê mod iPhone e vice-versa
        icon = "🍎" if plat == "ios" else "🤖"
        suffix = _mod_status_suffix(mod_id)
        kwargs = {} if suffix else {"api_kwargs": {"style": "success"}}
        buttons.append([InlineKeyboardButton(
            f"{icon} {label}{suffix}", callback_data=f"og_mod:{mod_id}",
            **kwargs)])
    back = f"og_menu:{platform}" if platform in ("android", "ios") else "og_menu"
    buttons.append(_back_main_row(back))
    return InlineKeyboardMarkup(buttons)


def other_game_mod_keyboard(mod_id: str) -> InlineKeyboardMarkup:
    game, label, platform, plans = OTHER_GAME_MODS[mod_id]
    buttons = []
    for days in sorted(plans):
        plan_id, _price = plans[days]
        plan = PLANS[plan_id]
        price = f"{plan['price']:.2f}".replace(".", ",")
        tag = (" · 🔧 EM ATUALIZAÇÃO" if plan.get("updating") else
               " · 🔧 em atualização" if plan.get("updating_released")
               else "")
        kwargs = {} if tag else {"api_kwargs": {"style": "success"}}
        buttons.append([InlineKeyboardButton(
            f"🎮 {label} — {plan['duration']} · R$ {price}{tag}",
            callback_data=f"plan:{plan_id}", **kwargs)])
    updating = any(PLANS[p].get("updating") for p, _ in plans.values())
    if platform == "ios" and not updating:
        cert_price = f"{PLANS['certificado']['price']:.2f}".replace(".", ",")
        buttons.append([InlineKeyboardButton(
            f"🔐 Certificado GBOX/ESIGN · R$ {cert_price}",
            callback_data="plan:certificado",
            api_kwargs={"style": "success"})])
    back = ("platform_android" if platform == "android" else "ios_menu") \
        if game == "oxide" else f"og_game:{game}:{platform}"
    buttons.append(_back_main_row(back))
    return InlineKeyboardMarkup(buttons)


def other_game_mod_text(mod_id: str) -> str:
    game, label, platform, plans = OTHER_GAME_MODS[mod_id]
    game_name = dict(OTHER_GAMES)[game]
    prices = " · ".join(
        f"{PLANS[plans[d][0]]['duration']} R$ "
        f"{PLANS[plans[d][0]]['price']:.2f}".replace(".", ",")
        for d in sorted(plans))
    crumb = "🍎 iPhone" if platform == "ios" else "🤖 Android"
    updating = any(PLANS[p].get("updating") for p, _ in plans.values())
    desc = MOD_DESCRIPTIONS.get(mod_id, "")
    step = ("Passo 3 de 3" if mod_id in VISIBLE_ONLY_MODS
            else "Passo 3 de 3: escolha os dias")
    lines = [f"{crumb} › {game_name} › {label}", step, ""]
    if desc:
        lines += [desc, ""]
    if prices:
        lines += [prices, ""]
    if mod_id in VISIBLE_ONLY_MODS:
        lines.append(VISIBLE_ONLY_MODS[mod_id])
        lines.append("⚠️ Nenhum mod é 100% seguro: não garantimos que "
                     "não dá ban.")
        return "\n".join(lines)
    released = any(PLANS[p].get("updating_released")
                   for p, _ in plans.values())
    if updating:
        lines.append(
            "🔧 ESTE MOD ESTÁ EM ATUALIZAÇÃO no momento e NÃO dá "
            "para comprar agora. Nenhum Pix é gerado. Assim que "
            "voltar a funcionar, ele libera aqui no bot. Enquanto "
            "isso, escolha outro mod da lista.")
    elif released:
        lines.append(
            "🔧 ESTE MOD ESTÁ EM ATUALIZAÇÃO, mas está liberado "
            "para comprar: você compra agora e guarda a key até "
            "ele voltar. O tempo da key só começa a contar quando "
            "você ativar ela pela primeira vez no aplicativo. "
            "Não prometemos data de volta. Pagamento via Pix e "
            "entrega automática aqui no bot.")
    else:
        lines.append("Pagamento via Pix e entrega automática aqui no bot.")
    if platform == "ios":
        lines.append(
            "🍎 Instalação no iPhone usa certificado GBOX/ESIGN "
            "vendido SEPARADO (botão abaixo ou seção 🍎 iPhone), "
            "sem jailbreak. Sem o certificado não instala.")
    else:
        lines.append(
            "🤖 Instalação no Android: siga as instruções do suporte "
            "no grupo oficial antes de ativar a key.")
    if mod_id == "oasis_pubg_ios":
        lines.append("Oasis é ESP e usa importação do arquivo DATA "
                     "da versão do jogo; suporte no grupo oficial.")
    lines.append("⚠️ Nenhum mod é 100% seguro: não garantimos que "
                 "não dá ban.")
    return "\n".join(lines)


ANDROID_MENU_TEXT = (
    "🤖 Android\nPasso 2 de 3: escolha o mod ou jogo\n\n"
    "Só hacks para Android aqui. Toque no mod que você quer:\n"
    "✅ sem aviso = funcionando · 🔧 em atualização = leia o aviso antes de comprar\n"
    "🔑 AQUA Oxide — COM ROOT\n"
    "🤖 ATHENA Oxide — SEM ROOT — 🔧 em atualização (dá pra comprar e guardar a key)\n"
    "🔥 Cry4me / ✨ Magic / ⚡ Etacheat / 🌪️ Viento / 🦁 Lebro Oxide — 🔧 EM ATUALIZAÇÃO (não dá pra comprar agora)\n"
    "🎮 Outros jogos Android (PUBG, Free Fire, COD e mais)\n\n"
    "Pagamento via Pix e entrega automática aqui no bot.\n"
    "⚠️ Nenhum mod é 100% seguro: não garantimos que não dá ban.")

AQUA_MENU_TEXT = (
    "🤖 Android › Aqua com root\nPasso 3 de 3: escolha os dias\n\n"
    "Só para aparelho Android COM ROOT.\n"
    "Teste 1 dia R$ 15,00 · 24h R$ 14,90 · 7 dias R$ 54,90 · "
    "15 dias R$ 69,90 · 30 dias R$ 94,90\n\n"
    "Escolha o plano para gerar o Pix. Depois do pagamento "
    "confirmado, a key chega aqui automaticamente.\n\n"
    "⚠️ Root temporário pode dar ban automático. "
    "Sem root? Volte e escolha o ATHENA sem root.")

ATHENA_ANDROID_MENU_TEXT = (
    "🤖 Android › Athena sem root\nPasso 3 de 3: escolha os dias\n\n"
    "Sem root e sem desbloquear o bootloader.\n"
    "🔧 ATENÇÃO: este mod está EM ATUALIZAÇÃO. Dá pra comprar agora e guardar a key até ele voltar; o tempo só conta da primeira ativação no aplicativo. Sem data de volta prometida.\n"
    "Preço de lançamento:\n"
    "1 dia R$ 14,90 · 7 dias R$ 54,90 · 30 dias R$ 99,90\n\n"
    "Pagamento via Pix e entrega automática aqui no bot. "
    "Depois da compra você recebe a key e o passo a passo "
    "de instalação. Suporte no grupo oficial.\n\n"
    "⚠️ Não é compatível com todos os aparelhos e reset de key "
    "é proibido por segurança (1 key = 1 aparelho).")


IOS_MENU_TEXT = (
    "🍎 iPhone\nPasso 2 de 3: escolha o mod ou jogo\n\n"
    "Só hacks para iPhone aqui. Escolha o produto:\n"
    "ATHENA e ULTIMA Oxide iOS — 🔧 em atualização (dá pra comprar e guardar a key; tempo da 1ª ativação): 1 dia R$ 14,90 · 7 dias R$ 54,90 · 30 dias R$ 99,90\n"
    "🍎 Tracex Kernel Oxide iOS (NOVO): 1 dia R$ 11,90 · "
    "7 dias R$ 54,90 · 30 dias R$ 99,90\n"
    "Certificado GBOX/ESIGN: R$ 29,90\n"
    "💎 Sapphire / 🎯 Tracex / 🛡️ Jarvis / 🔷 AQ Oxide — 🔧 EM ATUALIZAÇÃO (não dá pra comprar agora)\n"
    "🎮 Outros jogos iPhone no botão abaixo.\n\n"
    "Pagamento via Pix e entrega automática aqui no bot. "
    "A instalação no iPhone usa certificado GBOX/ESIGN; "
    "suporte no grupo oficial.\n\n"
    "⚠️ ATHENA iOS: funciona nos aparelhos com iOS abaixo "
    "do 27. Antes de comprar, confere tua versão em "
    "Ajustes > Geral > Sobre. Relato de "
    "25/12: cliente jogando desde a manhã sem ban — relato, "
    "não garantia.\n"
    "⚠️ ULTIMA iOS: certificado GBOX/ESIGN vendido separado; "
    "use conta nova criada pelo software, nunca entre pelo "
    "cliente original. Sem garantia contra ban.")


def welcome_text() -> str:
    lines = [
        "🎮 *ARCANJO MOD* | Vendas, novidades e suporte.",
        "Atendimento rápido para nossos clientes!",
        "",
        "Passo 1 de 3: escolha seu aparelho — Android ou iPhone?",
        "🤖 Android — Aqua com root, Athena sem root e outros jogos Android.",
        "🍎 iPhone — mods iOS, certificado e outros jogos iPhone.",
        "",
        f"🎁 {REFERRAL_NOTE}",
        "",
        "Pagamento via Pix (Mercado Pago). Após a confirmação, "
        "a key chega aqui automaticamente.",
        "",
        "⚠️ *ANTI-GOLPE:* a venda é só aqui no bot oficial "
        "@oultimooxide_bot. Nunca pague Pix enviado por perfil "
        "no privado — é golpe.",
    ]
    return "\n".join(lines)



# ---------------- Menu de comandos (público) ----------------
# Só o que a loja já tem. Comandos de admin NÃO entram aqui.
PUBLIC_COMMANDS = [
    BotCommand("start", "🚀 Painel e menu principal"),
    BotCommand("android", "🤖 Hacks para Android"),
    BotCommand("comprar", "🔑 Aqua Android COM ROOT"),
    BotCommand("athenaandroid", "🤖 Athena Android SEM ROOT"),
    BotCommand("iphone", "🍎 Mods para iPhone / iOS"),
    BotCommand("outrosjogos", "🎮 Outros jogos Android/iPhone"),
    BotCommand("gmail", "📧 Comprar Gmail"),
    BotCommand("contas", "🔥 Contas Oxide de nível alto"),
    BotCommand("meuspedidos", "🧾 Meus pedidos"),
    BotCommand("indicacao", "🎁 Indicação e desconto"),
    BotCommand("revendedor", "🤝 Quero ser revendedor"),
    BotCommand("revenda", "💼 Área do revendedor"),
    BotCommand("grupo", "👥 Grupo oficial da loja"),
    BotCommand("suporte", "❓ Suporte / ajuda"),
]

BOT_LINK = "https://t.me/oultimooxide_bot"
GROUP_LINK = "https://t.me/outimooxidechets"
WHATSAPP_LINK = "https://wa.me/5549999617665"


async def _private_only(update) -> bool:
    """True se é privado. No grupo, manda a pessoa pro privado do bot."""
    if update.effective_chat.type == "private":
        return True
    await update.message.reply_text(
        "🛒 Esse comando é no privado do bot, pra sua compra ficar só com você:\n"
        + BOT_LINK,
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(
            "🤖 Abrir o bot no privado", url=BOT_LINK)]]))
    return False


async def comprar_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _private_only(update):
        return
    await update.message.reply_text(
        "🔑 *KEY ROOT — SÓ PARA DISPOSITIVOS COM ROOT*\n"
        "Escolha o plano para gerar o Pix. Depois do pagamento confirmado, "
        "a key chega aqui automaticamente.".replace("*", ""),
        reply_markup=aqua_keyboard())


async def android_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _private_only(update):
        return
    await update.message.reply_text(
        ANDROID_MENU_TEXT, reply_markup=android_keyboard())


async def iphone_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _private_only(update):
        return
    await update.message.reply_text(IOS_MENU_TEXT, reply_markup=ios_keyboard())


async def athenaandroid_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _private_only(update):
        return
    await update.message.reply_text(
        ATHENA_ANDROID_MENU_TEXT, reply_markup=athena_android_keyboard())


async def outrosjogos_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _private_only(update):
        return
    await update.message.reply_text(
        OTHER_GAMES_MENU_TEXT, reply_markup=other_games_keyboard())


async def gmail_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _private_only(update):
        return
    await update.message.reply_text(
        "📧 Gmail avulso, com entrega automática aqui no bot.\n"
        "Escolha 1 unidade ou o lote com 10:",
        reply_markup=InlineKeyboardMarkup(
            list(plans_keyboard(plan_ids=("gmail", "gmail10")).inline_keyboard)
            + [_back_main_row("back_start")]))


async def contas_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    # Conta level: venda automatica direto da Aqua (2026-12-25).
    await update.message.reply_text(
        "🔥 Contas Oxide de nível alto\n\n"
        "Compra automática aqui no bot, direto do estoque do "
        "fornecedor (ex.: Lv22 cerca de R$ 7,90 · Lv14 cerca de "
        "R$ 3,90; preço/level mudam conforme o estoque).\n\n"
        "⚠️ Conta feita com Gmail temporário, validade curta "
        "(poucos dias), garantia de 120 minutos só se o Google "
        "mostrar a conta desativada, e sem garantia contra ban "
        "usando hack. Ao receber, entre no jogo NA HORA.",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(
            "👤 Ver contas level", callback_data="contas_menu")]]))


async def grupo_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "👥 Grupo oficial ARCANJO MOD — vendas, novidades, "
        "comprovantes e suporte:\n" + GROUP_LINK,
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(
            "👥 Entrar no grupo oficial", url=GROUP_LINK)]]))


async def suporte_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_chat.type != "private":
        await update.message.reply_text(
            "❓ Para suporte, chama no privado do bot:\n" + BOT_LINK + "\n"
            "Ou pergunta aqui no grupo oficial: " + GROUP_LINK,
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🤖 Suporte no privado do bot", url=BOT_LINK)],
                [InlineKeyboardButton("👥 Grupo oficial", url=GROUP_LINK)]]))
        return
    await update.message.reply_text(
        "❓ Suporte ARCANJO MOD\n\n"
        "Escreve sua dúvida aqui mesmo nesta conversa que o atendimento "
        "responde. Se for sobre um pedido, manda o código dele "
        "(ex.: OX-XXXXXXXXXX).\n\n"
        "Grupo oficial: " + GROUP_LINK,
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(
            "👥 Grupo oficial", url=GROUP_LINK)]]))


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if context.args and context.args[0].startswith("ref_"):
        try:
            referrer_id = int(context.args[0][4:])
        except ValueError:
            referrer_id = None
        # Só cliente novo conta pro divulgador: quem já comprou na
        # loja não é registrado como indicação. Pedido gerado e
        # não pago não bloqueia (ainda é cliente novo).
        if referrer_id and not orders_store.has_paid_purchase(
                update.effective_user.id):
            referrals.register(update.effective_user.id, referrer_id)
    if update.effective_chat.type != "private":
        await _private_only(update)
        return
    try:
        await update.message.reply_text(
            welcome_text().replace("*", ""), reply_markup=plans_keyboard(update.effective_user.id))
    except Exception:
        log.exception("Falha no /start, enviando menu simples")
        await update.message.reply_text(
            "ARCANJO MOD — escolha um plano:",
            reply_markup=plans_keyboard(update.effective_user.id))


async def indicacao_cmd(update: Update,
                        context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _private_only(update):
        return
    user_id = update.effective_user.id
    # Guarda nome/@usuario de quem pegou o link, pro dono saber
    # quem é quem no /divulgadores.
    referrals.remember_name(
        user_id,
        divulgadores.display_name(update.effective_user.first_name,
                                  update.effective_user.last_name,
                                  update.effective_user.username))
    total = referrals.count_for(user_id)
    mode = referrals.reward_mode_for(user_id)
    if mode == "desconto":
        choice = "✅ Sua escolha atual: 🎁 DESCONTO"
    elif mode == "dinheiro":
        choice = "✅ Sua escolha atual: 💰 COMISSÃO EM DINHEIRO"
    else:
        choice = "⚠️ Você ainda não escolheu. Toque numa opção abaixo:"
    await update.message.reply_text(
        "🎁 Seu link de indicação:\n"
        f"https://t.me/oultimooxide_bot?start=ref_{user_id}\n\n"
        f"Indicações que já compraram: {total}\n"
        f"Descontos de R$ 10 disponíveis: {referrals.credits_for(user_id)}\n\n"
        "Como você quer ganhar divulgando a loja? Escolha uma opção:\n\n"
        "🎁 DESCONTO: a cada 2 indicações que comprarem pelo seu "
        "link, você ganha R$ 10 de desconto na key de 7, 15 ou 30 "
        "dias, aplicado automaticamente na compra.\n\n"
        "💰 DINHEIRO: comissão toda semana pelas vendas do seu "
        "link — key de 1 dia = R$ 2,50 · 7 dias = R$ 8,00 · "
        "30 dias = R$ 12,00. Quem escolhe dinheiro não ganha o "
        "desconto automático.\n\n"
        "⚠️ Só conta cliente novo, que nunca comprou na loja. "
        "Quem já comprou antes não conta, mesmo entrando pelo "
        "seu link.\n\n"
        f"{choice}\n"
        "Pode trocar depois, é só tocar no outro botão.",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("🎁 Quero desconto",
                                  callback_data="reward:desconto")],
            [InlineKeyboardButton("💰 Quero comissão em dinheiro",
                                  callback_data="reward:dinheiro")],
        ]))


def reseller_keyboard() -> InlineKeyboardMarkup:
    buttons=[]
    for plan_id, price in RESELLER_PRICES.items():
        label=("🔑 REVENDA KEY DE 1 DIA" if plan_id=="24h"
               else f"🔑 REVENDA KEY DE {PLANS[plan_id]['duration'].upper()}")
        buttons.append([InlineKeyboardButton(
            f"{label} · R$ {price:.2f}".replace(".",","),
            callback_data=f"revplan:{plan_id}", api_kwargs={"style":"success"})])
    return InlineKeyboardMarkup(buttons)

def reseller_text() -> str:
    return ("🤝 ÁREA DO REVENDEDOR\n"
            "Preços só para revendedor autorizado. Não compartilhe esta tabela.\n\n"
            + resellers.WARNING + "\n\n"
            "Escolha o plano para gerar o Pix. Depois do pagamento, "
            "a key chega aqui automaticamente.")

def _package_offer_text() -> str:
    lines = ["🎉 Sua solicitação foi APROVADA!",
             "",
             "Para se tornar revendedor, compre o pacote de entrada:",
             "1 key de cada plano de revenda:"]
    for plan_id in RESELLER_PACKAGE_PLANS:
        dur = "1 dia" if plan_id == "24h" else PLANS[plan_id]["duration"]
        price = f"{RESELLER_PRICES[plan_id]:.2f}".replace(".", ",")
        lines.append(f"• Key de {dur} — R$ {price}")
    total = f"{RESELLER_PACKAGE_PRICE:.2f}".replace(".", ",")
    lines += [f"Total do pacote: R$ {total} via Pix.",
              "",
              "Depois do pagamento confirmado, as 4 keys chegam aqui "
              "e sua área de revendedor (/revenda) é liberada.",
              "",
              resellers.WARNING]
    return "\n".join(lines)

def _package_keyboard() -> InlineKeyboardMarkup:
    total = f"{RESELLER_PACKAGE_PRICE:.2f}".replace(".", ",")
    return InlineKeyboardMarkup([[InlineKeyboardButton(
        f"📦 COMPRAR PACOTE DE ENTRADA · R$ {total}",
        callback_data="revpkg", api_kwargs={"style": "success"})]])

async def _reseller_gate(update, context, user_id) -> bool:
    ok, cut = resellers.check_and_cut(user_id)
    if cut:
        msg=("⛔ Seu acesso de revendedor foi cortado automaticamente: "
             "passaram 7 dias sem venda/compra.\n" + resellers.WARNING +
             "\nFale com o administrador se quiser voltar.")
        try: await context.bot.send_message(chat_id=user_id, text=msg)
        except Exception: log.exception("Falha avisar revendedor cortado")
        if ADMIN_TELEGRAM_ID:
            try: await context.bot.send_message(chat_id=int(ADMIN_TELEGRAM_ID),
                text=f"⛔ Revendedor {user_id} cortado automaticamente (7 dias sem venda/compra).")
            except Exception: log.exception("Falha avisar admin corte revendedor")
    return ok

async def revenda_cmd(update, context):
    if not await _private_only(update):
        return
    if not await _reseller_gate(update, context, update.effective_user.id):
        if reseller_applications.approved_for(update.effective_user.id):
            await update.message.reply_text(
                _package_offer_text(), reply_markup=_package_keyboard())
            return
        await update.message.reply_text(
            "A área de revenda é só para revendedores autorizados.\n"
            "Quer revender? Faça sua solicitação:",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(
                "🤝 Quero ser revendedor", callback_data="app_start")]]))
        return
    await update.message.reply_text(reseller_text(), reply_markup=reseller_keyboard())

async def revendedor_add_cmd(update, context):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("Comando restrito ao administrador."); return
    try: target=int(context.args[0])
    except (IndexError,ValueError):
        await update.message.reply_text("Uso: /revendedor_add ID_DO_TELEGRAM\nExemplo: /revendedor_add 123456789"); return
    if resellers.add_reseller(target):
        await update.message.reply_text(
            f"✅ Revendedor {target} autorizado. Peça para ele mandar /revenda aqui no bot.\n"
            + resellers.WARNING)
        try: await context.bot.send_message(chat_id=target, text=
            "🤝 Você foi autorizado como revendedor da ARCANJO MOD.\n"
            "Mande /revenda aqui no bot para ver os preços.\n"+resellers.WARNING)
        except Exception: log.exception("Falha avisar novo revendedor")
    else:
        await update.message.reply_text(f"O usuário {target} já é revendedor autorizado.")

async def revendedor_remove_cmd(update, context):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("Comando restrito ao administrador."); return
    try: target=int(context.args[0])
    except (IndexError,ValueError):
        await update.message.reply_text("Uso: /revendedor_remove ID_DO_TELEGRAM"); return
    await update.message.reply_text(
        f"✅ Revendedor {target} removido." if resellers.remove_reseller(target)
        else f"O usuário {target} não estava na lista de revendedores.")

async def revendedores_cmd(update, context):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("Comando restrito ao administrador."); return
    ids=resellers.list_resellers()
    if not ids:
        await update.message.reply_text("Nenhum revendedor autorizado ainda.\nPara autorizar: /revendedor_add ID_DO_TELEGRAM"); return
    await update.message.reply_text("🤝 Revendedores autorizados:\n"
        +"\n".join(f"• {i}" for i in ids)
        +"\n\nRemover: /revendedor_remove ID_DO_TELEGRAM\n"+resellers.WARNING)


# ---------------- Solicitação de revendedor (modelo Jarvis) ----------------
APP_CANCEL_KB = InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancelar", callback_data="app_cancel")]])
WHERE_LABELS = {"bot": "Bot", "dm": "Mensagem direta", "other": "Outro"}

def _looks_like_link(t):
    t = (t or "").strip()
    return bool(re.search(r"(https?://|www\.|t\.me/|telegram\.me/|@[A-Za-z0-9_]{3,}|[A-Za-z0-9-]+\.[A-Za-z]{2,})", t))

async def _app_begin(update, context, reply):
    user = update.effective_user
    if resellers.is_reseller(user.id):
        await reply("🤝 Você já é revendedor autorizado. Mande /revenda para ver os preços.\n" + resellers.WARNING); return
    if reseller_applications.approved_for(user.id):
        await reply(_package_offer_text(), reply_markup=_package_keyboard()); return
    if reseller_applications.pending_for(user.id):
        await reply("⏳ Sua solicitação de revendedor já foi enviada e está aguardando a decisão do dono. Aguarde a resposta aqui no bot."); return
    context.user_data["reseller_app"] = {"step": "turnover", "answers": {}}
    await reply("🤝 Solicitação de revendedor — ARCANJO MOD\n\n"
                "Qual é o seu faturamento mensal em USDT?\n"
                "Mande só o número. Se ainda não vendeu nada, mande 0.",
                reply_markup=APP_CANCEL_KB)

async def revendedor_cmd(update, context):
    if update.effective_chat.type != "private":
        await update.message.reply_text("Faça a solicitação no privado do bot: @oultimooxide_bot"); return
    await _app_begin(update, context, update.message.reply_text)

async def solicitacoes_cmd(update, context):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("Comando restrito ao administrador."); return
    pend = reseller_applications.list_pending()
    if not pend:
        await update.message.reply_text("Nenhuma solicitação de revendedor pendente."); return
    for a in pend:
        await update.message.reply_text(_app_admin_text(a), reply_markup=_app_decision_kb(a["id"]))

def _app_admin_text(a):
    ans = a.get("answers", {})
    user = ("@" + a["username"]) if a.get("username") else (a.get("first_name") or "sem nome")
    return ("🤝 Nova solicitação de revendedor\n"
            f"Quem: {user} (id {a.get('user_id')})\n"
            f"Faturamento mensal: {ans.get('turnover')} USDT\n"
            f"Canal/perfil: {ans.get('channel_link')}\n"
            f"Onde vai vender: {WHERE_LABELS.get(ans.get('where'), ans.get('where'))}\n"
            f"Local de venda: {ans.get('sales_link')}\n"
            f"Data: {a.get('created_at','')[:10]}")

def _app_decision_kb(app_id):
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Aprovar", callback_data=f"app_approve:{app_id}"),
        InlineKeyboardButton("❌ Recusar", callback_data=f"app_reject:{app_id}")]])

async def _app_text_step(update, context):
    """Retorna True se a mensagem faz parte do fluxo de solicitação."""
    state = context.user_data.get("reseller_app")
    if not state or update.effective_chat.type != "private":
        return False
    text = (update.message.text or "").strip()
    step, ans = state["step"], state["answers"]
    reply = update.message.reply_text
    if step == "turnover":
        try:
            value = float(text.replace(",", ".").replace("USDT", "").strip())
            if value < 0: raise ValueError
        except ValueError:
            await reply("Mande só o número do faturamento mensal em USDT. Exemplo: 200\nSe ainda não vendeu nada, mande 0.", reply_markup=APP_CANCEL_KB); return True
        ans["turnover"] = int(value) if value == int(value) else value
        state["step"] = "channel_link"
        await reply("Mande o link do seu canal ou perfil.", reply_markup=APP_CANCEL_KB); return True
    if step == "channel_link":
        if not _looks_like_link(text):
            await reply("Isso não parece um link. Mande o link do seu canal ou perfil. Exemplo: https://t.me/seucanal", reply_markup=APP_CANCEL_KB); return True
        ans["channel_link"] = text; state["step"] = "where"
        await reply("Onde você vai vender as keys?", reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("🤖 Bot", callback_data="app_where:bot")],
            [InlineKeyboardButton("💬 Mensagem direta", callback_data="app_where:dm")],
            [InlineKeyboardButton("🔗 Outro", callback_data="app_where:other")],
            [InlineKeyboardButton("❌ Cancelar", callback_data="app_cancel")]])); return True
    if step == "sales_link":
        if not _looks_like_link(text):
            await reply("Isso não parece um link. Mande o link do local onde você vai vender: seu bot, seu perfil ou sua página. Exemplo: https://t.me/seubot", reply_markup=APP_CANCEL_KB); return True
        ans["sales_link"] = text; state["step"] = "review"
        await reply("Confira sua solicitação:\n\n"
                    f"Faturamento mensal: {ans['turnover']} USDT\n"
                    f"Canal/perfil: {ans['channel_link']}\n"
                    f"Onde vai vender: {WHERE_LABELS.get(ans.get('where'), ans.get('where'))}\n"
                    f"Local de venda: {ans['sales_link']}",
                    reply_markup=InlineKeyboardMarkup([
                        [InlineKeyboardButton("✅ Enviar solicitação", callback_data="app_submit")],
                        [InlineKeyboardButton("🔄 Começar de novo", callback_data="app_restart")],
                        [InlineKeyboardButton("❌ Cancelar", callback_data="app_cancel")]])); return True
    return True

async def _app_callback(update, context):
    """Retorna True se o callback é do fluxo de solicitação/aprovação."""
    query = update.callback_query; data = query.data or ""; user = query.from_user
    if data == "app_start":
        if query.message.chat.type != "private":
            await query.message.reply_text("Faça a solicitação no privado do bot: @oultimooxide_bot"); return True
        await _app_begin(update, context, query.message.reply_text); return True
    if data == "app_cancel":
        context.user_data.pop("reseller_app", None)
        await query.message.reply_text("Solicitação cancelada. Se quiser, toque em Quero ser revendedor no /start."); return True
    if data == "app_restart":
        context.user_data.pop("reseller_app", None)
        await _app_begin(update, context, query.message.reply_text); return True
    if data.startswith("app_where:"):
        state = context.user_data.get("reseller_app")
        if not state or state.get("step") != "where":
            await query.message.reply_text("Solicitação não encontrada. Comece de novo pelo /start."); return True
        state["answers"]["where"] = data.split(":", 1)[1]; state["step"] = "sales_link"
        await query.message.reply_text("Mande o link do local onde você vai vender: seu bot, seu perfil ou sua página.", reply_markup=APP_CANCEL_KB); return True
    if data == "app_submit":
        state = context.user_data.get("reseller_app")
        if not state or state.get("step") != "review":
            await query.message.reply_text("Solicitação não encontrada. Comece de novo pelo /start."); return True
        app = reseller_applications.create(user.id, user.username, user.first_name, state["answers"])
        context.user_data.pop("reseller_app", None)
        if app is None:
            await query.message.reply_text("⏳ Sua solicitação já está aguardando a decisão do dono."); return True
        await query.message.reply_text(
            "✅ Solicitação enviada! Ela está aguardando a decisão do dono.\n"
            "Você recebe a resposta aqui no bot.\n\n" + resellers.WARNING)
        if ADMIN_TELEGRAM_ID:
            try:
                await context.bot.send_message(chat_id=int(ADMIN_TELEGRAM_ID),
                    text=_app_admin_text(app), reply_markup=_app_decision_kb(app["id"]))
            except Exception: log.exception("Falha avisar admin solicitação revendedor")
        return True
    if data.startswith(("app_approve:", "app_reject:")):
        if not is_admin(user.id):
            await query.message.reply_text("Só o administrador decide as solicitações."); return True
        approve = data.startswith("app_approve:")
        app = reseller_applications.set_status(data.split(":", 1)[1], "approved" if approve else "rejected")
        if app is None:
            await query.message.reply_text("Essa solicitação já foi decidida ou não existe mais."); return True
        target = app["user_id"]
        if approve:
            # Aprovado != revendedor ainda: libera só após pagar o pacote
            # de entrada (1 key de cada plano) — ver webhook.
            total = f"{RESELLER_PACKAGE_PRICE:.2f}".replace(".", ",")
            await query.message.reply_text(
                f"✅ Solicitação de {target} aprovada. Ele recebeu o botão "
                f"do pacote de entrada (1 key de cada plano, R$ {total}); "
                "a área /revenda libera só depois do pagamento.\n"
                + resellers.WARNING)
            try: await context.bot.send_message(chat_id=target,
                text=_package_offer_text(), reply_markup=_package_keyboard())
            except Exception: log.exception("Falha avisar revendedor aprovado")
        else:
            await query.message.reply_text(f"❌ Solicitação de {target} recusada.")
            try: await context.bot.send_message(chat_id=target, text=
                "Obrigado pelo interesse em revender a ARCANJO MOD. "
                "No momento sua solicitação não foi aprovada. "
                "Você pode continuar comprando normalmente pelo /start.")
            except Exception: log.exception("Falha avisar revendedor recusado")
        return True
    return False


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "🚀 /start — Painel e menu principal\n"
        "🤖 /android — Hacks para Android (Aqua root, Athena sem root, outros jogos)\n"
        "🔑 /comprar — Aqua Android COM ROOT\n"
        "🤖 /athenaandroid — Athena Android SEM ROOT\n"
        "🍎 /iphone — Mods para iPhone / iOS\n"
        "🎮 /outrosjogos — Outros jogos (escolha Android ou iPhone)\n"
        "📧 /gmail — Comprar Gmail\n"
        "🔥 /contas — Contas Oxide de nível alto\n"
        "🧾 /meuspedidos — Meus pedidos\n"
        "🎁 /indicacao — Indicação e desconto\n"
        "🤝 /revendedor — Quero ser revendedor\n"
        "💼 /revenda — Área do revendedor\n"
        "👥 /grupo — Grupo oficial da loja\n"
        "❓ /suporte — Suporte / ajuda")


async def my_orders(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _private_only(update):
        return
    orders = orders_store.list_orders_for_user(update.effective_user.id)
    if not orders:
        await update.message.reply_text("Você ainda não tem pedidos.")
        return
    lines = []
    for o in orders[-10:]:
        plan = PLANS.get(o["plan_id"], {})
        label = (RESELLER_PACKAGE_LABEL
                 if o["plan_id"] == RESELLER_PACKAGE_PLAN_ID
                 else o.get('label') or plan.get('label', o['plan_id']))
        lines.append(
            f"• {o['order_id']} — {label} — "
            f"R$ {o['price']:.2f}".replace(".", ",") + f" — {o['status']}")
    await update.message.reply_text("\n".join(lines))


def _plan_platform_label(plan_id: str, plan: dict) -> str:
    if plan.get("ios"):
        return "🍎 iPhone"
    if plan.get("other_game"):
        return "🍎 iPhone" if plan.get("platform") == "ios" else "🤖 Android"
    if plan_id in ("gmail", "gmail10"):
        return "📧 Gmail (qualquer aparelho)"
    return "🤖 Android"


def _plan_back_callback(plan_id: str, plan: dict) -> str:
    if plan.get("other_game"):
        return f"og_mod:{plan['mod']}"
    if plan.get("jarvis_android"):
        return "jarvis_menu"
    if plan.get("android_sem_root"):
        return "athena_android_menu"
    if plan_id == "certificado":
        return "ios_menu"
    if plan.get("ios"):
        return f"ios_mod:{plan['mod']}"
    if plan_id in ("gmail", "gmail10"):
        return "back_start"
    return "aqua_menu"


def _confirm_keyboard(plan_id: str, plan: dict) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(
            "✅ Confirmar e gerar Pix",
            callback_data=f"plan_confirm:{plan_id}",
            api_kwargs={"style": "success"})],
        [InlineKeyboardButton(
            "⬅️ Voltar", callback_data=_plan_back_callback(plan_id, plan)),
         InlineKeyboardButton("🏠 Menu principal", callback_data="back_start")],
    ])


def _confirm_text(user_id: int, plan_id: str, plan: dict) -> str:
    price = plan["price"]
    discount_note = ""
    if plan_id in ("7d", "15d", "30d") and referrals.credits_for(user_id) > 0:
        price = round(price - 10.0, 2)
        discount_note = "\n🎁 Desconto de indicação de R$ 10 aplicado."
    return (
        "🧾 Confira antes de pagar\n\n"
        f"Aparelho: {_plan_platform_label(plan_id, plan)}\n"
        f"Produto: {plan['label']}\n"
        f"Acesso: {plan['duration']}\n"
        f"Preço: R$ {price:.2f}".replace(".", ",")
        + discount_note
        + ("\n\n🔧 ATENÇÃO: este mod está EM ATUALIZAÇÃO. "
           "Comprando agora, você guarda a key até ele voltar. "
           "O tempo só começa a contar quando ativar a key pela "
           "primeira vez no aplicativo. Não prometemos data de "
           "volta nem garantia contra ban."
           + (" Certificado GBOX/ESIGN é vendido separado."
              if plan.get("platform") == "ios" or plan.get("ios") else "")
           if plan.get("updating_released") else "")
        + "\n\nTocando em Confirmar, eu gero o Pix. "
          "A key chega aqui automaticamente depois do pagamento.")


async def _api_can_sell_reason(fn, plan_id, plan):
    """(pode_vender, motivo) do fornecedor, teto de espera 25s.

    2026-12-27: era 12s, mas o cliente MultiPanel espera ate 20s por
    chamada — fornecedor lento virava bloqueio falso de "sem estoque"
    (Athena 1d/30d). 25s alinha com o cliente (balance+products agora
    em paralelo) sem deixar a tela carregando pra sempre. fn pode
    devolver bool (Aqua) ou (bool, motivo) (MultiPanel)."""
    try:
        result = await asyncio.wait_for(
            asyncio.to_thread(fn, plan_id, plan.get("qty", 1)),
            timeout=25)
    except Exception:
        log.exception("Timeout/erro checando estoque API %s", plan_id)
        return False, "timeout/erro esperando o fornecedor (25s)"
    if isinstance(result, tuple):
        return bool(result[0]), str(result[1])
    return bool(result), ("ok" if result else "fornecedor nao liberou")


async def _api_can_sell(fn, plan_id, plan) -> bool:
    return (await _api_can_sell_reason(fn, plan_id, plan))[0]


async def _contas_menu(query, context=None) -> None:
    """Contas level da Aqua: levels/precos ao vivo da API,
    compra automatica direto do fornecedor apos o Pix.
    Nunca deixa a tela carregando: timeout curto + mensagem clara."""
    try:
        offers, balance, warranty = await asyncio.wait_for(
            asyncio.to_thread(aqua_integration.fetch_account_offers),
            timeout=12)
    except Exception:
        log.exception("Falha buscar contas level na Aqua")
        offers, balance, warranty = {}, None, None
        if context is not None and ADMIN_TELEGRAM_ID:
            try:
                await context.bot.send_message(
                    chat_id=int(ADMIN_TELEGRAM_ID),
                    text=("⚠️ Cliente abriu Contas level e a Aqua "
                          "não respondeu (timeout/erro). Confira /aqua."))
            except Exception:
                log.exception("Falha avisar admin contas Aqua")
    if not offers:
        await query.message.reply_text(
            "👤 Contas level Oxide\nSem conta em estoque agora. "
            "Volte daqui a pouco ou fale com o suporte.",
            reply_markup=InlineKeyboardMarkup([_back_main_row("back_start")]))
        return
    rows = []
    for level in sorted(offers, reverse=True):
        o = offers[level]
        price = f"{o['price_brl']:.2f}".replace(".", ",")
        rows.append([InlineKeyboardButton(
            f"👤 Conta level {level} · R$ {price}",
            callback_data=f"conta_lv:{level}",
            api_kwargs={"style": "success"})])
    rows.append(_back_main_row("back_start"))
    await query.message.reply_text(
        "👤 Contas level Oxide\nEscolha o level. Conta com Gmail "
        "temporário, validade curta, garantia de "
        f"{warranty or 120} minutos, sem garantia contra ban.",
        reply_markup=InlineKeyboardMarkup(rows))


async def on_plan_chosen(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if (query.data or "").startswith(("contas_menu", "conta_lv:",
                                       "conta_confirm:")):
        await query.answer("⏳ Carregando contas...")
    else:
        await query.answer()
    user = query.from_user

    if await _app_callback(update, context):
        return
    if (query.data or "").startswith("reward:"):
        mode = query.data.split(":", 1)[1]
        if query.message.chat.type != "private":
            await query.message.reply_text(
                "Escolha no privado do bot: @oultimooxide_bot")
            return
        if referrals.set_reward_mode(user.id, mode):
            referrals.remember_name(
                user.id,
                divulgadores.display_name(user.first_name,
                                          user.last_name,
                                          user.username))
            if mode == "desconto":
                await query.message.reply_text(
                    "✅ Pronto! Você escolheu 🎁 DESCONTO.\n"
                    "A cada 2 indicações que comprarem pelo seu link, "
                    "você ganha R$ 10 de desconto na key de 7, 15 ou "
                    "30 dias, aplicado automaticamente na compra. "
                    "É só divulgar seu link do /indicacao!")
            else:
                await query.message.reply_text(
                    "✅ Pronto! Você escolheu 💰 COMISSÃO EM DINHEIRO.\n"
                    "Você ganha toda semana pelas vendas do seu link: "
                    "key de 1 dia = R$ 2,50 · 7 dias = R$ 8,00 · "
                    "30 dias = R$ 12,00. O desconto automático não "
                    "vale pra quem escolheu dinheiro. É só divulgar "
                    "seu link do /indicacao!")
        return
    if query.data == "support":
        await query.message.reply_text(
            "Para suporte, fale com o administrador do bot. "
            "Se tiver um pedido, informe o código dele (ex.: OX-XXXXXXXXXX).")
        return

    if query.data == "platform_android":
        await query.message.reply_text(
            ANDROID_MENU_TEXT, reply_markup=android_keyboard())
        return
    if query.data == "aqua_menu":
        await query.message.reply_text(
            AQUA_MENU_TEXT, reply_markup=aqua_keyboard())
        return
    if query.data == "contas_menu":
        await _contas_menu(query, context)
        return
    if query.data.startswith("conta_lv:"):
        # Confirmacao com preco ao vivo da conta mais barata do level.
        try:
            level = int(query.data.split(":", 1)[1])
            cand, balance, warranty = await asyncio.wait_for(
                asyncio.to_thread(aqua_integration.cheapest_account,
                                  level), timeout=12)
        except Exception:
            level, cand, balance, warranty = None, None, None, None
        if not cand:
            await query.message.reply_text(
                "👤 Contas level Oxide\nEssa conta acabou de sair "
                "do estoque. Volte e escolha outro level.",
                reply_markup=InlineKeyboardMarkup(
                    [_back_main_row("contas_menu")]))
            return
        price = aqua_integration.account_price_brl(level, cand["price"])
        await query.message.reply_text(
            "🧾 Confira antes de pagar\n\n"
            f"Produto: Conta Oxide level {level}\n"
            f"Preço: R$ {price:.2f}".replace(".", ",") + "\n\n"
            "⚠️ Conta feita com Gmail temporário e validade curta "
            "(poucos dias). Ao receber, entre no jogo IMEDIATAMENTE "
            "(o tempo de login é curto) e vincule um segundo login "
            "seu.\n"
            f"🛡️ Garantia de {warranty or 120} minutos SOMENTE se o "
            "Google mostrar a conta desativada ou bloquear o login "
            "pela verificação da organização: nesse caso mande print "
            "com o Gmail visível pro suporte dentro do prazo. Senha "
            "errada, código de verificação do Google e ban dentro do "
            "jogo NÃO são cobertos.\n"
            "⚠️ Sem garantia contra ban usando hack.\n\n"
            "Tocando em Confirmar, eu gero o Pix. A conta (Gmail + "
            "senha) chega aqui automaticamente depois do pagamento.",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton(
                    "✅ Confirmar e gerar Pix",
                    callback_data=f"conta_confirm:{level}",
                    api_kwargs={"style": "success"})],
                _back_main_row("contas_menu")]))
        return
    if query.data.startswith("conta_confirm:"):
        if query.message.chat.type != "private":
            await query.message.reply_text(
                "Compre a conta no privado do bot: @oultimooxide_bot")
            return
        try:
            level = int(query.data.split(":", 1)[1])
            cand, balance, warranty = await asyncio.wait_for(
                asyncio.to_thread(aqua_integration.cheapest_account,
                                  level), timeout=12)
        except Exception:
            level, cand, balance = None, None, None
        can_sell = bool(cand) and balance is not None
        if can_sell:
            try:
                can_sell = float(balance) >= cand["price"]
            except (TypeError, ValueError):
                can_sell = False
        if not can_sell:
            await query.message.reply_text(
                "👤 Contas level Oxide\nNo momento não dá pra gerar "
                "o Pix dessa conta (estoque/saldo do fornecedor). "
                "Nenhum Pix foi gerado; tente outro level ou volte "
                "em instantes.",
                reply_markup=InlineKeyboardMarkup(
                    [_back_main_row("contas_menu")]))
            if ADMIN_TELEGRAM_ID and not is_admin(user.id):
                try:
                    await context.bot.send_message(
                        chat_id=int(ADMIN_TELEGRAM_ID),
                        text=(f"⚠️ Cliente tentou comprar conta level "
                              f"{level}, mas nao liberou (sem conta "
                              "no estoque Aqua ou saldo da carteira "
                              f"insuficiente). Cliente: "
                              f"{user.first_name} (id {user.id}). "
                              "Confira /aqua e recarregue se precisar."))
                except Exception:
                    log.exception("Falha avisar admin conta sem saldo")
            return
        price = aqua_integration.account_price_brl(level, cand["price"])
        label = f"Conta Oxide level {level}"
        order = orders_store.create_order(user.id, f"conta{level}", price)
        orders_store.update_order(
            order["order_id"], label=label, account_level=level,
            account_max_price_usdt=cand["price"])
        await query.message.reply_text(
            f"Gerando seu Pix de R$ {price:.2f}...".replace(".", ","))
        try:
            payment = create_pix_payment(
                order_id=order["order_id"], amount=price,
                description=f"ARCANJO MOD — {label} "
                            f"({order['order_id']})")
        except requests.HTTPError:
            log.exception("Mercado Pago recusou o Pix da conta")
            await query.message.reply_text(
                "Não consegui gerar o Pix agora. Tente novamente em "
                "instantes ou fale com o suporte.")
            return
        orders_store.update_order(order["order_id"],
                                  mp_payment_id=payment.get("id"))
        qr_code, qr_b64 = extract_pix_data(payment)
        if qr_b64:
            photo = io.BytesIO(base64.b64decode(qr_b64))
            await query.message.reply_photo(
                photo=photo,
                caption=f"{label} — R$ {price:.2f}\n"
                        f"Pedido: {order['order_id']}")
        await query.message.reply_text(
            f"✅ Pix gerado! Pedido {order['order_id']}\n"
            f"{label} — R$ {price:.2f}\n\n"
            "Pague com o Pix copia e cola abaixo. Assim que o "
            "pagamento for confirmado, a conta (Gmail + senha) "
            "chega aqui automaticamente. Entre no jogo NA HORA "
            "ao receber.\n\n"
            f"`{qr_code or 'código indisponível'}`",
            parse_mode="Markdown")
        return
    if query.data == "jarvis_menu":
        await query.message.reply_text(
            "O Jarvis Oxide Android saiu da loja e não está mais "
            "à venda. Nenhum Pix foi gerado. Veja os mods "
            "disponíveis no /start.")
        return
    if query.data == "athena_android_menu":
        await query.message.reply_text(
            ATHENA_ANDROID_MENU_TEXT, reply_markup=athena_android_keyboard())
        return
    if query.data in ("ios_menu", "platform_ios"):
        await query.message.reply_text(IOS_MENU_TEXT, reply_markup=ios_keyboard())
        return
    if query.data.startswith("ios_mod:"):
        mod_id = query.data.split(":", 1)[1]
        if mod_id not in IOS_MODS:
            await query.message.reply_text("Mod não encontrado. Use /iphone.")
            return
        warning = (
            "\n🔧 ATENÇÃO: este mod está EM ATUALIZAÇÃO. Dá pra "
            "comprar agora e guardar a key até ele voltar; o tempo "
            "só conta da primeira ativação no aplicativo. Sem data "
            "de volta prometida."
            + ("\n⚠️ Funciona nos aparelhos com iOS abaixo do 27. "
            "Antes de comprar, confere tua versão em "
            "Ajustes > Geral > Sobre. Sem garantia contra ban."
            if mod_id == "athena" else
            "\n⚠️ Certificado GBOX/ESIGN vendido separado. "
            "Use conta nova criada pelo software, nunca entre "
            "pelo cliente original. Sem garantia contra ban."))
        await query.message.reply_text(
            f"🍎 iPhone › {IOS_MODS[mod_id]}\n"
            "Passo 3 de 3: escolha os dias\n"
            "1 dia R$ 14,90 · 7 dias R$ 54,90 · 30 dias R$ 99,90"
            + warning,
            reply_markup=ios_mod_keyboard(mod_id))
        return
    if query.data == "og_menu" or query.data.startswith("og_menu:"):
        platform = query.data.split(":", 1)[1] if ":" in query.data else None
        if platform in ("android", "ios"):
            await query.message.reply_text(
                other_games_text(platform),
                reply_markup=other_games_keyboard(platform))
        else:
            await query.message.reply_text(
                OTHER_GAMES_MENU_TEXT, reply_markup=other_games_keyboard())
        return
    if query.data.startswith("og_game:"):
        parts = query.data.split(":")
        game_id = parts[1] if len(parts) > 1 else ""
        platform = parts[2] if len(parts) > 2 else None
        if game_id not in dict(OTHER_GAMES):
            await query.message.reply_text("Jogo não encontrado. Use /outrosjogos.")
            return
        if platform not in ("android", "ios"):
            # Botão antigo sem plataforma: pergunta antes de mostrar mod.
            await query.message.reply_text(
                OTHER_GAMES_MENU_TEXT, reply_markup=other_games_keyboard())
            return
        note = ("🍎 iPhone precisa de certificado GBOX/ESIGN separado."
                if platform == "ios" else "🤖 Só mods Android aqui.")
        await query.message.reply_text(
            ("🍎 iPhone" if platform == "ios" else "🤖 Android")
            + f" › Outros jogos › {dict(OTHER_GAMES)[game_id]}\n"
            "Passo 2 de 3: escolha o mod\n" + note,
            reply_markup=other_game_mods_keyboard(game_id, platform))
        return
    if query.data.startswith("og_mod:"):
        mod_id = query.data.split(":", 1)[1]
        if mod_id not in OTHER_GAME_MODS:
            await query.message.reply_text("Mod não encontrado. Use /outrosjogos.")
            return
        await query.message.reply_text(
            other_game_mod_text(mod_id),
            reply_markup=other_game_mod_keyboard(mod_id))
        return
    if query.data == "back_start":
        await query.message.reply_text(
            welcome_text().replace("*", ""),
            reply_markup=plans_keyboard(user.id))
        return
    if query.data == "revpkg":
        if query.message.chat.type != "private":
            await query.message.reply_text(
                "Compre o pacote no privado do bot: @oultimooxide_bot")
            return
        if resellers.is_reseller(user.id):
            await query.message.reply_text(
                "🤝 Você já é revendedor autorizado. Mande /revenda "
                "para comprar.\n" + resellers.WARNING)
            return
        if not reseller_applications.approved_for(user.id):
            await query.message.reply_text(
                "O pacote de entrada é só para quem teve a solicitação "
                "de revendedor aprovada. Faça a sua pelo /start, em "
                "Quero ser revendedor.")
            return
        missing = [p for p in RESELLER_PACKAGE_PLANS
                   if keys_store.count_available(p) < 1]
        if missing and await asyncio.to_thread(
                aqua_integration.package_can_sell, missing):
            missing = []  # faltantes saem da carteira Aqua na entrega
        if missing:
            await query.message.reply_text(
                "No momento falta key em estoque para montar o pacote "
                "de entrada. Fale com o suporte e tente novamente "
                "em breve — nenhum Pix foi gerado.")
            if ADMIN_TELEGRAM_ID and not is_admin(user.id):
                try:
                    await context.bot.send_message(
                        chat_id=int(ADMIN_TELEGRAM_ID),
                        text=("⚠️ Candidato aprovado tentou comprar o "
                              "pacote de entrada do revendedor, mas "
                              f"falta estoque em: {', '.join(missing)}. "
                              f"Candidato: {user.first_name} "
                              f"(id {user.id}). Reponha com /addkey ou "
                              "recarregue a carteira Aqua (/aqua)."))
                except Exception:
                    log.exception("Falha avisar admin estoque pacote")
            return
        price = RESELLER_PACKAGE_PRICE
        order = orders_store.create_order(
            user.id, RESELLER_PACKAGE_PLAN_ID, price,
            reseller=True, reseller_package=True)
        await query.message.reply_text(
            f"Gerando seu Pix de R$ {price:.2f}...".replace(".", ","))
        try:
            payment = create_pix_payment(
                order_id=order["order_id"], amount=price,
                description=(f"ARCANJO MOD — {RESELLER_PACKAGE_LABEL} "
                             f"({order['order_id']})"))
        except requests.HTTPError:
            log.exception("Mercado Pago recusou o Pix do pacote")
            await query.message.reply_text(
                "Não consegui gerar o Pix agora. Tente novamente em "
                "instantes ou fale com o suporte.")
            return
        orders_store.update_order(order["order_id"],
                                  mp_payment_id=payment.get("id"))
        qr_code, qr_b64 = extract_pix_data(payment)
        if qr_b64:
            photo = io.BytesIO(base64.b64decode(qr_b64))
            await query.message.reply_photo(
                photo=photo,
                caption=f"{RESELLER_PACKAGE_LABEL} — R$ {price:.2f}\n"
                        f"Pedido: {order['order_id']}")
        await query.message.reply_text(
            f"✅ Pix gerado! Pedido {order['order_id']}\n"
            f"{RESELLER_PACKAGE_LABEL} — R$ {price:.2f}\n\n"
            "Pague com o Pix copia e cola abaixo. Assim que o "
            "pagamento for confirmado, as 4 keys chegam aqui e sua "
            "área de revendedor (/revenda) é liberada.\n\n"
            f"`{qr_code or 'código indisponível'}`",
            parse_mode="Markdown")
        return

    if query.data == "revenda_menu":
        if not await _reseller_gate(update, context, user.id):
            await query.message.reply_text("A área de revenda é só para revendedores autorizados.")
            return
        await query.message.reply_text(reseller_text(), reply_markup=reseller_keyboard())
        return
    if query.data.startswith("plan:"):
        plan_id = query.data.split(":", 1)[1]
        plan = PLANS.get(plan_id)
        if not plan:
            await query.message.reply_text("Plano não encontrado. Use /start.")
            return
        if plan.get("removed"):
            await query.message.reply_text(
                "Este mod saiu da loja e não está mais à venda. "
                "Nenhum Pix foi gerado. Veja os mods disponíveis "
                "no /start.")
            return
        if plan.get("updating"):
            await query.message.reply_text(
                f"🔧 {plan['label']}\n\n"
                + (plan.get("description") or "") + "\n\n"
                "Este mod está EM ATUALIZAÇÃO no momento e não dá "
                "para comprar agora. Nenhum Pix foi gerado. Assim "
                "que voltar a funcionar, ele libera aqui no bot.",
                reply_markup=InlineKeyboardMarkup(
                    [_back_main_row(_plan_back_callback(plan_id, plan))]))
            return
        if plan_id == "teste":
            previous = orders_store.list_orders_for_user(user.id)
            if any(o.get("status") in ("paid", "delivered") for o in previous):
                await query.message.reply_text(
                    "A primeira compra para testar é só para quem ainda não "
                    "comprou. Como você já comprou, escolha o plano de "
                    + f"24 horas — R$ {PLANS['24h']['price']:.2f}".replace(
                        ".", ",")
                    + ", ou outro plano no /start.")
                return
        await query.message.reply_text(
            _confirm_text(user.id, plan_id, plan),
            reply_markup=_confirm_keyboard(plan_id, plan))
        return
    is_reseller_order = query.data.startswith("revplan:")
    if is_reseller_order and not await _reseller_gate(update, context, user.id):
        await query.message.reply_text(
            "Preço de revenda só para revendedor autorizado. Use /start para ver os planos normais.")
        return
    plan_id = query.data.split(":", 1)[1]
    plan = PLANS.get(plan_id)
    if not plan:
        await query.message.reply_text("Plano não encontrado. Use /start.")
        return

    if plan.get("removed"):
        await query.message.reply_text(
            "Este mod saiu da loja e não está mais à venda. "
            "Nenhum Pix foi gerado.")
        return
    if plan.get("updating"):
        await query.message.reply_text(
            "🔧 Este mod está em atualização e não dá para comprar "
            "agora. Nenhum Pix foi gerado.")
        return
    if is_reseller_order and plan_id not in RESELLER_PRICES:
        await query.message.reply_text("Plano de revenda não encontrado. Use /revenda.")
        return
    if plan_id == "teste" and not is_reseller_order:
        previous = orders_store.list_orders_for_user(user.id)
        if any(o.get("status") in ("paid", "delivered") for o in previous):
            await query.message.reply_text(
                "A primeira compra para testar é só para quem ainda não "
                "comprou. Como você já comprou, escolha o plano de "
                + f"24 horas — R$ {PLANS['24h']['price']:.2f}".replace(
                    ".", ",")
                + ", ou outro plano no /start.")
            return

    # Estoque manual primeiro; se nao cobre, compra direto do
    # fornecedor (MultiPanel/Aqua) apos o Pix. So bloqueia se nenhum
    # dos dois libera — e o alerta diz o MOTIVO exato (2026-12-27),
    # inclusive quando quem testa e o proprio Douglas.
    if keys_store.count_available(plan.get("stock_plan", plan_id)) \
            < plan.get("qty", 1):
        mp_ok, mp_motivo = await _api_can_sell_reason(
            multipanel_integration.api_can_sell_reason, plan_id, plan)
        aqua_ok, aqua_motivo = (False, "")
        if not mp_ok:
            aqua_ok, aqua_motivo = await _api_can_sell_reason(
                aqua_integration.api_can_sell, plan_id, plan)
        if not mp_ok and not aqua_ok:
            await query.message.reply_text(
                "No momento estamos sem keys em estoque para este plano. "
                "Fale com o suporte e tente novamente em breve.")
            if plan_id in multipanel_api.product_map():
                motivo = f"MultiPanel: {mp_motivo}"
                dica = "Confira com /multipanel."
            elif plan_id in aqua_api.PLAN_DAYS:
                motivo = f"Aqua: {aqua_motivo}"
                dica = "Confira o saldo com /aqua."
            elif plan_id in ("gmail", "gmail10"):
                motivo = "Gmail e estoque manual, sem compra automatica."
                dica = "Reponha com /addkey gmail."
            else:
                motivo = "estoque manual zerado, sem fornecedor automatico."
                dica = f"Adicione com /addkey {plan.get('stock_plan', plan_id)} SUA-KEY."
            quem = "voce (dono) testou" if is_admin(user.id) else (
                f"cliente {user.first_name} (id {user.id}) tentou")
            log.warning("Pix bloqueado plano %s: %s", plan_id, motivo)
            if ADMIN_TELEGRAM_ID:
                try:
                    await context.bot.send_message(
                        chat_id=int(ADMIN_TELEGRAM_ID),
                        text=(f"⚠️ Compra bloqueada: {plan['label']} "
                              f"(plano {plan_id}) — {quem}.\n"
                              f"Motivo: {motivo}\n{dica}"))
                except Exception:
                    log.exception("Falha ao avisar admin sobre bloqueio")
            return

    price = RESELLER_PRICES[plan_id] if is_reseller_order else plan["price"]
    # Desconto de indicação: R$ 10 só nos planos de 7, 15 e 30 dias.
    # O crédito é só RESERVADO para este pedido: ele só é gasto
    # quando o pagamento confirma. Se o cliente gerar o Pix e não
    # pagar, o desconto volta em vez de sumir.
    wants_discount = (not is_reseller_order and plan_id in ("7d", "15d", "30d")
                      and referrals.credits_for(user.id) > 0)
    if wants_discount:
        price = round(price - 10.0, 2)
    order = orders_store.create_order(user.id, plan_id, price, reseller=is_reseller_order)
    discount = 0.0
    if wants_discount:
        if referrals.reserve_credit(user.id, order["order_id"]):
            discount = 10.0
        else:
            # Crédito acabou entre a checagem e a reserva: preço cheio.
            price = RESELLER_PRICES[plan_id] if is_reseller_order else plan["price"]
            orders_store.update_order(order["order_id"], price=price)
    if discount:
        await query.message.reply_text(
            "🎁 Desconto de indicação aplicado: R$ 10,00!")
    await query.message.reply_text(
        f"Gerando seu Pix de R$ {price:.2f}...".replace(".", ","))
    try:
        payment = create_pix_payment(
            order_id=order["order_id"],
            amount=price,
            description=f"ARCANJO MOD — key {plan['label']} ({order['order_id']})",
        )
    except requests.HTTPError:
        log.exception("Mercado Pago recusou o pagamento")
        referrals.release_credit(order["order_id"])
        await query.message.reply_text(
            "Não consegui gerar o Pix agora. Tente novamente em instantes "
            "ou fale com o suporte.")
        return

    orders_store.update_order(order["order_id"],
                              mp_payment_id=payment.get("id"))
    qr_code, qr_b64 = extract_pix_data(payment)

    if qr_b64:
        photo = io.BytesIO(base64.b64decode(qr_b64))
        await query.message.reply_photo(
            photo=photo,
            caption=f"Plano: {plan['label']} — R$ {price:.2f}\n"
                    f"Pedido: {order['order_id']}")
    text = (
        f"✅ Pix gerado! Pedido {order['order_id']}\n"
        f"Plano: {plan['label']} — R$ {price:.2f}\n\n"
        "Pague com o Pix copia e cola abaixo. Assim que o pagamento "
        "for confirmado, sua key chega aqui automaticamente.\n\n"
        f"`{qr_code or 'código indisponível'}`"
    )
    await query.message.reply_text(text, parse_mode="Markdown")


# ---------------- Admin (só o Douglas) ----------------

def _manual_stock_lines(counts, bonus_counts=None):
    """Estoque manual legível pro Douglas (pedido 2026-12-27): agrupado
    por mod, nome em português, SÓ planos com estoque > 0. Nada de
    código interno (tracexpubgios30 etc.) nem lista gigante de zeros;
    plano zerado vende pela compra automática dos fornecedores."""
    bonus_counts = bonus_counts or {}

    def item(plan_id, label):
        n = counts.get(plan_id, 0)
        if not n:
            return None
        bonus = bonus_counts.get(plan_id, 0)
        note = f" ({bonus} c/ bônus)" if bonus else ""
        return f"{label}: {n}{note}" if label else f"{n}{note}"

    groups = [
        ("Aqua", [("teste", "teste"), ("24h", "24h"), ("7d", "7d"),
                  ("15d", "15d"), ("30d", "30d")]),
        ("Athena Android", [("athenaandroid1", "1 dia"),
                            ("athenaandroid7", "7 dias"),
                            ("athenaandroid30", "30 dias")]),
        ("Athena iOS", [("athena1", "1 dia"), ("athena7", "7 dias"),
                        ("athena30", "30 dias")]),
        ("Ultima iOS", [("ultima1", "1 dia"), ("ultima7", "7 dias"),
                        ("ultima30", "30 dias")]),
        ("Certificado GBOX/ESIGN", [("certificado", None)]),
        ("Gmail", [("gmail", None)]),
    ]
    lines, shown = [], {"gmail10"}  # lote sai do mesmo estoque gmail
    for name, items in groups:
        parts = [item(pid, label) for pid, label in items]
        shown.update(pid for pid, _ in items)
        parts = [part for part in parts if part]
        if parts:
            lines.append(f"• {name}: " + " | ".join(parts))
    # Outros jogos agrupados pelo nome legível do plano (sem código).
    og = {}
    for pid, plan in PLANS.items():
        if not plan.get("other_game"):
            continue
        shown.add(pid)
        part = item(pid, plan.get("duration") or "")
        if part:
            og.setdefault(plan["label"].split(" — ")[0], []).append(part)
    for name, parts in og.items():
        lines.append(f"• {name}: " + " | ".join(parts))
    # Plano novo/extra com estoque não some da tela (nome legível).
    for pid, n in counts.items():
        if n and pid not in shown:
            label = PLANS.get(pid, {}).get("label", "Outro plano")
            lines.append(f"• {label}: {n}")
    return lines


def _format_stock(counts, bonus_counts, used):
    """Estoque curto pro Douglas bater o olho: só o que tem manual,
    resto é compra automática dos fornecedores."""
    lines = ["📦 ESTOQUE MANUAL (só o que tem)"]
    stock_lines = _manual_stock_lines(counts, bonus_counts)
    lines += stock_lines or ["• nenhum — tudo automático"]
    lines += ["",
              "🤖 Restante dos planos: compra automática dos "
              "fornecedores (sem estoque manual)",
              "👤 Contas level: automáticas direto da Aqua "
              "(saldo em /aqua)",
              f"✅ Já entregues no total: {used}",
              "Adicionar: /addkey PLANO KEY"]
    return "\n".join(lines)


async def stock_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("Comando restrito ao administrador.")
        return
    await update.message.reply_text(_format_stock(
        keys_store.count_by_plan(),
        keys_store.count_bonus_by_plan(),
        keys_store.count_used()))


async def removerultima_cmd(update, context):
    if not is_admin(update.effective_user.id): return
    args = context.args or []
    plan=resolve_plan_id(args[0]) if args else "gmail"
    qty = 1
    if len(args) > 1:
        try:
            qty = int(args[1])
            if qty <= 0:
                raise ValueError
        except ValueError:
            await update.message.reply_text(
                "Quantidade inválida. Usa assim: /removerultima gmail 2 "
                "(plano e quantas tirar). Sem número, tira só 1.")
            return
    removed_count = 0
    bonus_count = 0
    for _ in range(qty):
        removed = keys_store.remove_last_entry(plan)
        if not removed:
            break
        removed_count += 1
        if removed[1]:
            bonus_count += 1
    if removed_count:
        extra = ""
        if bonus_count == 1:
            extra = " O Gmail bônus pareado saiu junto."
        elif bonus_count > 1:
            extra = f" {bonus_count} Gmails bônus pareados saíram junto."
        if qty == 1:
            text = f"Removida a última de {plan}.{extra}"
        elif removed_count < qty:
            text = (f"Removidas {removed_count} de {plan} "
                    f"(pediu {qty}, mas só tinha {removed_count}).{extra}")
        else:
            text = f"Removidas {removed_count} de {plan}.{extra}"
        await update.message.reply_text(
            f"{text} Estoque: {keys_store.count_available(plan)}")
    else:
        await update.message.reply_text("Nada pra remover.")


_PEGAR_ALIASES = {
    "aqua1": "24h", "aqua24": "24h", "aqua24h": "24h",
    "aqua7": "7d", "aqua15": "15d", "aqua30": "30d",
    "aquateste": "teste",
}


async def pegar_cmd(update, context):
    """Dono pega 1 key do estoque manual pra ele mesmo (2026-12-30).

    Só dono, só no privado: tira UMA entrada do plano pedido do
    estoque manual (Gmail bônus pareado sai junto) e devolve a key
    pra ele em texto copiável. Sem Pix, sem venda. Sem argumento,
    lista o que tem em estoque e como usar.
    """
    if not update.effective_user or not is_admin(update.effective_user.id):
        return
    if update.effective_chat.type != "private":
        await update.message.reply_text(
            "Chefe, /pegar é só no privado do bot, pra key não "
            "aparecer no grupo.")
        return
    args = context.args or []
    uso = ("Uso: /pegar PLANO\n"
           "Exemplos: /pegar aqua30 (Aqua 30 dias) · /pegar aqua7 · "
           "/pegar aqua15 · /pegar aqua1 (24h) · /pegar teste · "
           "/pegar gmail · /pegar aa30 · /pegar athena30 · "
           "/pegar ultima30 · /pegar certificado")
    if not args:
        lines = _manual_stock_lines(keys_store.count_by_plan(),
                                    keys_store.count_bonus_by_plan())
        estoque = "\n".join(lines) if lines else "• nenhum plano com estoque manual"
        await update.message.reply_text(
            "🔑 Pegar key do estoque pra ti, Douglas.\n\n"
            "📦 Em estoque manual agora:\n" + estoque + "\n\n" + uso +
            "\n\nEle tira 1 do estoque e te manda a key aqui no privado.")
        return
    raw = args[0].strip().lower()
    plan = _PEGAR_ALIASES.get(raw) or resolve_plan_id(raw)
    if plan not in PLANS or plan == "gmail10":
        await update.message.reply_text(
            f"Plano '{args[0]}' não conheço, Douglas.\n" + uso)
        return
    entry = keys_store.pop_key_entry(
        f"pegar-dono-{int(time.time() * 1000)}",
        update.effective_user.id, plan)
    if not entry:
        await update.message.reply_text(
            f"Não tem nenhuma key de {args[0]} no estoque manual, "
            "Douglas. Nada foi tirado. Confere em /estoque.")
        return
    key, bonus, validity = entry
    label = PLANS.get(plan, {}).get("label", plan)
    text = (f"✅ Tirei do estoque pra ti, Douglas: {label}\n\n"
            f"`{key}`")
    if bonus:
        text += f"\n\nGmail bônus que veio pareado:\n`{bonus}`"
        if validity:
            text += f"\nValidade do bônus: {validity}"
    text += (f"\n\nRestaram {keys_store.count_available(plan)} "
             f"de {args[0]} no estoque manual.")
    await update.message.reply_text(text, parse_mode="Markdown")

async def addlote_cmd(update, context):
    if not is_admin(update.effective_user.id): return
    text=update.message.text or ""
    found=re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}[|:][^\s]+", text)
    added=sum(1 for item in found if keys_store.add_key("gmail", item))
    total=keys_store.count_available('gmail')
    await update.message.reply_text(
        f"✅ {added} Gmails adicionados. Estoque gmail: {total}. "
        f"Lote de 10: {'disponível' if total >= 10 else 'ainda não, precisa de 10'} "
        f"(sai desse mesmo estoque).")

def _extract_key_from_supplier_text(text):
    """Extrai key + Gmail bônus do texto colado do fornecedor.

    Retorna (key, gmail_bonus, validade_bonus, erro). Aceita
    "Key: ABC123" / "Key Root:\nABC123" / "Código de Login:\n123456" /
    "Código do AQUA Menu:\n123456" (e variantes com/sem acento)
    e bônus nos formatos
    "EMAIL|SENHA" ou "EMAIL:SENHA" (ex.: "Gmail grátis (Email|Pass):").
    Link ou texto comprido sem key é recusado pra não entrar lixo
    no estoque. O bônus é pareado com a key e entregue junto com ela;
    ele NÃO entra no estoque gmail avulso.
    """
    raw = (text or "").strip()
    bonus = None
    m_bonus = re.search(
        r"([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}[|:][^\s`]+)",
        raw)
    if m_bonus:
        bonus = m_bonus.group(1).strip("`").rstrip(").,;]")
    validity = None
    m_validity = re.search(
        r"(?i)(?:dura|validade|válido por|valido por)\s*:?\s*"
        r"([0-9]+\s*(?:[-–—a]\s*[0-9]+\s*)?(?:horas?|h|dias?))",
        raw)
    if m_validity:
        validity = re.sub(r"\s+", " ", m_validity.group(1)).strip()
        validity = validity.replace("–", "-").replace("—", "-")
    m = re.search(
        r"(?i)(?:\bkey(?:\s+root)?\b"
        r"|\bc[óo]digo\s+(?:(?:do|da|de)\s+)?"
        r"(?:aqua\s+menu|aqua|key|login|menu)\b)"
        r"\s*:\s*`?\s*"
        r"([A-Za-z0-9][A-Za-z0-9._-]{2,})", raw)
    if m:
        return m.group(1).strip("`.,;"), bonus, validity, None
    # Formato novo do fornecedor (26/12): cabecalho "Key Root, 1 dia"
    # (sem dois-pontos) e o codigo sozinho na linha seguinte, seguido
    # de instrucoes/link. Sem isto, o link das instrucoes fazia a
    # extracao recusar a key como "link".
    m2 = re.search(
        r"(?im)^[^\n]*\bkey(?:\s+root)?\b[^\n]*$\s*^\s*`?"
        r"([A-Za-z0-9][A-Za-z0-9._-]{3,})`?\s*$", raw)
    if m2:
        return m2.group(1).strip("`.,;"), bonus, validity, None
    if re.search(r"(://|\bwww\.|\bt\.me/)", raw, re.IGNORECASE) \
            or raw.startswith("@"):
        return None, bonus, validity, "link"
    if len(raw.split()) == 1 and raw:
        return raw.strip("`"), bonus, validity, None
    return None, bonus, validity, "sem_key"


async def _addkey_cmd_inner(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("Comando restrito ao administrador.")
        return
    if not context.args or len(context.args) < 2:
        await update.message.reply_text(
            "Uso: /addkey PLANO SUA-KEY-AQUI\n"
            "Exemplo: /addkey 7d SUA-KEY-AQUI\n"
            "Planos: teste, 24h, 7d, 15d, 30d, gmail, aa1, aa7, aa30 (Athena Android sem root), athena1, athena7, athena30, ultima1, ultima7, ultima30, certificado + outros jogos (nomes no /estoque)")
        return
    plan_id = resolve_plan_id(context.args[0])
    key = " ".join(context.args[1:]).strip()
    if plan_id == "gmail10":
        await update.message.reply_text(
            "O lote de 10 não tem estoque separado: ele sai do estoque gmail. "
            "Adicione as contas com /addlote colando a lista, ou uma por vez "
            "com /addkey gmail EMAIL:SENHA.")
        return
    if plan_id == "gmail" and len(re.findall(
            r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", key)) > 1:
        await update.message.reply_text(
            "Isso aí tem vários Gmails juntos. Para não entrar tudo como um só, "
            "use /addlote e cole a lista inteira.")
        return
    if plan_id not in PLANS:
        await update.message.reply_text(
            "Plano não reconhecido. Use: teste, 24h, 7d, 15d, 30d, gmail, aa1/aa7/aa30 (Athena Android sem root), athena1/7/30, ultima1/7/30, certificado + outros jogos (nomes no /estoque)\n"
            "Exemplo: /addkey 7d SUA-KEY-AQUI")
        return
    extracted = False
    gmail_bonus = None
    if plan_id == "certificado":
        # Certificado pode ser texto/link/código: guarda como veio.
        raw_text = update.message.text or ""
        parts = raw_text.split(None, 2)
        key = (parts[2] if len(parts) > 2 else key).strip()
        if keys_store.add_key(plan_id, key):
            await update.message.reply_text(
                f"✅ {PLANS[plan_id]['label']} adicionado. "
                f"Estoque desse plano: {keys_store.count_available(plan_id)}")
        else:
            await update.message.reply_text(
                "Não consegui adicionar (vazio ou já estava no estoque).")
        return
    bonus_validity = None
    bonus_duplicate = False
    if plan_id != "gmail":
        # Douglas cola o texto inteiro do fornecedor ("Key: 123456" +
        # Gmail grátis): guarda a key e o bônus pareado, nunca o textão.
        raw_text = update.message.text or ""
        parts = raw_text.split(None, 2)
        payload = parts[2] if len(parts) > 2 else key
        found, gmail_bonus, bonus_validity, err = _extract_key_from_supplier_text(payload)
        if err == "link":
            await update.message.reply_text(
                "⚠️ Isso parece um link, não uma key. Não adicionei nada. "
                "Confira e mande a key de verdade: /addkey PLANO SUA-KEY-AQUI")
            return
        if err or not found:
            await update.message.reply_text(
                "⚠️ Não achei a key nesse texto, então não adicionei nada. "
                "Mande só a key (/addkey PLANO SUA-KEY-AQUI) ou cole o texto "
                "do fornecedor com \"Key:\", \"Código de Login:\" ou "
                "\"Código do AQUA Menu:\" na frente "
                "do código.")
            return
        extracted = found != key
        key = found
        if (PLANS[plan_id].get("ios") or PLANS[plan_id].get("android_sem_root")
                or PLANS[plan_id].get("jarvis_android")
                or PLANS[plan_id].get("other_game")):
            gmail_bonus = None  # bônus Gmail é só das keys AQUA (root)
            bonus_validity = None
    if gmail_bonus and keys_store.bonus_exists(gmail_bonus):
        # Mesmo bônus já pareado/avulso: adiciona só a key, sem duplicar.
        bonus_duplicate = True
        gmail_bonus = None
        bonus_validity = None
    if keys_store.add_key(plan_id, key, bonus=gmail_bonus,
                          bonus_validity=bonus_validity):
        lines = [
            f"✅ Key de {PLANS[plan_id]['label']} adicionada. "
            f"Estoque desse plano: {keys_store.count_available(plan_id)}"]
        if extracted:
            if update.effective_chat and \
                    update.effective_chat.type == "private":
                lines.append(f"Extraí só a key do texto: {key}")
            else:
                lines.append("Extraí só a key do texto colado.")
        if gmail_bonus:
            validity_note = (f" (dura {bonus_validity})"
                             if bonus_validity else "")
            lines.append(
                f"🎁 Gmail bônus guardado junto com essa key{validity_note}: "
                "ele vai ser entregue junto pro cliente que comprar ela, "
                "e não entrou no estoque gmail avulso.")
        elif bonus_duplicate:
            lines.append(
                "⚠️ Vi um Gmail bônus nesse texto, mas ele já estava "
                "guardado no estoque, então não dupliquei. A key entrou "
                "sem bônus pareado.")
        await update.message.reply_text("\n".join(lines))
    else:
        await update.message.reply_text(
            "Não consegui adicionar (key vazia ou já estava no estoque).")


async def addkey_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Wrapper do /addkey: aceita plano e key separados por espaço OU
    quebra de linha (ex.: "/addkey aa1" e a key na linha de baixo) e
    SEMPRE responde ao dono — sucesso, erro ou uso. Nunca silêncio."""
    try:
        raw = (update.message.text or "") if update.message else ""
        # Reconstroi args do texto cru: quebra de linha/tab viram espaço,
        # então "/addkey aa1\nKEY" e "/addkey\naa1 KEY" funcionam igual.
        tokens = raw.split()
        if tokens and tokens[0].lower().lstrip("/").startswith("addkey"):
            context.args = tokens[1:]
        await _addkey_cmd_inner(update, context)
    except Exception:
        log.exception("Erro no /addkey")
        try:
            if update.message and update.effective_user and \
                    is_admin(update.effective_user.id):
                await update.message.reply_text(
                    "⚠️ Deu um erro aqui ao adicionar, Douglas — não "
                    "confirma que entrou. Manda /estoque pra conferir; "
                    "se não entrou, manda de novo assim, tudo na mesma "
                    "mensagem (pode ser com a key na linha de baixo):\n"
                    "/addkey aa1 SUA-KEY")
        except Exception:
            log.exception("Falha ao avisar erro do /addkey")


async def delivery_file_cmd(update: Update,
                            context: ContextTypes.DEFAULT_TYPE) -> None:
    """Admin manda aplicativo/video no privado com legenda simples
    (ex.: "athena android", "drip", "tracex video"); guardamos o
    file_id e ele passa a ir junto de toda key daquele mod.
    Sem legenda, tenta reconhecer pelo nome do arquivo (Aqua)."""
    if not update.effective_user or not is_admin(update.effective_user.id):
        return
    msg = update.message
    if not msg or msg.chat.type != "private":
        return
    caption = msg.caption or ""
    slot, info = delivery_files.slot_for_caption(caption)
    if slot == "?":
        await msg.reply_text(
            "Qual é esse, Douglas? Manda de novo com a legenda "
            f"completa: {info}.\nLista completa: /apps")
        return
    file_name = (msg.document.file_name or "") if msg.document else ""
    if file_name.lower().endswith(".tipa"):
        await msg.reply_text(
            "Esse arquivo .tipa é só pra aparelho com jailbreak, "
            "Douglas — não salvo ele pra entrega, pra não mandar "
            "o arquivo errado pro cliente comum. Manda o IPA "
            "non-jailbreak com a legenda do mod (ex.: tracex).")
        return
    is_video_file = bool(msg.video) or file_name.lower().endswith(
        (".mp4", ".mov", ".mkv"))
    if not slot and msg.document and not is_video_file:
        slot = delivery_files.slot_for_name(file_name)
        info = False
    if not slot and is_video_file and not caption.strip():
        slot, info = "video", True  # video sem legenda = Aqua (antes)
    if not slot:
        await msg.reply_text(
            "Não reconheci esse arquivo, Douglas. Manda ele de "
            "novo aqui no privado com a legenda do mod, assim:\n"
            "athena android · athena ios · ultima ios · drip · "
            "aimx · tracex\n"
            "Vídeo de instalação: mesma legenda + video "
            "(ex.: drip video).\n"
            "Lista completa do que já está salvo e do que falta: "
            "/apps")
        return
    if is_video_file and not info:
        await msg.reply_text(
            "Isso é um vídeo, Douglas. Se é o vídeo de instalação "
            "desse mod, manda de novo com a legenda + video "
            "(ex.: drip video). Não salvei como aplicativo.")
        return
    if msg.video:
        delivery_files.save_slot(slot, msg.video.file_id, "video")
    elif msg.document:
        delivery_files.save_slot(
            slot, msg.document.file_id,
            "video" if info else "document")
    else:
        return
    data = delivery_files.load()
    saved = sum(1 for m in delivery_files.MOD_APPS
                if data.get(delivery_files.app_slot(m), {})
                .get("file_id"))
    await msg.reply_text(
        f"✅ {delivery_files.label_for_slot(slot)} salvo pra "
        "entrega automática junto da key.\n"
        f"Aplicativos de mod salvos: {saved} de "
        f"{len(delivery_files.MOD_APPS)}. Ver o que falta: /apps")


async def apps_cmd(update: Update,
                   context: ContextTypes.DEFAULT_TYPE) -> None:
    """/apps: dono ve quais aplicativos ja estao salvos no bot
    (cliente recebe o arquivo) e quais faltam (cliente recebe so
    o canal de arquivos). So Douglas, so privado."""
    if not update.effective_user or not is_admin(update.effective_user.id):
        return
    if update.effective_chat.type != "private":
        await update.message.reply_text(
            "Vê no privado do bot, Douglas: /apps")
        return
    text = delivery_files.apps_status_text()
    # Telegram corta em 4096: manda em partes se precisar.
    while text:
        part, text = text[:3900], text[3900:]
        if text:
            cut = part.rfind("\n")
            if cut > 0:
                part, text = part[:cut], part[cut + 1:] + text
        await update.message.reply_text(part)


async def receipts_here_cmd(update: Update,
                            context: ContextTypes.DEFAULT_TYPE) -> None:
    """Admin marca onde postar comprovantes de venda (tópico do grupo)."""
    if not is_admin(update.effective_user.id):
        return
    msg = update.message
    receipts.save(msg.chat_id, msg.message_thread_id)
    daily_post.remember_group(msg.chat_id)
    await msg.reply_text(
        "✅ Comprovantes de venda serão postados aqui automaticamente.")


async def grupoaqui_cmd(update: Update,
                        context: ContextTypes.DEFAULT_TYPE) -> None:
    """Admin marca o grupo oficial (post diário vai pro tópico geral)."""
    if not is_admin(update.effective_user.id):
        return
    msg = update.message
    if msg.chat.type == "private":
        await msg.reply_text(
            "Manda /grupoaqui dentro do grupo, no tópico geral.")
        return
    daily_post.remember_group(msg.chat_id)
    await msg.reply_text(
        "✅ Grupo salvo. Todo dia às 10h posto a oferta aqui no geral. "
        "Pra testar agora, manda /postdiario no meu privado.")


async def postdiario_cmd(update: Update,
                         context: ContextTypes.DEFAULT_TYPE) -> None:
    """Admin força o post diário de hoje agora (teste)."""
    if not is_admin(update.effective_user.id):
        return
    msg = update.message
    if msg.chat.type != "private":
        daily_post.remember_group(msg.chat_id)
    ok, reason = await daily_post.post_now(context.bot, force=True)
    await msg.reply_text(
        "✅ Post diário enviado no grupo (tópico geral)."
        if ok else f"⚠️ Não postei: {reason}.")


def _announcement_cmd(key: str, label: str):
    """Cria comando admin que posta o anúncio do mod no grupo geral."""
    async def handler(update: Update,
                      context: ContextTypes.DEFAULT_TYPE) -> None:
        if not is_admin(update.effective_user.id):
            return
        msg = update.message
        if msg.chat.type != "private":
            daily_post.remember_group(msg.chat_id)
        ok, reason = await daily_post.post_announcement(context.bot, key)
        await msg.reply_text(
            f"✅ Anúncio {label} enviado no grupo (tópico geral)."
            if ok else f"⚠️ Não postei o anúncio {label}: {reason}.")
    return handler


async def tabelahoje_cmd(update: Update,
                         context: ContextTypes.DEFAULT_TYPE) -> None:
    """Admin força a tabela iOS de hoje (imagem) no grupo geral."""
    if not is_admin(update.effective_user.id):
        return
    msg = update.message
    if msg.chat.type != "private":
        daily_post.remember_group(msg.chat_id)
    ok, reason = await daily_post.post_table_now(context.bot, force=True)
    await msg.reply_text(
        f"✅ Tabela {reason} enviada no grupo (tópico geral)."
        if ok else f"⚠️ Não postei a tabela: {reason}.")


anuncioiphone_cmd = _announcement_cmd("iphone", "ATHENA iOS")
anunciocry4me_cmd = _announcement_cmd("cry4me", "CRY4ME Android")
anunciomagic_cmd = _announcement_cmd("magic", "MAGIC Android")


_flood: dict[int, list[float]] = {}

# Mensagens do grupo que a IA já respondeu: (chat_id, message_id) -> ts.
# Evita resposta duplicada quando o cliente edita a mesma mensagem.
_ai_answered_msgs: dict[tuple[int, int], float] = {}


def _norm_text(text: str) -> str:
    """Minúsculas sem acento, para casar gatilhos com/sem acentuação."""
    t = unicodedata.normalize("NFKD", (text or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


# Pedidos de suporte/venda que acordam a IA no grupo mesmo sem "?".
_GROUP_STRONG_KEYWORDS = (
    "tela preta", "nao baixa", "nao carrega", "nao instala",
    "nao abre", "nao entra", "nao funciona", "nao consigo",
    "menu nao aparece", "menu nao abre", "sem menu", "deu erro",
    "erro", "problema", "travou", "travando", "ajuda", "suporte",
    "como compro", "como compra", "como faco", "como resolve",
    "como resolver", "comprar", "compra", "quanto custa",
    "quanto e", "preco", "valor", "pix", "pagamento", "pagar",
    "estoque", "tem key", "tem chave", "key", "chave", "root",
    "bootloader", "kernel", "certificado", "gbox", "esign",
    "atualiza", "update", "ban", "unban", "sumiu", "incompativel",
    "reset", "resetar", "vinculada", "vinculado", "compativel",
    "ios 27", "hwid", "installation cancelled",
    "instalacao cancelada", "cancelled by user", "usb debugging",
    "depuracao usb",
    "indica", "desconto", "referral", "discount", "buy", "price",
    "how much", "payment", "help", "precio", "black screen",
    "pantalla negra", "no descarga", "no instala", "no abre",
)
_GROUP_PRODUCT_WORDS = (
    "athena", "aqua", "ultima", "oxide", "mod", "launcher",
    "iphone", "ios", "android", "gmail", "conta", "pubg", "valorant",
    "delta force", "counterflame", "call of duty", "codm", "tracex",
    "oasis", "vnhax", "kingmod", "zolocheats", "obsidian",
)
_GROUP_QUESTION_WORDS = (
    "como", "qual", "quais", "onde", "quando", "porque", "por que",
    "funciona", "serve", "precisa", "consigo", "posso", "tem",
    "baixar", "instalar", "abrir", "resolver", "ativar", "usar",
)


def group_ai_should_respond(text: str, mentioned: bool = False,
                            replied: bool = False,
                            owner_calls: bool = False) -> bool:
    """True se a mensagem do grupo deve acordar a IA de atendimento.

    Pergunta casual sem relação com a loja ("alguém online?") não
    dispara; suporte/venda ("tela preta no Athena?") dispara mesmo
    sem menção. Menção, resposta ao bot e o dono chamando sempre.
    """
    if mentioned or replied or owner_calls:
        return True
    low = _norm_text(text)
    for k in _GROUP_STRONG_KEYWORDS:
        if " " in k:
            if k in low:
                return True
        elif re.search(rf"\b{re.escape(k)}s?\b", low):
            return True
    has_product = any(
        re.search(rf"\b{re.escape(w)}\b", low)
        for w in _GROUP_PRODUCT_WORDS)
    if not has_product:
        return False
    if "?" in (text or ""):
        return True
    return any(
        re.search(rf"\b{re.escape(w)}\b", low)
        for w in _GROUP_QUESTION_WORDS)


def _group_support_fallback(text: str) -> str | None:
    """Resposta reserva se a IA falhar/limitar numa pergunta de suporte.

    Sem isso, uma falha da IA deixava o cliente do grupo sem resposta.
    """
    low = _norm_text(text)
    if "ios 27" in low or ("27" in low and "iphone" in low):
        return ("⚠️ O Athena de iPhone funciona nos aparelhos "
                "com iOS abaixo do 27. Antes de comprar, confere "
                "tua versão em Ajustes > Geral > Sobre. 👊")
    if ("installation cancelled" in low or "cancelled by user" in low
            or "instalacao cancelada" in low):
        return ("Erro Installation cancelled by user no Athena: "
                "desliga o modo/opções de desenvolvedor, a depuração "
                "USB e o root temporário, apaga o Oxide original por "
                "completo e tenta instalar de novo pelo Athena "
                "Launcher. 👊")
    if "hwid" in low or ("ban" in low and "athena" in low
                         and "iphone" not in low and "ios" not in low):
        return ("Ban no Athena Android: só DEPOIS do ban, dentro do "
                "Athena vai em Sistema > Segurança & HWID e aperta "
                "\"HWID Sıfırla (Yeniden Başlat)\" / "
                "\"Cihaz Kilidini Aç\" pra resetar o HWID e "
                "reiniciar. Depois entra com uma conta NOVA e tenta "
                "de novo. ⚠️ Não reseta o HWID em conta que está "
                "funcionando, porque a troca pode dar ban. Isso não "
                "é reset de key e não garante desban. 👊")
    if "reset" in low or "vinculad" in low:
        return ("Reset de key Athena Android é proibido por "
                "segurança: 1 key fica vinculada ao aparelho onde "
                "ativou e não libera pra outro. 👊")
    if "compativel" in low or "incompativel" in low:
        return ("O Athena Android não é compatível com todos os "
                "aparelhos, pode não funcionar em alguns celulares. "
                "Manda o modelo do teu aparelho aqui que a gente vê. 👊")
    if "tela preta" in low or "black screen" in low:
        return ("Pra tela preta no Athena: apaga o jogo e instala de novo "
                "pelo Athena Launcher. Antes confere: Oxide original "
                "apagado, opções de desenvolvedor desligadas, root "
                "temporário desligado e 3–4 GB livres no celular. Cola a "
                "key no launcher, aperta Download & Install e não fecha "
                "até terminar. Se continuar, é problema conhecido da "
                "versão 1.3 e o desenvolvedor está corrigindo. 👊")
    if any(k in low for k in ("nao baixa", "nao carrega", "nao instala",
                              "menu nao aparece", "menu nao abre",
                              "nao abre", "nao entra")):
        return ("Confere na ordem: apaga o Oxide original por completo, "
                "desliga opções de desenvolvedor e root temporário, deixa "
                "3–4 GB livres, cola a key no Athena Launcher, aperta "
                "Update/Download & Install no menu e permite o launcher "
                "instalar, sem fechar até terminar. Se continuar, manda "
                "um print do erro aqui que a gente vê. 👊")
    if any(k in low for k in ("erro", "problema", "nao funciona",
                              "nao consigo", "travou", "ajuda",
                              "suporte")):
        return ("Manda um print do erro que aparece na tela, com o nome "
                "do mod (Athena Android, AQUA root ou iPhone), que a "
                "gente te passa o passo certo. 👊")
    return None


def _mark_ai_answered(msg) -> None:
    if msg is not None and msg.chat.type != "private":
        _ai_answered_msgs[(msg.chat_id, msg.message_id)] = time.time()


async def welcome(update: Update,
                  context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.message
    if not msg or not msg.new_chat_members:
        return
    for member in msg.new_chat_members:
        if member.is_bot:
            continue
        name = member.first_name or "amigo"
        await msg.reply_text(
            f"Bem-vindo(a), {name}! 👋\n"
            "🔥 ARCANJO MOD — key AQUA para Oxide (Android com root)\n"
            + ("💰 Teste R$ %.2f · 24h R$ %.2f · 7 dias R$ %.2f · "
             "15 dias R$ %.2f · 30 dias R$ %.2f\n" % (
                 PLANS['teste']['price'], PLANS['24h']['price'],
                 PLANS['7d']['price'], PLANS['15d']['price'],
                 PLANS['30d']['price'])).replace(".", ",")
            + "🛒 Comprar com entrega automática: @oultimooxide_bot\n"
            "❓ Dúvida? Pergunta aqui no grupo que a gente responde.")


_last_leave_delete_alert = 0.0


async def hide_left_member(update: Update,
                           context: ContextTypes.DEFAULT_TYPE) -> None:
    """Apaga a mensagem de serviço "fulano saiu" (pedido do Douglas
    2026-12-30): o grupo não mostra quem saiu. Só saída — entrada e
    todo o resto ficam como estão."""
    global _last_leave_delete_alert
    msg = update.message
    if not msg or not msg.left_chat_member:
        return
    try:
        await msg.delete()
    except Exception as exc:  # sem permissão de apagar etc.
        log.warning("Não consegui apagar mensagem de saída do grupo "
                    "%s: %s", msg.chat_id, exc)
        now = time.time()
        if ADMIN_TELEGRAM_ID and now - _last_leave_delete_alert > 3600:
            _last_leave_delete_alert = now
            try:
                await context.bot.send_message(
                    chat_id=int(ADMIN_TELEGRAM_ID),
                    text=("⚠️ Não consegui apagar a mensagem de quem "
                          "saiu do grupo. Confere se o bot continua "
                          "administrador com permissão de apagar "
                          f"mensagens. Motivo: {exc}"))
            except Exception:
                pass


def sales_summary_text() -> str:
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    sold, total = 0, 0.0
    for order in orders_store.list_all_orders():
        if order.get("status") not in ("paid", "delivered"):
            continue
        try:
            created = datetime.fromisoformat(order.get("created_at", ""))
        except ValueError:
            continue
        if created >= since:
            sold += 1
            total += float(order.get("price") or 0)
    total_txt = f"{total:.2f}".replace(".", ",")
    lines = ["📊 RESUMO — ÚLTIMAS 24H",
             f"💰 Vendas pagas: {sold}",
             f"💵 Total recebido: R$ {total_txt}",
             "———",
             "📦 Estoque manual (só o que tem):"]
    stock_lines = _manual_stock_lines(keys_store.count_by_plan())
    lines += stock_lines or ["• nenhum — tudo automático"]
    lines += ["🤖 Restante dos planos: compra automática dos "
              "fornecedores (sem estoque manual)",
              f"✅ Já entregues no total: {keys_store.count_used()}"]
    return "\n".join(lines)


async def resumo_cmd(update: Update,
                     context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update.effective_user.id):
        return
    await update.message.reply_text(sales_summary_text())


async def divulgadores_cmd(update: Update,
                           context: ContextTypes.DEFAULT_TYPE) -> None:
    """Resumo de comissão dos divulgadores (só do dono).

    Junta as vendas pagas que vieram pelo link pessoal do
    /indicacao de cada divulgador, separa por plano (1d/7d/30d)
    e calcula a comissão da semana (R$ 2,50/8,00/12,00).
    Cliente comum não vê nada: sem resposta pra quem não é dono.
    """
    if not is_admin(update.effective_user.id):
        return
    data = referrals.load_all()
    orders = orders_store.list_all_orders()
    # Nome guardado quando a pessoa pegou o link no /indicacao;
    # por cima, tenta o nome atual no Telegram (nome, sobrenome
    # e @usuario). Se a busca falhar, fica o guardado; sem
    # nenhum dos dois, o resumo mostra só o ID.
    names = {str(k): v for k, v in (data.get("names") or {}).items()
             if v}
    # Todo divulgador conhecido, mesmo sem venda na semana, pra
    # o painel mostrar nome de quem não escolheu / não vendeu.
    referrer_ids = divulgadores.known_divulgadores(data, orders)
    for referrer_id in referrer_ids:
        try:
            chat = await context.bot.get_chat(int(referrer_id))
            label = divulgadores.display_name(
                chat.first_name, chat.last_name, chat.username)
            if label:
                names[referrer_id] = label
                referrals.remember_name(int(referrer_id), label)
        except Exception:
            pass  # busca falhou: vale o nome guardado, ou o ID
    await update.message.reply_text(
        divulgadores.summary_text(data, orders, PLANS, names))


# Aviso de vencimento da key (renovação): duração e antecedência por plano.
# Gmail não entra. Pedidos antigos sem delivered_at são ignorados (sem spam).
EXPIRY_PLANS = {
    "teste": (timedelta(days=1), timedelta(hours=3)),
    "24h": (timedelta(days=1), timedelta(hours=3)),
    "7d": (timedelta(days=7), timedelta(hours=24)),
    "15d": (timedelta(days=15), timedelta(hours=24)),
    "30d": (timedelta(days=30), timedelta(hours=24)),
}


def expiry_reminder_due(order: dict, now_utc: datetime) -> bool:
    """True se o pedido entregue está na janela de aviso de vencimento."""
    spec = EXPIRY_PLANS.get(order.get("plan_id"))
    if not spec or order.get("status") != "delivered":
        return False
    if order.get("expiry_reminded"):
        return False
    try:
        delivered = datetime.fromisoformat(order.get("delivered_at") or "")
    except ValueError:
        return False
    if delivered.tzinfo is None:
        delivered = delivered.replace(tzinfo=timezone.utc)
    duration, lead = spec
    expiry = delivered + duration
    return expiry - lead <= now_utc < expiry


async def _daily_summary(app) -> None:
    last_sent = None
    while True:
        await asyncio.sleep(60)
        try:
            for cut_id in resellers.cut_expired():
                for chat_id, text in (
                    (cut_id, "⛔ Seu acesso de revendedor foi cortado automaticamente: "
                             "passaram 7 dias sem venda/compra.\n" + resellers.WARNING),
                    (ADMIN_TELEGRAM_ID, f"⛔ Revendedor {cut_id} cortado automaticamente (7 dias sem venda/compra).")):
                    if chat_id:
                        try: await app.bot.send_message(chat_id=int(chat_id), text=text)
                        except Exception: log.exception("Falha avisar corte revendedor")
        except Exception:
            log.exception("Falha corte revendedores vencidos")
        # Lembrete de Pix pendente (30 min a 24h, uma vez por pedido).
        try:
            now_utc = datetime.now(timezone.utc)
            for order in orders_store.list_all_orders():
                if order.get("status") != "pending" or order.get("reminded"):
                    continue
                try:
                    created = datetime.fromisoformat(
                        order.get("created_at", ""))
                except ValueError:
                    continue
                age = now_utc - created
                if timedelta(minutes=30) <= age <= timedelta(hours=24):
                    orders_store.update_order(
                        order["order_id"], reminded=True)
                    plan = PLANS.get(order["plan_id"], {})
                    await app.bot.send_message(
                        chat_id=order["telegram_id"],
                        text=("⏰ Seu Pix ainda está pendente.\n"
                              f"Plano: {plan.get('label', order['plan_id'])}"
                              f" — R$ {order['price']:.2f}\n"
                              "Pagando, a key chega automaticamente aqui. "
                              "Se o código venceu, toque em /start e "
                              "gere outro."))
        except Exception:
            log.exception("Falha no lembrete de Pix pendente")
        # Aviso de vencimento da key (uma vez por pedido, flag persistida).
        try:
            now_utc = datetime.now(timezone.utc)
            for order in orders_store.list_all_orders():
                if not expiry_reminder_due(order, now_utc):
                    continue
                orders_store.update_order(
                    order["order_id"], expiry_reminded=True)
                plan_id = order["plan_id"]
                plan = PLANS.get(plan_id, {})
                if order.get("reseller"):
                    await app.bot.send_message(
                        chat_id=order["telegram_id"],
                        text=("⏰ Sua key de revenda de "
                              f"{plan.get('duration', plan_id)} está "
                              "perto de vencer.\nRenove na área do "
                              "revendedor: /revenda"))
                    continue
                lead_txt = ("cerca de 3 horas" if plan_id in ("teste", "24h")
                            else "cerca de 1 dia")
                renew_ids = (["24h", "7d", "15d", "30d"]
                             if plan_id == "teste" else [plan_id])
                await app.bot.send_message(
                    chat_id=order["telegram_id"],
                    text=("⏰ Sua key está perto de vencer!\n"
                          f"Plano: {plan.get('label', plan_id)} — "
                          f"vence em {lead_txt}.\n"
                          "Renove agora pra não ficar sem acesso:"),
                    reply_markup=plans_keyboard(plan_ids=renew_ids))
        except Exception:
            log.exception("Falha no aviso de vencimento")
        try:
            await daily_post.maybe_post(app.bot)
        except Exception:
            log.exception("Falha no post diário do grupo")
        now_br = datetime.now(timezone(timedelta(hours=-3)))
        if now_br.hour == 21 and last_sent != now_br.date():
            last_sent = now_br.date()
            if ADMIN_TELEGRAM_ID:
                try:
                    await app.bot.send_message(
                        chat_id=ADMIN_TELEGRAM_ID,
                        text=sales_summary_text())
                except Exception:
                    log.exception("Falha no resumo diário")


async def ia_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update.effective_user.id):
        return
    await update.message.reply_text(
        await asyncio.to_thread(ai_chat.diagnose))



# Pacote de prints pra ensinar: Telegram manda álbum de no máximo 10
# fotos por vez, cada foto separada com o mesmo media_group_id. Pra
# ensinar com 20+ prints, o Douglas manda álbuns seguidos com legenda
# /ensinar: juntamos os álbuns que chegam em sequência num pacote só
# de até 50 prints e processamos em lotes de 5 por chamada de visão
# (50 prints = 10 lotes), salvando cada lote assim que aprende: se um
# lote falhar, os anteriores já estão salvos (salvamento parcial).
TEACH_PACKAGE_MAX = 50
TEACH_PACKAGE_QUIET_SECONDS = 25
TEACH_BATCH_SIZE = 5
_teach_packages: dict[int, dict] = {}

async def _download_file(context, file_id):
    """Baixa um print com uma nova tentativa. (bytes|None, motivo|None)"""
    last_reason = None
    for attempt in range(2):
        try:
            f = await context.bot.get_file(file_id)
            return bytes(await f.download_as_bytearray()), None
        except Exception as exc:
            log.exception("Falha ao baixar print do /ensinar")
            last_reason = f"não consegui baixar a foto do Telegram ({type(exc).__name__})"
            if attempt == 0:
                await asyncio.sleep(2)
    return None, last_reason

async def _learn_from_file_id(context, file_id, note=""):
    """Um print só (legenda /ensinar ou encaminhado). (texto|None, motivo|None)"""
    data, reason = await _download_file(context, file_id)
    if data is None:
        return None, reason
    try:
        return await asyncio.to_thread(
            ai_chat.extract_teaching_from_image_detailed, data, note)
    except Exception as exc:
        log.exception("Falha ao aprender de print")
        return None, f"erro interno ao ler o print ({type(exc).__name__})"

async def _process_teach_package(context, chat_id: int) -> None:
    # Espera o pacote parar de chegar (silêncio) ou encher o limite:
    # álbum seguinte enviado logo depois entra no mesmo ensino.
    started = time.time()
    while time.time() - started < 180:
        pkg = _teach_packages.get(chat_id)
        if pkg is None:
            return
        if len(pkg["file_ids"]) >= TEACH_PACKAGE_MAX:
            break
        if time.time() - pkg.get("updated_at", started) >= TEACH_PACKAGE_QUIET_SECONDS:
            break
        await asyncio.sleep(0.5)
    pkg = _teach_packages.pop(chat_id, None)
    if not pkg or not pkg.get("teach"):
        return
    file_ids = pkg["file_ids"][:TEACH_PACKAGE_MAX]
    excess = pkg.get("excess", 0)
    learned_items = []
    duplicate_notes = []
    reasons = []
    # Lotes de até 5 prints por chamada de visão, juntando o resumo de
    # cada lote; falha num lote/print não descarta o resto do pacote.
    total_batches = (len(file_ids) + TEACH_BATCH_SIZE - 1) // TEACH_BATCH_SIZE
    for i in range(0, len(file_ids), TEACH_BATCH_SIZE):
        batch_ids = file_ids[i:i + TEACH_BATCH_SIZE]
        if total_batches > 1:
            try:
                await context.bot.send_message(
                    chat_id=chat_id,
                    text=(f"🧠 Aprendendo lote {i // TEACH_BATCH_SIZE + 1}/"
                          f"{total_batches} ({len(batch_ids)} prints) do "
                          f"pacote de {len(file_ids)}..."))
            except Exception:
                log.exception("Falha ao avisar progresso do pacote")
        images = []
        for file_id in batch_ids:
            data, reason = await _download_file(context, file_id)
            if data is None:
                reasons.append(reason or "motivo desconhecido")
            else:
                images.append(data)
        if not images:
            continue
        try:
            learned, reason = await asyncio.to_thread(
                ai_chat.extract_teaching_from_images_detailed,
                images, pkg.get("note", ""))
        except Exception as exc:
            log.exception("Falha ao aprender de lote de prints")
            learned, reason = None, f"erro interno ao ler os prints ({type(exc).__name__})"
        if (not learned and len(images) > 1 and reason
                and "não achou conteúdo útil" in reason):
            # IA leu o lote mas não achou conteúdo: tenta print por
            # print. Erro HTTP/timeout não repete print a print (seria
            # o mesmo erro, demorando muito); o lote fica no motivo.
            for data in images:
                try:
                    one, one_reason = await asyncio.to_thread(
                        ai_chat.extract_teaching_from_image_detailed,
                        data, pkg.get("note", ""))
                except Exception as exc:
                    one, one_reason = None, f"erro interno ({type(exc).__name__})"
                if one:
                    try:
                        res = ai_chat.add_teaching_detailed(one)
                        if res["status"] == "duplicate":
                            duplicate_notes.append(res["index"])
                        else:
                            learned_items.append(res["saved_text"] or one)
                    except Exception as exc:
                        reasons.append(f"li o print mas não consegui salvar ({type(exc).__name__})")
                else:
                    reasons.append(one_reason or reason or "motivo desconhecido")
            continue
        if learned:
            try:
                res = ai_chat.add_teaching_detailed(learned)
                if res["status"] == "duplicate":
                    duplicate_notes.append(res["index"])
                else:
                    learned_items.append(res["saved_text"] or learned)
                continue
            except Exception as exc:
                log.exception("Falha ao salvar ensinamento do pacote")
                reason = f"li os prints mas não consegui salvar ({type(exc).__name__})"
        reasons.append(reason or "motivo desconhecido")
    total = len(ai_chat.list_teachings())
    if learned_items:
        lines = [f"{i}. {x[:220]}" for i, x in enumerate(learned_items, 1)]
        text = (f"✅ Aprendi do pacote de {len(file_ids)} print(s)! "
                f"Agora são {total} ensinamento(s).\n" + "\n".join(lines))
        if duplicate_notes:
            nums = ", ".join(f"nº {n}" for n in dict.fromkeys(duplicate_notes))
            text += f"\n👍 Parte repetida não salvei de novo: já sabia disso ({nums})."
        if reasons:
            text += f"\n⚠️ Parte não entrou: " + "; ".join(
                f"{reasons.count(r)}x {r}" for r in dict.fromkeys(reasons)) + "."
        if excess:
            text += (f"\n⚠️ {excess} print(s) passaram do limite de "
                     f"{TEACH_PACKAGE_MAX} por pacote e ficaram de fora; "
                     "manda eles num pacote novo com /ensinar.")
        text += "\nVer todos: /ensinamentos · Tirar um: /desensinar NUMERO"
    elif duplicate_notes and not reasons:
        nums = ", ".join(f"nº {n}" for n in dict.fromkeys(duplicate_notes))
        text = (f"👍 Já sabia disso, Douglas: o pacote de {len(file_ids)} "
                f"print(s) repete ensinamento(s) que já tenho ({nums}), "
                f"então não salvei de novo. Continuam {total} ensinamento(s).\n"
                "Ver todos: /ensinamentos · Tirar um: /desensinar NUMERO")
    else:
        detail = "; ".join(
            f"{reasons.count(r)}x {r}" for r in dict.fromkeys(reasons)) or "motivo desconhecido"
        text = (f"Não consegui aprender dos {len(file_ids)} print(s) desse "
                f"pacote, Douglas. Motivo: {detail}. "
                "Manda o mesmo pacote de novo com a legenda /ensinar que "
                "eu tento outra vez.")
    try:
        await context.bot.send_message(chat_id=chat_id, text=text[:4000])
    except Exception:
        log.exception("Falha ao avisar aprendizado do pacote")

async def ensinar_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Admin ensina a IA direto no privado: /ensinar texto do ensinamento."""
    if not is_admin(update.effective_user.id):
        return
    if update.effective_chat.type != "private":
        await update.message.reply_text("Ensina no privado do bot, Douglas, pra ninguém ver."); return
    text = " ".join(context.args or []).strip()
    if len(text) < 3:
        await update.message.reply_text(
            "Uso: /ensinar e o texto que a IA deve aprender.\n"
            "Exemplo: /ensinar Horário de atendimento é das 8h às 22h.\n"
            "Com print: manda a foto no privado com a legenda /ensinar."); return
    try:
        res = ai_chat.add_teaching_detailed(text)
    except Exception:
        log.exception("Falha ao salvar ensinamento")
        await update.message.reply_text("Não consegui salvar agora. Tenta de novo em instantes."); return
    if res["status"] == "duplicate":
        await update.message.reply_text(
            f"👍 Já sabia disso, Douglas: é o ensinamento nº {res['index']}, "
            f"não salvei de novo. Continuam {res['total']} ensinamento(s).\n"
            "Ver todos: /ensinamentos · Tirar um: /desensinar NUMERO"); return
    note = " Salvei só a parte nova, o resto já sabia." if res["status"] == "partial" else ""
    await update.message.reply_text(
        f"✅ Aprendido!{note} Agora são {res['total']} ensinamento(s) valendo nas respostas da IA.\n"
        "Ver todos: /ensinamentos · Tirar um: /desensinar NUMERO")

async def ensinamentos_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update.effective_user.id):
        return
    if update.effective_chat.type != "private":
        await update.message.reply_text("Vê no privado do bot, Douglas."); return
    items = ai_chat.list_teachings()
    if not items:
        await update.message.reply_text("Nenhum ensinamento ainda. Manda /ensinar e o texto."); return
    lines = [f"{i}. {x[:180]}" for i, x in enumerate(items, 1)]
    await update.message.reply_text(
        "🧠 Ensinamentos da IA:\n" + "\n".join(lines)
        + "\n\nTirar um: /desensinar NUMERO")

async def desensinar_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update.effective_user.id):
        return
    if update.effective_chat.type != "private":
        await update.message.reply_text("Tira no privado do bot, Douglas."); return
    number = None
    if context.args:
        try: number = int(context.args[0])
        except ValueError:
            await update.message.reply_text("Uso: /desensinar NUMERO (o número que aparece no /ensinamentos)."); return
    removed = ai_chat.remove_teaching(number)
    if removed is None:
        await update.message.reply_text("Não achei esse ensinamento. Vê a lista no /ensinamentos."); return
    await update.message.reply_text(f"🗑️ Tirei este ensinamento:\n{removed[:300]}")

async def multipanel_cmd(update: Update,
                         context: ContextTypes.DEFAULT_TYPE) -> None:
    """/multipanel: saldo + produtos/product_ids. So Douglas, so privado.
    Nao mostra a chave da API; venda automatica segue desligada ate
    MULTIPANEL_API_ENABLED=1 + MULTIPANEL_PRODUCT_MAP no Render."""
    if not update.effective_user or not is_admin(update.effective_user.id):
        return
    if update.effective_chat.type != "private":
        await update.message.reply_text(
            "Ve no privado do bot, Douglas, pra ninguem ver saldo/preco.")
        return
    if not multipanel_api.api_key_configured():
        await update.message.reply_text(
            "⚠️ MULTIPANEL_API_KEY nao esta no Render (Environment). "
            "Sem ela nao consigo ler saldo/produtos.")
        return
    await update.message.reply_text("🌐 Consultando o MultiPanel...")
    try:
        chunks = await asyncio.to_thread(
            multipanel_integration.fetch_report)
    except multipanel_api.MultiPanelError as exc:
        await update.message.reply_text(
            f"⚠️ MultiPanel nao respondeu: {exc.code} {exc.message}".strip())
        return
    except Exception:
        log.exception("Falha no /multipanel")
        await update.message.reply_text(
            "⚠️ Deu erro consultando o MultiPanel. Tenta de novo.")
        return
    for chunk in chunks:
        await update.message.reply_text(chunk)


async def aqua_cmd(update: Update,
                   context: ContextTypes.DEFAULT_TYPE) -> None:
    """/aqua: saldo da carteira Aqua + custo por plano. So Douglas,
    so privado. Nao mostra a chave da API."""
    if not update.effective_user or not is_admin(update.effective_user.id):
        return
    if update.effective_chat.type != "private":
        await update.message.reply_text(
            "Ve no privado do bot, Douglas, pra ninguem ver saldo/custo.")
        return
    if not aqua_api.api_key_configured():
        await update.message.reply_text(
            "⚠️ AQUA_API_KEY nao esta no Render (Environment). "
            "Sem ela a venda automatica da Aqua fica desligada.")
        return
    await update.message.reply_text("🔌 Consultando a Aqua...")
    try:
        report = await asyncio.to_thread(aqua_integration.fetch_report)
    except aqua_api.AquaError as exc:
        await update.message.reply_text(
            f"⚠️ Aqua nao respondeu: {exc.code} {exc.message}".strip())
        return
    except Exception:
        log.exception("Falha no /aqua")
        await update.message.reply_text(
            "⚠️ Deu erro consultando a Aqua. Tenta de novo.")
        return
    await update.message.reply_text(report)



def _saldo_intent(text):
    """Pergunta natural de saldo do dono -> 'aqua'|'multipanel'|'ambos'|None."""
    low = unicodedata.normalize("NFKD", (text or "").lower())
    low = "".join(c for c in low if not unicodedata.combining(c))
    if "saldo" not in low and "quanto" not in low:
        return None
    aqua = "aqua" in low
    multi = "multipanel" in low or "multi panel" in low or "painel" in low
    if aqua and multi:
        return "ambos"
    if aqua:
        return "aqua"
    if multi:
        return "multipanel"
    if "saldo" in low and ("fornecedor" in low or "fornecedores" in low):
        return "ambos"
    return None


async def _saldo_text(which):
    """Saldo ao vivo dos fornecedores; erro vira aviso, nunca numero chutado."""
    hora = datetime.now(timezone(timedelta(hours=-3))).strftime("%H:%M")
    lines = [f"💵 Saldo dos fornecedores (consultado às {hora}):"]
    if which in ("aqua", "ambos"):
        try:
            valor = await asyncio.wait_for(
                asyncio.to_thread(aqua_integration.fetch_balance), 25)
            lines.append(f"🔌 Aqua: {valor:.2f} USDT")
        except Exception:
            log.exception("Falha consultando saldo Aqua")
            lines.append("🔌 Aqua: não consegui consultar agora, tenta de novo.")
    if which in ("multipanel", "ambos"):
        try:
            valor = await asyncio.wait_for(
                asyncio.to_thread(multipanel_integration.fetch_balance), 25)
            lines.append(f"🌐 MultiPanel: US$ {valor:.2f}")
        except Exception:
            log.exception("Falha consultando saldo MultiPanel")
            lines.append(
                "🌐 MultiPanel: não consegui consultar agora, tenta de novo.")
    return "\n".join(lines)


async def saldo_cmd(update: Update,
                    context: ContextTypes.DEFAULT_TYPE) -> None:
    """/saldo [aqua|multipanel]: saldo ao vivo. Só Douglas, só privado."""
    if not update.effective_user or not is_admin(update.effective_user.id):
        return
    if update.effective_chat.type != "private":
        await update.message.reply_text(
            "Vê no privado do bot, Douglas, pra ninguém ver saldo.")
        return
    arg = (context.args[0].lower() if context.args else "")
    which = ("aqua" if arg == "aqua"
             else "multipanel" if arg in ("multipanel", "multi", "painel")
             else "ambos")
    await update.message.reply_text(await _saldo_text(which))


async def manual_dono_cmd(update: Update,
                          context: ContextTypes.DEFAULT_TYPE) -> None:
    """Manual do dono (/manual, /ajudadono): só Douglas, só no privado."""
    msg = update.message
    if not msg or not update.effective_user:
        return
    text = owner_manual.owner_manual_command(
        is_admin(update.effective_user.id), msg.chat.type)
    if text:
        await msg.reply_text(text)


async def ai_reply(update: Update,
                   context: ContextTypes.DEFAULT_TYPE) -> None:
    """IA de atendimento: responde no privado e perguntas no grupo."""
    # Mensagem editada chega como edited_message, não como message:
    # sem isto, pergunta editada no grupo (ex.: cliente corrige/acrescenta
    # o "?") nunca acordava a IA.
    msg = update.message or update.edited_message
    if msg and msg.chat.type != "private":
        daily_post.remember_group(msg.chat_id)
    text_in = (msg.text or msg.caption or "") if msg else ""
    if not msg:
        return
    if msg.chat.type != "private":
        now_ts = time.time()
        for old_key in [k for k, ts in _ai_answered_msgs.items()
                        if now_ts - ts > 3600]:
            _ai_answered_msgs.pop(old_key, None)
        if (msg.chat_id, msg.message_id) in _ai_answered_msgs:
            return  # já respondida; edição não gera resposta duplicada
    # Admin no privado manda álbum(ns) de prints com legenda /ensinar:
    # álbuns seguidos juntam num pacote de até 50 prints (20/50 ok).
    if (msg.chat.type == "private" and update.effective_user
            and is_admin(update.effective_user.id) and msg.photo
            and getattr(msg, "media_group_id", None)):
        pkg = _teach_packages.get(msg.chat_id)
        if pkg is None:
            pkg = {"file_ids": [], "teach": False, "note": "",
                   "updated_at": time.time(), "excess": 0, "acked": False}
            _teach_packages[msg.chat_id] = pkg
            asyncio.create_task(_process_teach_package(context, msg.chat_id))
        pkg["updated_at"] = time.time()
        if msg.photo[-1].file_id not in pkg["file_ids"]:
            if len(pkg["file_ids"]) < TEACH_PACKAGE_MAX:
                pkg["file_ids"].append(msg.photo[-1].file_id)
            else:
                pkg["excess"] += 1
        if text_in.strip().lower().startswith("/ensinar"):
            pkg["teach"] = True
            note = text_in.strip()[len("/ensinar"):].strip()
            if note and not pkg["note"]:
                pkg["note"] = note
        if getattr(msg, "forward_origin", None):
            # Pacote encaminhado de outro canal também ensina, sem legenda.
            pkg["teach"] = True
            if text_in and not text_in.startswith("/") and not pkg["note"]:
                pkg["note"] = text_in[:300]
        if pkg["teach"] and not pkg["acked"]:
            pkg["acked"] = True
            try:
                await context.bot.send_message(
                    chat_id=msg.chat_id,
                    text=("📥 Recebendo o pacote de prints pra ensinar, Douglas. "
                          f"Pode mandar mais álbuns seguidos com /ensinar, até "
                          f"{TEACH_PACKAGE_MAX} prints no total; quando parar de "
                          "chegar, eu aprendo de todos e te aviso aqui."))
            except Exception:
                log.exception("Falha ao avisar recebimento do pacote")
        return
    # Admin no privado encaminha postagem de outro canal = IA aprende dela
    # (texto ou foto), sem precisar tirar print nem escrever legenda.
    if (msg.chat.type == "private" and update.effective_user
            and is_admin(update.effective_user.id)
            and getattr(msg, "forward_origin", None)
            and (msg.text or msg.photo)):
        learned = None
        reason = None
        try:
            if msg.photo:
                learned, reason = await _learn_from_file_id(
                    context, msg.photo[-1].file_id,
                    text_in[:300] if text_in else "")
            if not learned and text_in:
                learned = await asyncio.to_thread(
                    ai_chat.extract_teaching_from_text, text_in)
        except Exception as exc:
            log.exception("Falha ao aprender de mensagem encaminhada")
            reason = f"erro interno ({type(exc).__name__})"
        if not learned:
            await msg.reply_text(
                "Não consegui aprender dessa mensagem encaminhada, Douglas. "
                + (f"Motivo: {reason}. " if reason else "")
                + "Tenta encaminhar de novo ou manda como print com a legenda "
                "/ensinar.")
            return
        res = ai_chat.add_teaching_detailed(learned)
        if res["status"] == "duplicate":
            await msg.reply_text(
                f"👍 Já sabia disso, Douglas: é o ensinamento nº {res['index']}, "
                f"não salvei de novo. Continuam {res['total']} ensinamento(s).\n"
                "Ver todos: /ensinamentos · Tirar um: /desensinar NUMERO"); return
        saved = res["saved_text"] or learned
        note = " Salvei só a parte nova." if res["status"] == "partial" else ""
        await msg.reply_text(
            f"✅ Aprendi da mensagem encaminhada!{note} Agora são {res['total']} "
            f"ensinamento(s).\nO que eu aprendi: {saved[:500]}\n"
            "Ver todos: /ensinamentos · Tirar um: /desensinar NUMERO")
        return
    # Admin no privado manda print com legenda /ensinar = IA aprende do print.
    if (msg.chat.type == "private" and update.effective_user
            and is_admin(update.effective_user.id) and msg.photo
            and text_in.strip().lower().startswith("/ensinar")):
        note = text_in.strip()[len("/ensinar"):].strip()
        learned, reason = await _learn_from_file_id(
            context, msg.photo[-1].file_id, note)
        if not learned:
            await msg.reply_text(
                "Não consegui aprender desse print, Douglas. "
                + (f"Motivo: {reason}. " if reason else "")
                + "Manda o mesmo print de novo com a legenda /ensinar, ou "
                "ensina por texto: /ensinar e o texto.")
            return
        try:
            res = ai_chat.add_teaching_detailed(learned)
        except Exception:
            log.exception("Falha ao salvar ensinamento do print")
            await msg.reply_text("Li o print, mas não consegui salvar agora. Tenta de novo em instantes.")
            return
        if res["status"] == "duplicate":
            await msg.reply_text(
                f"👍 Já sabia disso, Douglas: é o ensinamento nº {res['index']}, "
                f"não salvei de novo. Continuam {res['total']} ensinamento(s).\n"
                "Ver todos: /ensinamentos · Tirar um: /desensinar NUMERO"); return
        saved = res["saved_text"] or learned
        note = " Salvei só a parte nova." if res["status"] == "partial" else ""
        await msg.reply_text(
            f"✅ Aprendi do print!{note} Agora são {res['total']} ensinamento(s).\n"
            f"O que eu aprendi: {saved[:500]}\n"
            "Ver todos: /ensinamentos · Tirar um: /desensinar NUMERO")
        return
    if text_in.startswith("/"):
        return
    # Dono mandou comando de estoque SEM a barra ("addkey 24h" + texto
    # do fornecedor): executa o comando de verdade. Sem isto caia na IA,
    # que inventava "key adicionada com sucesso" sem adicionar nada
    # (bug 26/12). So dono, so privado (key nao se expoe no grupo).
    if (msg.text and update.effective_user
            and is_admin(update.effective_user.id)):
        m_cmd = re.match(r"\s*(addkey|removerultima|addlote|pegar)\b",
                         text_in, re.IGNORECASE)
        if m_cmd:
            if msg.chat.type != "private":
                await msg.reply_text(
                    "Chefe, comando de estoque é só no privado do bot, "
                    "pra não expor key no grupo. Manda lá: /"
                    + m_cmd.group(1).lower() + " ...")
                _mark_ai_answered(msg)
                return
            context.args = text_in.split()[1:]
            cmd = m_cmd.group(1).lower()
            if cmd == "addkey":
                await addkey_cmd(update, context)
            elif cmd == "removerultima":
                await removerultima_cmd(update, context)
            elif cmd == "pegar":
                await pegar_cmd(update, context)
            else:
                await addlote_cmd(update, context)
            _mark_ai_answered(msg)
            return
    # Manual do dono: Douglas perguntando como faz algo no bot
    # ("como adiciono o Athena?", "esqueci o comando") recebe o passo
    # a passo determinístico. Só o dono; no grupo, só o aviso pra
    # chamar no privado (comando admin não se expõe). Cliente: None.
    # Saldo dos fornecedores: dono no privado pergunta natural
    # ("qual é o saldo do Aqua?") e recebe o valor ao vivo, sem IA.
    # Cliente/grupo nunca cai aqui (só admin + privado).
    if (msg.text and msg.chat.type == "private" and update.effective_user
            and is_admin(update.effective_user.id)):
        _which = _saldo_intent(text_in)
        if _which:
            await msg.reply_text(await _saldo_text(_which))
            _mark_ai_answered(msg)
            return
    if msg.text and update.effective_user:
        manual = owner_manual.owner_manual_reply(
            text_in, is_admin(update.effective_user.id), msg.chat.type)
        if manual:
            await msg.reply_text(manual)
            _mark_ai_answered(msg)
            return
    if msg.text and update.message and await _app_text_step(update, context):
        return
    # Admin no privado mandando vídeo/arquivo = salvar pra entrega, não IA.
    if (msg.chat.type == "private" and update.effective_user
            and is_admin(update.effective_user.id)
            and (msg.document or msg.video)):
        return
    if (msg.chat.type != "private" and update.effective_user
            and is_admin(update.effective_user.id)
            and (msg.photo or msg.video)
            and "?" not in text_in
            and "oultimooxide_bot" not in text_in.lower()):
        # Foto/tabela/anúncio do dono no grupo é material oficial:
        # IA não comenta por conta própria (nada de chamar de golpe).
        return
    if msg.photo and not (update.effective_user and update.effective_user.is_bot):
        try:
            f = await context.bot.get_file(msg.photo[-1].file_id)
            data = bytes(await f.download_as_bytearray())
            text = await asyncio.to_thread(
                ai_chat.answer_image, update.effective_user.id, data, text_in,
                is_admin(update.effective_user.id))
            if text:
                await msg.reply_text(text.replace("*", ""))
                _mark_ai_answered(msg)
                return
        except Exception:
            log.exception("Falha visão foto")
        if not text_in:
            await msg.reply_text(
                "Bro, não consegui ler essa foto. Manda um print mais nítido "
                "ou escreve o erro que aparece na tela 👊")
            return
    if msg.video and not (update.effective_user and update.effective_user.is_bot):
        # Vídeo de verdade (curto/leve) vai inteiro pra IA; grande/longo,
        # cai pra capa/print. Limite do get_file do Telegram: 20 MB.
        size = msg.video.file_size or 0
        duration = msg.video.duration or 0
        try:
            if 0 < size <= 15 * 1024 * 1024 and duration <= 180:
                f = await context.bot.get_file(msg.video.file_id)
                data = bytes(await f.download_as_bytearray())
                text = await asyncio.to_thread(
                    ai_chat.answer_video, update.effective_user.id, data,
                    text_in, msg.video.mime_type or "video/mp4",
                    is_admin(update.effective_user.id))
                if text:
                    await msg.reply_text(text.replace("*", ""))
                    _mark_ai_answered(msg)
                    return
            if getattr(msg.video, "thumbnail", None):
                f = await context.bot.get_file(msg.video.thumbnail.file_id)
                data = bytes(await f.download_as_bytearray())
                text = await asyncio.to_thread(
                    ai_chat.answer_image, update.effective_user.id, data,
                    text_in or "Olhe a capa/print deste vídeo do cliente e "
                               "ajude pelo que aparece na tela.",
                    is_admin(update.effective_user.id))
                if text:
                    await msg.reply_text(text.replace("*", ""))
                    _mark_ai_answered(msg)
                    return
        except Exception:
            log.exception("Falha visão vídeo")
        if not text_in:
            await msg.reply_text(
                "Bro, manda um print da tela do vídeo que eu olho e te "
                "ajudo 👊")
            return
    if not text_in:
        return
    if update.effective_user and update.effective_user.is_bot:
        return
    if msg.chat.type != "private" and not is_admin(update.effective_user.id):
        now_ts = time.time()
        times = [t for t in _flood.get(update.effective_user.id, [])
                 if now_ts - t < 10]
        times.append(now_ts)
        _flood[update.effective_user.id] = times
        if len(times) > 5:
            try:
                await msg.delete()
            except Exception:
                log.exception("Não consegui apagar flood")
            return
        low_text = text_in.lower()
        link_outro_grupo = bool(re.search(
            r"(t\.me|telegram\.me|telegram\.dog)/", low_text)) \
            and "oultimooxide_bot" not in low_text
        xingamentos = (
            "fdp", "filho da puta", "puta que pariu", "caralho", "porra",
            "merda", "bosta", "desgraça", "desgraca", "viado", "corno",
            "arrombado", "otário", "otario", "idiota", "imbecil",
            "fuck", "shit", "bitch", "asshole", "mierda", "puta madre",
            "hijo de puta", "cabron", "cabrón",
        )
        if link_outro_grupo or any(x in low_text for x in xingamentos):
            try:
                await msg.delete()
            except Exception:
                log.exception("Não consegui apagar mensagem do grupo")
            return
    if msg.chat.type != "private":
        me = await context.bot.get_me()
        mentioned = f"@{me.username}".lower() in text_in.lower()
        replied = bool(msg.reply_to_message
                       and msg.reply_to_message.from_user
                       and msg.reply_to_message.from_user.id == me.id)
        low = text_in.lower()
        # Dono chamando o bot direto ("bot, ...") também acorda a IA;
        # conversa casual do dono sem chamar não gera resposta (sem spam).
        owner_calls = is_admin(update.effective_user.id) and bool(
            re.match(r"\s*(bot|ia|atendente)[,!: ]", low))
        if is_admin(update.effective_user.id) and not (
                mentioned or replied or owner_calls
                or "?" in text_in):
            # Anúncio/tabela/aviso do dono no grupo não é pergunta de
            # cliente: IA não comenta por conta própria.
            return
        if not group_ai_should_respond(text_in, mentioned, replied,
                                       owner_calls):
            return
    text = await asyncio.to_thread(
        ai_chat.answer, update.effective_user.id, text_in,
        is_admin(update.effective_user.id))
    if not text and msg.chat.type != "private" and not is_admin(
            update.effective_user.id):
        # IA falhou/limitou: cliente de suporte no grupo não fica sem
        # resposta (solução reserva conhecida ou pedido de print).
        text = _group_support_fallback(text_in)
    if text:
        await msg.reply_text(text.replace("*", ""))
        _mark_ai_answered(msg)
        # Resposta de auto-ban promete "os 2 arquivos logo abaixo":
        # envia Zygisk-Next + spoofer salvos pelo admin, se existirem.
        joined = (text_in + " " + text).lower()
        if any(k in joined for k in (
                "auto-ban", "auto ban", "autoban", "spoofer",
                "banimento de aparelho")):
            data = delivery_files.load()
            for slot in delivery_files.SPOOFER_SLOTS:
                entry = data.get(slot, {})
                if entry.get("file_id"):
                    try:
                        await msg.reply_document(
                            entry["file_id"],
                            caption=delivery_files.LABELS[slot])
                    except Exception:
                        log.exception(
                            "Não consegui enviar arquivo do spoofer")


async def _on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Erro em handler: loga e, se foi o dono, avisa (nunca silêncio)."""
    log.exception("Erro não tratado", exc_info=context.error)
    try:
        msg = getattr(update, "message", None) or getattr(
            update, "edited_message", None)
        user = getattr(update, "effective_user", None)
        if msg and user and is_admin(user.id):
            await msg.reply_text(
                "⚠️ Deu um erro aqui, Douglas. Confere com /estoque se "
                "o que tu mandou entrou; se não entrou, manda de novo "
                "que eu tento outra vez. 👊")
    except Exception:
        log.exception("Falha no aviso de erro ao dono")

HEARTBEAT_FILE = os.environ.get(
    "BOT_HEARTBEAT_FILE", "/tmp/oultimooxide_bot_heartbeat")


async def _heartbeat(app_):
    """Grava o heartbeat que o supervisor (main.py) e o /health leem.

    Só grava com o updater (polling) rodando: se o polling morrer ou
    travar, o arquivo envelhece, o /health passa a responder 503 e o
    watchdog reinicia este processo. Sem isso o health mentia 200
    com o bot morto (2026-12-25).
    """
    while True:
        try:
            if app_.updater is not None and app_.updater.running:
                with open(HEARTBEAT_FILE, "w") as f:
                    f.write(str(int(time.time())))
        except Exception:
            log.exception("Falha ao gravar heartbeat")
        await asyncio.sleep(30)


def main() -> None:
    missing = validate_config()
    if missing:
        log.warning("Variáveis de ambiente faltando: %s "
                    "(veja o README.md e o .env.example)", ", ".join(missing))

    from config import TELEGRAM_BOT_TOKEN
    if not TELEGRAM_BOT_TOKEN:
        raise SystemExit("Defina TELEGRAM_BOT_TOKEN no ambiente. Veja o README.md.")

    async def _post_init(app_):
        # Rebranding 29/12/2026: nome e descricoes do bot via API
        # (autorizado pelo Douglas). So aplica se estiver diferente
        # do atual, pra nao bater no limite do Telegram a cada
        # restart. O @username NAO muda aqui (decisao separada).
        try:
            _nome = "ARCANJO MOD"
            _curta = ("🔥 ARCANJO MOD — mods Android e iPhone, "
                      "Pix e entrega automática.")
            _longa = (
                "🔥 ARCANJO MOD\n\n"
                "🎮 Mods para Android e iPhone: Oxide (Aqua com "
                "root, Athena sem root, Athena/Ultima iOS), PUBG, "
                "COD Mobile e outros jogos.\n"
                "📧 Gmail e contas Oxide level.\n"
                "⚡ Pagamento via Pix e entrega automática aqui "
                "no bot.\n\n"
                "👥 Grupo oficial: https://t.me/outimooxidechets\n"
                "⚠️ Anti-golpe: venda só aqui no bot oficial. "
                "Nunca pague Pix enviado por perfil no privado.")
            if (await app_.bot.get_my_name()).name != _nome:
                await app_.bot.set_my_name(name=_nome)
                log.info("Nome do bot atualizado para %s.", _nome)
            if (await app_.bot.get_my_short_description()
                    ).short_description != _curta:
                await app_.bot.set_my_short_description(
                    short_description=_curta)
            if (await app_.bot.get_my_description()
                    ).description != _longa:
                await app_.bot.set_my_description(
                    description=_longa)
        except Exception:
            log.exception("Falha ao atualizar nome/descricao do bot")
        try:
            await app_.bot.set_my_commands(
                PUBLIC_COMMANDS, scope=BotCommandScopeDefault())
            await app_.bot.set_my_commands(
                PUBLIC_COMMANDS, scope=BotCommandScopeAllPrivateChats())
            await app_.bot.set_chat_menu_button(
                menu_button=MenuButtonCommands())
            log.info("Menu de comandos configurado (%d comandos).",
                     len(PUBLIC_COMMANDS))
        except Exception:
            log.exception("Falha ao configurar o menu de comandos")
        asyncio.create_task(_daily_summary(app_))
        asyncio.create_task(_heartbeat(app_))

    app = (Application.builder().token(TELEGRAM_BOT_TOKEN)
           .post_init(_post_init).build())
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("android", android_cmd))
    app.add_handler(CommandHandler("comprar", comprar_cmd))
    app.add_handler(CommandHandler("athenaandroid", athenaandroid_cmd))
    app.add_handler(CommandHandler("iphone", iphone_cmd))
    app.add_handler(CommandHandler("outrosjogos", outrosjogos_cmd))
    app.add_handler(CommandHandler("gmail", gmail_cmd))
    app.add_handler(CommandHandler("contas", contas_cmd))
    app.add_handler(CommandHandler("grupo", grupo_cmd))
    app.add_handler(CommandHandler("suporte", suporte_cmd))
    app.add_handler(CommandHandler("ajuda", help_cmd))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("meuspedidos", my_orders))
    app.add_handler(CommandHandler("manual", manual_dono_cmd))
    app.add_handler(CommandHandler("apps", apps_cmd))
    app.add_handler(CommandHandler("ajudadono", manual_dono_cmd))
    app.add_handler(CommandHandler("estoque", stock_cmd))
    app.add_handler(CommandHandler("multipanel", multipanel_cmd))
    app.add_handler(CommandHandler("aqua", aqua_cmd))
    app.add_handler(CommandHandler("saldo", saldo_cmd))
    app.add_handler(CommandHandler("addkey", addkey_cmd))
    app.add_handler(CommandHandler("removerultima", removerultima_cmd))
    app.add_handler(CommandHandler("pegar", pegar_cmd))
    app.add_handler(CommandHandler("addlote", addlote_cmd))
    app.add_handler(CommandHandler("comprovanteaqui", receipts_here_cmd))
    app.add_handler(CommandHandler("grupoaqui", grupoaqui_cmd))
    app.add_handler(CommandHandler("postdiario", postdiario_cmd))
    app.add_handler(CommandHandler("tabelahoje", tabelahoje_cmd))
    app.add_handler(CommandHandler("anuncioiphone", anuncioiphone_cmd))
    app.add_handler(CommandHandler("anunciocry4me", anunciocry4me_cmd))
    app.add_handler(CommandHandler("anunciomagic", anunciomagic_cmd))
    app.add_handler(CommandHandler("ia", ia_cmd))
    app.add_handler(CommandHandler("ensinar", ensinar_cmd))
    app.add_handler(CommandHandler("ensinamentos", ensinamentos_cmd))
    app.add_handler(CommandHandler("desensinar", desensinar_cmd))
    app.add_handler(CommandHandler("resumo", resumo_cmd))
    app.add_handler(CommandHandler("divulgadores", divulgadores_cmd))
    app.add_handler(CommandHandler("indicacao", indicacao_cmd))
    app.add_handler(CommandHandler("revenda", revenda_cmd))
    app.add_handler(CommandHandler("revendedor_add", revendedor_add_cmd))
    app.add_handler(CommandHandler("revendedor_remove", revendedor_remove_cmd))
    app.add_handler(CommandHandler("revendedores", revendedores_cmd))
    app.add_handler(CommandHandler("revendedor", revendedor_cmd))
    app.add_handler(CommandHandler("solicitacoes", solicitacoes_cmd))
    app.add_handler(MessageHandler(
        filters.StatusUpdate.NEW_CHAT_MEMBERS, welcome))
    app.add_handler(MessageHandler(
        filters.StatusUpdate.LEFT_CHAT_MEMBER, hide_left_member))
    # Arquivo/video do DONO no privado = salvar pra entrega. Vem
    # antes da IA (que tambem casa legenda/video) e so casa dono+
    # privado, entao video de cliente continua indo pra IA.
    _admin_id = int(ADMIN_TELEGRAM_ID) if str(
        ADMIN_TELEGRAM_ID).isdigit() else None
    if _admin_id:
        app.add_handler(MessageHandler(
            (filters.Document.ALL | filters.VIDEO)
            & filters.ChatType.PRIVATE
            & filters.User(user_id=_admin_id),
            delivery_file_cmd))
    app.add_handler(MessageHandler(
        (filters.TEXT | filters.CAPTION | filters.PHOTO | filters.VIDEO)
        & ~filters.COMMAND
        & (filters.UpdateType.MESSAGE | filters.UpdateType.EDITED_MESSAGE),
        ai_reply))
    app.add_error_handler(_on_error)
    app.add_handler(CallbackQueryHandler(on_plan_chosen))

    log.info("Bot ARCANJO MOD iniciado (polling).")
    app.run_polling(bootstrap_retries=10)


if __name__ == "__main__":
    main()
