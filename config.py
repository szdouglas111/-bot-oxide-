"""Configuração do bot O ÚLTIMO OXIDE.

Nenhum token ou segredo fica neste arquivo.
Tudo vem de variáveis de ambiente (ver .env.example).
"""
import os

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
MERCADO_PAGO_ACCESS_TOKEN = os.environ.get("MERCADO_PAGO_ACCESS_TOKEN", "")
ADMIN_TELEGRAM_ID = os.environ.get("ADMIN_TELEGRAM_ID", "")
MP_WEBHOOK_URL = os.environ.get("MP_WEBHOOK_URL", "")
# URL pública do webhook, ex.: https://seu-servidor.com/webhook/mercadopago
WEBHOOK_HOST = os.environ.get("WEBHOOK_HOST", "0.0.0.0")
WEBHOOK_PORT = int(os.environ.get("WEBHOOK_PORT") or os.environ.get("PORT", "5000"))

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# No Render pago, aponte DATA_DIR para o disco persistente
# (ex.: DATA_DIR=/var/data) para estoque e pedidos sobreviverem
# a redeploys e reinícios. Sem DATA_DIR, usa a pasta do código.
DATA_DIR = os.environ.get("DATA_DIR", "").strip() or BASE_DIR
os.makedirs(DATA_DIR, exist_ok=True)
KEYS_FILE = os.path.join(DATA_DIR, "keys.txt")
KEYS_USED_FILE = os.path.join(DATA_DIR, "keys_used.txt")
ORDERS_FILE = os.path.join(DATA_DIR, "orders.json")
REFERRALS_FILE = os.path.join(DATA_DIR, "referrals.json")
RESELLERS_FILE = os.path.join(DATA_DIR, "resellers.json")
APPLICATIONS_FILE = os.path.join(DATA_DIR, "reseller_applications.json")

# Planos — lista de preços enviada por Douglas em 2026-12-10.
# "teste" é a primeira compra para testar. Precos Aqua baixados
# 2026-12-25 p/ bater concorrente (NOVYX 16/60/75/100), aprovado.
PLANS = {
    "teste": {
        "label": "Primeira compra para testar",
        "duration": "teste",
        "price": 15.00,
    },
    "24h": {
        "label": "24 horas",
        "duration": "24h",
        "price": 14.90,
    },
    "7d": {
        "label": "7 dias",
        "duration": "7 dias",
        "price": 54.90,
    },
    "15d": {
        "label": "15 dias",
        "duration": "15 dias",
        "price": 69.90,
    },
    "30d": {
        "label": "30 dias",
        "duration": "30 dias",
        "price": 94.90,
    },
    "gmail": {"label": "Gmail (1 unidade)", "duration": "gmail", "price": 1.00, "qty": 1, "stock_plan": "gmail"},
    "gmail10": {"label": "Gmail lote 10", "duration": "gmail", "price": 7.90, "qty": 10, "stock_plan": "gmail"},
}

# Mods iPhone/iOS (aprovado por Douglas 2026-12-23): seção separada
# no /start, mesmos preços para todos os mods. Estoque por plano:
# athena1/athena7/athena30, ultima1..., certificado.
IOS_MODS = {
    "athena": "ATHENA",
    "ultima": "ULTIMA",
}
IOS_PRICES = {1: 14.90, 7: 54.90, 30: 99.90}  # baixado 2026-12-25
for _mod_id, _mod_name in IOS_MODS.items():
    for _days, _price in IOS_PRICES.items():
        _dur = "1 dia" if _days == 1 else f"{_days} dias"
        PLANS[f"{_mod_id}{_days}"] = {
            "label": f"{_mod_name} OXIDE iOS — {_dur}",
            "duration": _dur,
            "price": _price,
            "ios": True,
            "mod": _mod_id,
        }
PLANS["certificado"] = {
    "label": "Certificado GBOX/ESIGN (iPhone)",
    "duration": "certificado",
    "price": 29.90,  # certificado, baixado 2026-12-25
    "ios": True,
    "mod": "certificado",
}

