"""Configuração do bot ARCANJO MOD.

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
            # EM ATUALIZACAO (ETACHEATS 2026-12-30), mas tem
            # aplicativo/guia: liberado comprar e guardar a key,
            # tempo da 1a ativacao. Nao bloquear iPhone.
            "updating_released": True,
            "platform": "ios",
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
        "updating_released": True,  # em atualizacao 2026-12-30, c/ app
        "platform": "android",
    }


# OUTROS JOGOS (aprovado por Douglas 2026-12-25: subir SO os mods
# confirmados funcionando; em atualizacao fica fora). Venda automatica
# via MultiPanel (mapa em multipanel_api.py), preco em real no Pix.
# iOS: certificado GBOX/ESIGN vendido SEPARADO (avisar antes da compra).
# Android PUBG: NAO anunciar "sem root" (instalacao nao confirmada).
OTHER_GAMES = [
    ("oxide", "Oxide: Survival Island"),
    ("pubg", "PUBG Mobile"),
    ("freefire", "Free Fire"),
    ("valorant", "Valorant Mobile"),
    ("deltaforce", "Delta Force Mobile"),
    ("counterflame", "Counterflame Mobile"),
    ("codm", "Call of Duty Mobile"),
    ("rust", "Rust Mobile"),
    ("arena", "Arena Breakout"),
    ("wildrift", "League of Legends: Wild Rift"),
    ("mlbb", "Mobile Legends"),
    ("ballpool", "8 Ball Pool"),
    ("standoff2", "Standoff 2"),
    ("lastisland", "Last Island of Survival"),
    ("outros", "Outros mods"),
]
# mod_id -> (game, rotulo, plataforma, {dias: (plan_id, preco_brl)})
OTHER_GAME_MODS = {
    "tracex_pubg_ios": ("pubg", "Tracex PUBG iOS", "ios",
        {1: ("tracexpubgios1", 11.90), 7: ("tracexpubgios7", 33.90),
         30: ("tracexpubgios30", 68.90)}),
    "oasis_pubg_ios": ("pubg", "Oasis PUBG iOS", "ios",
        {1: ("oasispubgios1", 22.90), 7: ("oasispubgios7", 73.90),
         30: ("oasispubgios30", 159.90)}),
    "vnhax_pubg_ios": ("pubg", "VNHax PUBG iOS", "ios",
        {1: ("vnhaxpubgios1", 11.90), 7: ("vnhaxpubgios7", 45.90),
         30: ("vnhaxpubgios30", 90.90)}),
    "kingmod_pubg_android": ("pubg", "KingMod PUBG Android", "android",
        {1: ("kingmodpubgandroid1", 22.90),
         7: ("kingmodpubgandroid7", 68.90),
         30: ("kingmodpubgandroid30", 182.90)}),
    "zolocheats_pubg_android": ("pubg", "Zolocheats PUBG Android", "android",
        {1: ("zolocheatspubgandroid1", 11.90),
         7: ("zolocheatspubgandroid7", 45.90),
         30: ("zolocheatspubgandroid30", 68.90)}),
    "obsidian_pubg_android": ("pubg", "Obsidian Bypass PUBG Android", "android",
        {1: ("obsidianpubgandroid1", 16.90),
         7: ("obsidianpubgandroid7", 56.90),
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
         7: ("tracexcounterflameios7", 56.90),
         30: ("tracexcounterflameios30", 113.90)}),
    "tracex_codm_ios": ("codm", "Tracex Call of Duty Mobile iOS", "ios",
        {1: ("tracexcodmios1", 16.90), 7: ("tracexcodmios7", 56.90),
         30: ("tracexcodmios30", 113.90)}),
    # Novos do painel (prints /multipanel 2026-12-29 23:53; Douglas
    # 2027-01-01 "sobe todos, nao deixe nenhum de fora"). Preco pelo
    # padrao ja aprovado custo x ~2 terminando ,90, igual ao de mod
    # com o MESMO custo ja no bot (King iOS = KingMod Android;
    # ContraHax Android = ContraHax iPhone; Ultima Standoff2 =
    # Athena Rust). Status Undetected no ETACHEATS conferido
    # 2026-12-30. IDs no mapa em multipanel_api.py.
    "king_pubg_ios": ("pubg", "King PUBG iPhone", "ios",
        {1: ("kingpubgios1", 22.90), 7: ("kingpubgios7", 68.90),
         30: ("kingpubgios30", 182.90)}),
    "contrahax_pubg_android": ("pubg", "ContraHax PUBG Android", "android",
        {1: ("contrahaxpubgandroid1", 11.90),
         7: ("contrahaxpubgandroid7", 45.90),
         30: ("contrahaxpubgandroid30", 90.90)}),
    "ultima_standoff2_ios": ("standoff2", "Ultima Standoff 2 iPhone", "ios",
        {1: ("ultimastandoff2ios1", 16.90),
         7: ("ultimastandoff2ios7", 56.90),
         30: ("ultimastandoff2ios30", 113.90)}),
    # Visiveis SEM preco/Pix (planos vazios): sem preco, duracao ou
    # mapeamento confirmado nao se inventa valor. Liberar so depois
    # que Douglas aprovar preco e confirmar ID/duracao no painel.
    # Jarvis Standoff 2 Android LIBERADO p/ venda (Douglas aprovou
    # 2027-01-01; painel #263 DAY US$1.46, #270 WEEK US$4.85,
    # #271 2WEEK US$9.70). Preco padrao Athena/Ultima (mesmo custo).
    "jarvis_standoff2_android": ("standoff2", "Jarvis Standoff 2 Android", "android",
        {1: ("jarvisstandoff2android1", 14.90),
         7: ("jarvisstandoff2android7", 54.90),
         15: ("jarvisstandoff2android15", 99.90)}),
    # Titan/Anubis visiveis "em breve" SEM preco/Pix (Douglas
    # 2027-01-01): Titan Root/Nonroot painel #275-278 sem estoque,
    # jogo/status nao confirmados pelo fornecedor; Anubis iOS
    # #272-274 sem estoque e jogo desconhecido. Nao inventar preco.
    "titan_pubg_android_nonroot": ("pubg", "Titan PUBG Android SEM ROOT", "android", {}),
    "titan_pubg_android_root": ("pubg", "Titan PUBG Android COM ROOT", "android", {}),
    "anubis_ios": ("outros", "Anubis iPhone", "ios", {}),
    "lebro_oxide_android": ("oxide", "Lebro Oxide Android", "android", {}),
    "athena_lastisland_ios": ("lastisland", "Athena Last Island iPhone", "ios", {}),
    "drip_wireplus_ff_ios": ("freefire", "Drip Wire+ Free Fire iPhone", "ios", {}),
    # TRACEX OXIDE KERNEL iPhone (Douglas aprovou 2026-12-29 23:59;
    # IDs/custos do /multipanel dele 23:53: #264 US$0.99 estoque 9,
    # #265 US$4.95 estoque 5, #266 US$9.90 estoque 9). Status
    # Undetected conferido 2026-12-29 21:22; guia de instalacao
    # disponivel. Certificado GBOX/ESIGN vendido separado.
 "tracex_kernel_oxide_ios": ("oxide", "Tracex Kernel Oxide iPhone", "ios",
        {1: ("tracexkerneloxideios1", 11.90),
         7: ("tracexkerneloxideios7", 54.90),
         30: ("tracexkerneloxideios30", 99.90)}),
}

# CATALOGO COMPLETO (pedido do Douglas 2026-12-28): todos os mods da
# loja aparecem no menu, separados por jogo e plataforma, com linha
# explicando o mod. Mod EM ATUALIZACAO (status conferido 2026-12-28)
# ou sem confirmacao de funcionamento/estoque/app: aparece, mas o bot
# avisa que esta em atualizacao e NAO gera Pix (updating=True).
# Precos de referencia dos arquivos de 25/12 (custo x ~2, ,90).
# mod_id -> (game, rotulo, plataforma, {dias:(plan_id,preco)}, descricao)
CATALOG_MODS = {
 "cry4me_oxide_android": ("oxide","Cry4me Oxide Android","android",{1:("cry4meandroid1",22.90),7:("cry4meandroid7",59.90),30:("cry4meandroid30",139.90)},"Mod de Oxide para Android. Instalação e requisitos confirmados pelo suporte antes de ativar."),
 "magic_oxide_android": ("oxide","Magic Oxide Android","android",{1:("magicandroid1",29.90),7:("magicandroid7",109.90),14:("magicandroid14",179.90)},"Mod de Oxide para Android. Instalação e requisitos confirmados pelo suporte antes de ativar."),
 "etacheat_oxide_android": ("oxide","ETACHEAT Oxide Android","android",{1:("etacheatandroid1",22.90),7:("etacheatandroid7",68.90),30:("etacheatandroid30",136.90)},"Mod de Oxide para Android."),
 # VIENTO Oxide Android (Douglas aprovou 2026-12-30 13:31 "suba ele
 # desse mesmo jeito... valor de trinta e poucos"): so plano de 1 dia
 # no painel do fornecedor (#230 VIETO, US$2.97, estoque 1 nos prints
 # de 2026-12-29 23:53). Status Updating no ETACHEATS em 2026-12-30:
 # visivel em atualizacao e BLOQUEADO (sem Pix), sem aplicativo/guia
 # confirmado, nao entra nos liberados em atualizacao.
 "viento_oxide_android": ("oxide","Viento Oxide Android","android",{1:("vientoandroid1",33.90)},"Mod de Oxide para Android. Funções: ESP de jogador (linhas, caixas, esqueleto, nome, vida e distância até 250 m, contador de inimigos e setas fora da tela), ESP de loot e minério, radar, aimbot, sem recuo, sem espalhar a bala, farm automático de recursos, câmera livre, controle de tempo, modo stream e trocador de skin das armas. Instalação e requisitos confirmados pelo suporte antes de ativar; não é compatível com todos os aparelhos."),
 "sapphire_oxide_ios": ("oxide","Sapphire Oxide iPhone","ios",{1:("sapphireios1",22.90),7:("sapphireios7",79.90),30:("sapphireios30",182.90)},"Mod de Oxide para iPhone. Instalação usa certificado GBOX/ESIGN vendido separado, sem jailbreak."),
 "tracex_oxide_ios": ("oxide","Tracex Oxide iPhone","ios",{30:("tracexoxideios30",113.90)},"Mod de Oxide para iPhone. Instalação usa certificado GBOX/ESIGN vendido separado, sem jailbreak."),
 "jarvis_oxide_ios": ("oxide","Jarvis Oxide iPhone","ios",{1:("jarvisios1",22.90),7:("jarvisios7",68.90),30:("jarvisios30",136.90)},"Mod de Oxide para iPhone. Instalação usa certificado GBOX/ESIGN vendido separado, sem jailbreak."),
 "aq_oxide_ios": ("oxide","AQ Oxide iPhone","ios",{1:("aqoxideios1",16.90),7:("aqoxideios7",68.90),30:("aqoxideios30",125.90)},"Mod de Oxide para iPhone. Instalação usa certificado GBOX/ESIGN vendido separado, sem jailbreak."),
 "athena_rust_ios": ("rust","Athena Rust Mobile iPhone","ios",{1:("athenarustios1",16.90),7:("athenarustios7",56.90),30:("athenarustios30",113.90)},"Mod de Rust Mobile para iPhone. Certificado GBOX/ESIGN vendido separado."),
 "drip_modapk_ff_android": ("freefire","Drip Client Free Fire Android (ModApk)","android",{1:("dripffandroid1",11.90),7:("dripffandroid7",33.90),30:("dripffandroid30",68.90)},"Mod de Free Fire para Android."),
 "drip_wire_ff_android": ("freefire","Drip Client Free Fire Android (Wire)","android",{1:("dripwireffandroid1",11.90),7:("dripwireffandroid7",56.90)},"Mod de Free Fire para Android."),
 "ultima_ff_ios": ("freefire","Ultima Free Fire iPhone","ios",{1:("ultimaffios1",22.90),7:("ultimaffios7",68.90),30:("ultimaffios30",159.90)},"Mod de Free Fire para iPhone. Certificado GBOX/ESIGN vendido separado."),
 "gbd_cod_android": ("codm","GBD Call of Duty Mobile Android","android",{1:("gbdcodandroid1",33.90),7:("gbdcodandroid7",73.90),30:("gbdcodandroid30",159.90)},"Mod de Call of Duty Mobile para Android."),
 "cloud_cod_ios": ("codm","Cloud Call of Duty Mobile iPhone","ios",{1:("cloudcodios1",22.90),7:("cloudcodios7",68.90),30:("cloudcodios30",136.90)},"Mod de Call of Duty Mobile para iPhone. Certificado GBOX/ESIGN vendido separado."),
 "contrahax_pubg_ios": ("pubg","ContraHax PUBG iPhone","ios",{1:("contrahaxpubgios1",11.90),7:("contrahaxpubgios7",45.90),30:("contrahaxpubgios30",90.90)},"Mod de PUBG Mobile para iPhone. Certificado GBOX/ESIGN vendido separado."),
 "dolphin_pubg_ios": ("pubg","Dolphin PUBG iPhone","ios",{1:("dolphinpubgios1",11.90),7:("dolphinpubgios7",45.90),30:("dolphinpubgios30",90.90)},"Mod de PUBG Mobile para iPhone. Certificado GBOX/ESIGN vendido separado."),
 "shield_pubg_android": ("pubg","Shield Zero Trace PUBG Android","android",{1:("shieldpubgandroid1",22.90),7:("shieldpubgandroid7",68.90),30:("shieldpubgandroid30",113.90)},"Mod de PUBG Mobile para Android."),
 "sapphire_counterflame_ios": ("counterflame","Sapphire Counterflame iPhone","ios",{1:("sapphirecounterflameios1",22.90),7:("sapphirecounterflameios7",90.90),30:("sapphirecounterflameios30",182.90)},"Mod de Counterflame Mobile para iPhone. Certificado GBOX/ESIGN vendido separado."),
 "tracex_arena_ios": ("arena","Tracex Arena Breakout iPhone","ios",{1:("tracexarena ios1".replace(" ",""),16.90),7:("tracexarenaios7",56.90),30:("tracexarenaios30",113.90)},"Mod de Arena Breakout para iPhone. Certificado GBOX/ESIGN vendido separado."),
 "tracex_wildrift_ios": ("wildrift","Tracex Wild Rift iPhone","ios",{1:("tracexwildriftios1",16.90),7:("tracexwildriftios7",56.90),30:("tracexwildriftios30",113.90)},"Mod de Wild Rift para iPhone. Certificado GBOX/ESIGN vendido separado."),
 "tryn_wildrift_android": ("wildrift","Tryn Wild Rift Android","android",{1:("trynwildriftandroid1",33.90),7:("trynwildriftandroid7",136.90),30:("trynwildriftandroid30",273.90)},"Mod de Wild Rift para Android."),
 "tryn_wildrift_ios": ("wildrift","Tryn Wild Rift iPhone","ios",{1:("trynwildriftios1",33.90),7:("trynwildriftios7",136.90),30:("trynwildriftios30",273.90)},"Mod de Wild Rift para iPhone. Certificado GBOX/ESIGN vendido separado."),
 "thebest_mlbb_android": ("mlbb","The Best Mobile Legends Android","android",{1:("thebestmlbbandroid1",22.90),7:("thebestmlbbandroid7",56.90),30:("thebestmlbbandroid30",113.90)},"Mod de Mobile Legends para Android."),
 "thebest_mlbb_root_android": ("mlbb","The Best Mobile Legends Android COM ROOT","android",{1:("thebestmlbbroot1",22.90),7:("thebestmlbbroot7",56.90),30:("thebestmlbbroot30",113.90)},"Mod de Mobile Legends para Android COM ROOT."),
 "aimx_ballpool_android": ("ballpool","Aim-X 8 Ball Pool Android","android",{1:("aimxballpoolandroid1",22.90),7:("aimxballpoolandroid7",56.90),30:("aimxballpoolandroid30",113.90)},"Mod de 8 Ball Pool para Android."),
 "wizard_ballpool_ios": ("ballpool","Wizard 8 Ball Pool iPhone","ios",{1:("wizardballpoolios1",22.90),7:("wizardballpoolios7",68.90),30:("wizardballpoolios30",136.90)},"Mod de 8 Ball Pool para iPhone. Certificado GBOX/ESIGN vendido separado."),
 "star_ios": ("outros","Star iPhone","ios",{1:("starios1",11.90),7:("starios7",33.90),30:("starios30",68.90)},"Mod para iPhone. Certificado GBOX/ESIGN vendido separado."),
 "hkernel_android_root": ("outros","H-Kernel Android COM ROOT","android",{1:("hkernelandroid1",16.90),7:("hkernelandroid7",45.90),30:("hkernelandroid30",90.90)},"Mod para Android COM ROOT."),
 "kernelcheat_android_root": ("outros","Kernel Cheat Android COM ROOT","android",{1:("kernelcheatandroid1",22.90),7:("kernelcheatandroid7",73.90),30:("kernelcheatandroid30",187.90)},"Mod para Android COM ROOT."),
 "kernelcheatpro_android_root": ("outros","Kernel Cheat Pro Android COM ROOT","android",{1:("kernelcheatproandroid1",28.90),7:("kernelcheatproandroid7",90.90),30:("kernelcheatproandroid30",273.90)},"Mod para Android COM ROOT."),
}
for _mod_id, (_game, _label, _platform, _plans, _desc) in CATALOG_MODS.items():
    OTHER_GAME_MODS[_mod_id] = (_game, _label, _platform, _plans)
MOD_DESCRIPTIONS = {m: v[4] for m, v in CATALOG_MODS.items()}
MOD_DESCRIPTIONS.update({
 "tracex_pubg_ios": "Mod de PUBG Mobile para iPhone. Certificado GBOX/ESIGN vendido separado, sem jailbreak.",
 "oasis_pubg_ios": "Mod de PUBG Mobile para iPhone, ESP com importação do arquivo DATA da versão. Certificado vendido separado.",
 "vnhax_pubg_ios": "Mod de PUBG Mobile para iPhone. Certificado GBOX/ESIGN vendido separado.",
 "kingmod_pubg_android": "Mod de PUBG Mobile para Android.",
 "zolocheats_pubg_android": "Mod de PUBG Mobile para Android.",
 "obsidian_pubg_android": "Bypass de PUBG Mobile para Android.",
 "tracex_valorant_ios": "Mod de Valorant Mobile para iPhone. Certificado GBOX/ESIGN vendido separado.",
 "tracex_deltaforce_ios": "Mod de Delta Force Mobile para iPhone. Certificado GBOX/ESIGN vendido separado.",
 "tracex_counterflame_ios": "Mod de Counterflame Mobile para iPhone. Certificado GBOX/ESIGN vendido separado.",
 "tracex_codm_ios": "Mod de Call of Duty Mobile para iPhone. Certificado GBOX/ESIGN vendido separado.",
 "king_pubg_ios": "Mod de PUBG Mobile para iPhone. Certificado GBOX/ESIGN vendido separado, sem jailbreak.",
 "contrahax_pubg_android": "Mod de PUBG Mobile para Android.",
 "ultima_standoff2_ios": "Mod de Standoff 2 para iPhone. Certificado GBOX/ESIGN vendido separado, sem jailbreak.",
 "jarvis_standoff2_android": "Mod de Standoff 2 para Android.",
 "titan_pubg_android_nonroot": "Mod de PUBG Mobile para Android SEM ROOT.",
 "titan_pubg_android_root": "Mod de PUBG Mobile para Android COM ROOT.",
 "anubis_ios": "Mod para iPhone. Certificado GBOX/ESIGN vendido separado.",
 "lebro_oxide_android": "Mod de Oxide para Android.",
 "athena_lastisland_ios": "Mod de Last Island of Survival para iPhone. Certificado GBOX/ESIGN vendido separado.",
 "drip_wireplus_ff_ios": "Mod de Free Fire para iPhone. Certificado GBOX/ESIGN vendido separado.",
 "king_pubg_ios": "Mod de PUBG Mobile para iPhone. Certificado GBOX/ESIGN vendido separado, sem jailbreak.",
 "contrahax_pubg_android": "Mod de PUBG Mobile para Android.",
 "ultima_standoff2_ios": "Mod de Standoff 2 para iPhone. Certificado GBOX/ESIGN vendido separado, sem jailbreak.",
 "jarvis_standoff2_android": "Mod de Standoff 2 para Android.",
 "titan_pubg_android_nonroot": "Mod de PUBG Mobile para Android SEM ROOT.",
 "titan_pubg_android_root": "Mod de PUBG Mobile para Android COM ROOT.",
 "anubis_ios": "Mod para iPhone. Certificado GBOX/ESIGN vendido separado.",
 "lebro_oxide_android": "Mod de Oxide para Android.",
 "athena_lastisland_ios": "Mod de Last Island of Survival para iPhone. Certificado GBOX/ESIGN vendido separado.",
 "drip_wireplus_ff_ios": "Mod de Free Fire para iPhone. Certificado GBOX/ESIGN vendido separado.",
 "tracex_kernel_oxide_ios": "Mod de Oxide para iPhone que roda por cima do jogo original (versão oficial que você já tem). Funções: aimbot, bullet track, ESP de inimigo, ESP de item, câmera livre e seção de idioma. Certificado GBOX/ESIGN vendido separado, sem jailbreak.",
})
# Liberados p/ venda mesmo em atualizacao (Douglas, 2026-12-29):
# so os que TEM aplicativo/guia de instalacao disponivel. Cliente
# compra e guarda a key; tempo conta da 1a ativacao no app.
# Sem aplicativo/guia continua bloqueado (updating=True, sem Pix).
RELEASED_UPDATING_MODS = set()
# Voltaram a funcionar (Undetected no ETACHEATS, conferido
# 2026-12-30): nao mostrar mais "em atualizacao" pra nao confundir
# comprador novo. Venda segue com gate de estoque/saldo do
# fornecedor; sem estoque nao gera Pix.
WORKING_CATALOG_MODS = {
    "athena_rust_ios", "drip_modapk_ff_android",
    "aimx_ballpool_android", "wizard_ballpool_ios",
    "dolphin_pubg_ios", "thebest_mlbb_android",
    "thebest_mlbb_root_android",
}
UPDATING_MODS = (set(CATALOG_MODS) - RELEASED_UPDATING_MODS
                 - WORKING_CATALOG_MODS)
# Visivel no menu, SEM preco e SEM Pix (falta preco/duracao/ID
# confirmado). Texto simples pro comprador novo entender.
VISIBLE_ONLY_MODS = {
    "titan_pubg_android_nonroot": "🔧 Este mod ainda não está à venda aqui, está em breve. Nenhum Pix é gerado. Fale com o suporte no grupo oficial ou escolha outro mod da lista.",
    "titan_pubg_android_root": "🔧 Este mod ainda não está à venda aqui, está em breve. Nenhum Pix é gerado. Fale com o suporte no grupo oficial ou escolha outro mod da lista.",
    "anubis_ios": "🔧 Este mod ainda não está à venda aqui, está em breve. Nenhum Pix é gerado. Fale com o suporte no grupo oficial ou escolha outro mod da lista.",
    "lebro_oxide_android": "🔧 ESTE MOD ESTÁ EM ATUALIZAÇÃO no momento e NÃO dá para comprar agora. Nenhum Pix é gerado. Assim que voltar, ele libera aqui no bot. Enquanto isso, escolha outro mod da lista.",
    "athena_lastisland_ios": "🔧 Este mod ainda não está à venda aqui: falta confirmar o preço. Nenhum Pix é gerado. Fale com o suporte no grupo oficial ou escolha outro mod da lista.",
    "drip_wireplus_ff_ios": "🔧 Este mod ainda não está à venda aqui: falta confirmar o preço. Nenhum Pix é gerado. Fale com o suporte no grupo oficial ou escolha outro mod da lista.",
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
            "updating": _mod_id in UPDATING_MODS,
            "updating_released": _mod_id in RELEASED_UPDATING_MODS,
            "description": MOD_DESCRIPTIONS.get(_mod_id, ""),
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
    "removed": True,  # retirado da loja a pedido do Douglas 2026-12-31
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