# ATHENA OXIDE Android SEM ROOT (aprovado por Douglas 2026-12-24):
# seção própria no /start ("Android SEM ROOT — ATHENA"), preços de
# lançamento. Estoque por plano: athenaandroid1/7/30 (distinto dos
# pools iPhone athena1/7/30). Entrega só com instruções, sem os
# arquivos de root Android nem arquivos iOS.
ATHENA_ANDROID_PRICES = {1: 14.90, 7: 54.90, 30: 99.90}  # baixado 2026-12-25
for _days, _price in ATHENA_ANDROID_PRICES.items():
    _dur = "1 dia" if _days == 1 else f"{_days} dias"
    PLANS[f"athenaandroid{_days}"] = {
        "label": f"ATHENA OXIDE Android (SEM ROOT) — {_dur}",
        "duration": _dur,
        "price": _price,
        "android_sem_root": True,
        "mod": "athena_android",
    }


# OUTROS JOGOS (aprovado por Douglas 2026-12-25: subir SO os mods
# confirmados funcionando; em atualizacao fica fora). Venda automatica
# via MultiPanel (mapa em multipanel_api.py), preco em real no Pix.
# iOS: certificado GBOX/ESIGN vendido SEPARADO (avisar antes da compra).
# Android PUBG: NAO anunciar "sem root" (instalacao nao confirmada).
OTHER_GAMES = [
    ("pubg", "PUBG Mobile"),
    ("valorant", "Valorant Mobile"),
    ("deltaforce", "Delta Force Mobile"),
    ("counterflame", "Counterflame Mobile"),
    ("codm", "Call of Duty Mobile"),
]
# mod_id -> (game, rotulo, plataforma, {dias: (plan_id, preco_brl)})
OTHER_GAME_MODS = {
    "tracex_pubg_ios": ("pubg", "Tracex PUBG iOS", "ios",
        {1: ("tracexpubgios1", 11.90), 7: ("tracexpubgios7", 33.90),
         30: ("tracexpubgios30", 68.90)}),
    "oasis_pubg_ios": ("pubg", "Oasis PUBG iOS", "ios",
        {1: ("oasispubgios1", 22.90)}),
    "vnhax_pubg_ios": ("pubg", "VNHax PUBG iOS", "ios",
        {1: ("vnhaxpubgios1", 11.90), 30: ("vnhaxpubgios30", 90.90)}),
    "kingmod_pubg_android": ("pubg", "KingMod PUBG Android", "android",
        {1: ("kingmodpubgandroid1", 22.90)}),
    "zolocheats_pubg_android": ("pubg", "Zolocheats PUBG Android", "android",
        {1: ("zolocheatspubgandroid1", 11.90),
         7: ("zolocheatspubgandroid7", 45.90),
         30: ("zolocheatspubgandroid30", 68.90)}),
    "obsidian_pubg_android": ("pubg", "Obsidian Bypass PUBG Android", "android",
        {1: ("obsidianpubgandroid1", 16.90),
         30: ("obsidianpubgandroid30", 102.90)}),
    "tracex_valorant_ios": ("valorant", "Tracex Valorant Mobile iOS", "ios",
        {1: ("tracexvalorantios1", 11.90), 7: ("tracexvalorantios7", 56.90),
         30: ("tracexvalorantios30", 113.90)}),
    "tracex_deltaforce_ios": ("deltaforce", "Tracex Delta Force iOS", "ios",
        {1: ("tracexdeltaforceios1", 11.90),
         7: ("tracexdeltaforceios7", 56.90),
         30: ("tracexdeltaforceios30", 113.90)}),
    "tracex_counterflame_ios": ("counterflame", "Tracex Counterflame iOS", "ios",
        {1: ("tracexcounterflameios1", 16.90),
         7: ("tracexcounterflameios7", 56.90)}),
    "tracex_codm_ios": ("codm", "Tracex Call of Duty Mobile iOS", "ios",
        {1: ("tracexcodmios1", 16.90)}),
}
OTHER_GAME_PLAN_IDS = []
for _mod_id, (_game, _label, _platform, _plans) in OTHER_GAME_MODS.items():
    for _days, (_plan_id, _price) in _plans.items():
        _dur = "1 dia" if _days == 1 else f"{_days} dias"
        PLANS[_plan_id] = {
            "label": f"{_label} — {_dur}",
            "duration": _dur,
            "price": _price,
            "other_game": True,
            "game": _game,
            "platform": _platform,
            "mod": _mod_id,
        }
        OTHER_GAME_PLAN_IDS.append(_plan_id)

# JARVIS OXIDE Android Lite (Douglas confirmou funcionando
# 2026-12-25; painel nao mostra os dias, ele acha que e 1 dia e o
# custo US$ 1 bate com 1 dia -> vendido como 1 dia). Venda automatica
# MultiPanel #256. Root NAO confirmado: nao anunciar sem root.
PLANS["jarvisandroid1"] = {
    "label": "JARVIS OXIDE Android Lite — 1 dia",
    "duration": "1 dia",
    "price": 11.90,
    "jarvis_android": True,
    "platform": "android",
    "mod": "jarvis_android",
}

# Apelidos curtos de plano (pedido do Douglas 2026-12-24): "aa" =
# Athena Android, pra digitar pouco no /addkey e /removerultima.
# O nome longo continua funcionando; o pool interno não muda.
PLAN_ALIASES = {
    "aa1": "athenaandroid1",
    "aa7": "athenaandroid7",
    "aa30": "athenaandroid30",
}
# Nome curto pra exibir (ex.: /estoque mostra aa7, não o nome longo).
PLAN_DISPLAY_NAMES = {v: k for k, v in PLAN_ALIASES.items()}


def resolve_plan_id(plan_id: str) -> str:
    """Traduz apelido curto (aa7) pro plano real; resto passa igual."""
    pid = (plan_id or "").strip().lower()
    return PLAN_ALIASES.get(pid, pid)


# Preços de REVENDA Aqua (baixados e aprovados por Douglas 2026-12-26).
RESELLER_PRICES = {"24h": 9.90, "7d": 39.90, "15d": 54.90, "30d": 74.90}

# Pacote de entrada do revendedor (aprovado por Douglas 2026-12-22):
# 1 key de cada plano de revenda; total R$ 179,60. Só candidatos com
# solicitação aprovada veem/compram; a área /revenda libera após o Pix.
RESELLER_PACKAGE_PLAN_ID = "revenda_pacote"
RESELLER_PACKAGE_PLANS = tuple(RESELLER_PRICES)  # ("24h", "7d", "15d", "30d")
RESELLER_PACKAGE_PRICE = round(sum(RESELLER_PRICES.values()), 2)  # 179.60
RESELLER_PACKAGE_LABEL = "Pacote de entrada do revendedor (1 key de cada plano)"

REFERRAL_NOTE = ("A cada 2 indicações que comprarem, você ganha R$ 10 de "
                 "desconto na key de 7, 15 ou 30 dias! Pegue seu link "
                 "com /indicacao.")


def is_admin(telegram_id: int) -> bool:
    """Douglas é o único admin. ADMIN_TELEGRAM_ID vem do ambiente."""
    if not ADMIN_TELEGRAM_ID:
        return False
    try:
        return int(ADMIN_TELEGRAM_ID) == int(telegram_id)
    except (TypeError, ValueError):
        return False


def validate_config() -> list[str]:
    """Retorna a lista de variáveis obrigatórias que estão faltando."""
    missing = []
    if not TELEGRAM_BOT_TOKEN:
        missing.append("TELEGRAM_BOT_TOKEN")
    if not MERCADO_PAGO_ACCESS_TOKEN:
        missing.append("MERCADO_PAGO_ACCESS_TOKEN")
    if not ADMIN_TELEGRAM_ID:
        missing.append("ADMIN_TELEGRAM_ID")
    return missing
