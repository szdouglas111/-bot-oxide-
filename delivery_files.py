"""Arquivos entregues junto com a key (apps + vídeo de instalação).

Douglas envia os arquivos para o bot no privado com uma legenda
simples (ex.: "athena android", "drip", "tracex video"); guardamos
só o file_id do Telegram (não o arquivo) em delivery_files.json no
DATA_DIR. Na entrega da key, o webhook reenvia pelo file_id:
key -> aplicativo -> tutorial ARCANJO MOD -> vídeo (se salvo).
Sem aplicativo salvo, o cliente recebe o canal de arquivos e qual
arquivo procurar, sem promessa de que ele esteja lá.
"""
import json
import os
import re
import unicodedata

from config import DATA_DIR, OTHER_GAME_MODS, PLANS

DELIVERY_FILES_FILE = os.path.join(DATA_DIR, "delivery_files.json")

# Entrega Aqua (Android root): apps primeiro, vídeo por último.
# "aqua" = AQUA Menu (só entra se Douglas mandar com legenda aqua;
# atualiza seguido, então ele precisa reenviar quando sair versão).
SLOTS = ["kernelsu", "dirtyfrag", "aquatempsu", "root", "aqua", "video"]
# Arquivos do spoofer/auto-ban (enviados pela IA, nao na entrega Aqua).
SPOOFER_SLOTS = ["zygisk", "spoofer"]
# App do Tracex Kernel Oxide iPhone: slot antigo, mantido para nao
# perder o IPA/video que Douglas ja salvou/vai salvar com "tracex".
TRACEX_SLOT = "tracex_kernel"
TRACEX_VIDEO_SLOT = "tracex_kernel_video"
LABELS = {
    "kernelsu": "KernelSU",
    "dirtyfrag": "DirtyFrag",
    "aquatempsu": "AquaTempSU",
    "root": "root-my-android",
    "aqua": "AQUA Menu",
    "video": "Vídeo de instalação Aqua",
    "zygisk": "Zygisk-Next",
    "spoofer": "spooferfixautoban.zip",
    "tracex_kernel": "Tracex Kernel Oxide iPhone (IPA)",
    "tracex_kernel_video": "Vídeo de instalação Tracex Kernel",
}

# ------------------------------------------------------------------
# Registro geral de aplicativos por mod (pedido do Douglas
# 2027-01-01: "ponha manualmente tudo" + tutorial com o nome da
# nossa loja, sem nome da loja deles).
# mod_id -> (legenda que Douglas escreve, plataforma, arquivo a
# procurar no canal se nao estiver salvo, observacao do tutorial)
# Os rotulos dos outros jogos vem de OTHER_GAME_MODS (config.py),
# entao mod novo no catalogo so precisa de uma linha aqui.
# Jarvis Oxide Android NAO entra: foi retirado da loja 2026-12-31.
# ------------------------------------------------------------------
_IOS_HINT = "o arquivo IPA mais recente com esse nome do mod"
_AND_HINT = "o arquivo APK mais recente com esse nome do mod"
MOD_APPS = {
    # Oxide iPhone / Android sem root (secoes proprias do bot)
    "athena": ("athena ios", "ios",
               "o arquivo IPA do Athena Oxide iPhone",
               "Funciona em iPhone com iOS abaixo do 27. Confere a "
               "versão em Ajustes > Geral > Sobre antes de instalar."),
    "ultima": ("ultima ios", "ios",
               "o arquivo IPA do Ultima Oxide iPhone", ""),
    "athena_android": ("athena android", "android",
                       "o APK do Athena Launcher (Athena Oxide Android)",
                       "O passo a passo completo do Athena Android "
                       "veio na mensagem da key, logo acima."),
    # Oxide outros mods
    "tracex_kernel_oxide_ios": ("tracex", "ios",
               "o arquivo IPA escrito \"Non-Jailbreak "
               "(iOS 14 ~ iOS 27.2.1)\" (11,2 MB). NÃO baixe o "
               "arquivo .tipa: esse é só para aparelho com jailbreak",
               ""),
    "cry4me_oxide_android": ("cry4me", "android", _AND_HINT, ""),
    "magic_oxide_android": ("magic", "android", _AND_HINT, ""),
    "etacheat_oxide_android": ("etacheat", "android", _AND_HINT, ""),
    "viento_oxide_android": ("viento", "android", _AND_HINT, ""),
    "lebro_oxide_android": ("lebro", "android", _AND_HINT, ""),
    "sapphire_oxide_ios": ("sapphire oxide", "ios", _IOS_HINT, ""),
    "tracex_oxide_ios": ("tracex oxide", "ios", _IOS_HINT, ""),
    "jarvis_oxide_ios": ("jarvis oxide ios", "ios", _IOS_HINT, ""),
    "aq_oxide_ios": ("aq oxide", "ios", _IOS_HINT, ""),
    # PUBG
    "tracex_pubg_ios": ("tracex pubg", "ios", _IOS_HINT, ""),
    "oasis_pubg_ios": ("oasis", "ios", _IOS_HINT,
                       "O Oasis é ESP e usa importação do arquivo "
                       "DATA da versão do jogo; se travar nessa "
                       "parte, chama o suporte no grupo oficial."),
    "vnhax_pubg_ios": ("vnhax", "ios", _IOS_HINT, ""),
    "kingmod_pubg_android": ("kingmod", "android", _AND_HINT, ""),
    "zolocheats_pubg_android": ("zolocheats", "android", _AND_HINT, ""),
    "obsidian_pubg_android": ("obsidian", "android", _AND_HINT, ""),
    "king_pubg_ios": ("king pubg", "ios", _IOS_HINT, ""),
    "contrahax_pubg_android": ("contrahax android", "android",
                               _AND_HINT, ""),
    "contrahax_pubg_ios": ("contrahax ios", "ios", _IOS_HINT, ""),
    "dolphin_pubg_ios": ("dolphin", "ios", _IOS_HINT, ""),
    "shield_pubg_android": ("shield", "android", _AND_HINT, ""),
    "titan_pubg_android_nonroot": ("titan sem root", "android",
                                   _AND_HINT, ""),
    "titan_pubg_android_root": ("titan root", "android", _AND_HINT,
                                "Essa versão precisa de root no "
                                "aparelho."),
    # Free Fire / Rust / Last Island
    "drip_modapk_ff_android": ("drip", "android",
                               "o APK do Drip Client Free Fire "
                               "(ModApk)", ""),
    "drip_wire_ff_android": ("drip wire android", "android",
                             _AND_HINT, ""),
    "drip_wireplus_ff_ios": ("drip wire ios", "ios", _IOS_HINT, ""),
    "ultima_ff_ios": ("ultima free fire", "ios", _IOS_HINT, ""),
    "athena_rust_ios": ("athena rust", "ios", _IOS_HINT, ""),
    "athena_lastisland_ios": ("athena last island", "ios",
                              _IOS_HINT, ""),
    # Standoff 2
    "jarvis_standoff2_android": ("jarvis standoff", "android",
                                 _AND_HINT, ""),
    "ultima_standoff2_ios": ("ultima standoff", "ios", _IOS_HINT, ""),
    # COD / Counterflame / Valorant / Delta Force / Arena / Wild Rift
    "gbd_cod_android": ("gbd cod", "android", _AND_HINT, ""),
    "cloud_cod_ios": ("cloud cod", "ios", _IOS_HINT, ""),
    "tracex_codm_ios": ("tracex codm", "ios", _IOS_HINT, ""),
    "sapphire_counterflame_ios": ("sapphire counterflame", "ios",
                                  _IOS_HINT, ""),
    "tracex_counterflame_ios": ("tracex counterflame", "ios",
                                _IOS_HINT, ""),
    "tracex_valorant_ios": ("tracex valorant", "ios", _IOS_HINT, ""),
    "tracex_deltaforce_ios": ("tracex delta", "ios", _IOS_HINT, ""),
    "tracex_arena_ios": ("tracex arena", "ios", _IOS_HINT, ""),
    "tracex_wildrift_ios": ("tracex wild rift", "ios", _IOS_HINT, ""),
    "tryn_wildrift_android": ("tryn android", "android",
                              _AND_HINT, ""),
    "tryn_wildrift_ios": ("tryn ios", "ios", _IOS_HINT, ""),
    # Mobile Legends / 8 Ball Pool / outros
    "thebest_mlbb_android": ("thebest", "android", _AND_HINT, ""),
    "thebest_mlbb_root_android": ("thebest root", "android",
                                  _AND_HINT,
                                  "Essa versão precisa de root no "
                                  "aparelho."),
    "aimx_ballpool_android": ("aimx", "android", _AND_HINT, ""),
    "wizard_ballpool_ios": ("wizard", "ios", _IOS_HINT, ""),
    "star_ios": ("star", "ios", _IOS_HINT, ""),
    "anubis_ios": ("anubis", "ios", _IOS_HINT, ""),
    "hkernel_android_root": ("hkernel", "android", _AND_HINT,
                             "Essa versão precisa de root no "
                             "aparelho."),
    "kernelcheat_android_root": ("kernel cheat", "android",
                                 _AND_HINT,
                                 "Essa versão precisa de root no "
                                 "aparelho."),
    "kernelcheatpro_android_root": ("kernel cheat pro", "android",
                                    _AND_HINT,
                                    "Essa versão precisa de root "
                                    "no aparelho."),
}

# Legendas extras aceitas (alem da oficial de cada mod).
_CAPTION_ALIASES = {
    "aim-x": "aimx_ballpool_android",
    "aim x": "aimx_ballpool_android",
    "athena iphone": "athena",
    "ultima iphone": "ultima",
    "tracex kernel": "tracex_kernel_oxide_ios",
    "tracex kernel ios": "tracex_kernel_oxide_ios",
    "jarvis standoff 2": "jarvis_standoff2_android",
    "contrahax pubg android": "contrahax_pubg_android",
    "contrahax pubg ios": "contrahax_pubg_ios",
    "contrahax iphone": "contrahax_pubg_ios",
    "king iphone": "king_pubg_ios",
    "drip free fire": "drip_modapk_ff_android",
    "drip modapk": "drip_modapk_ff_android",
    "ultima ff": "ultima_ff_ios",
    "titan nonroot": "titan_pubg_android_nonroot",
    "titan semroot": "titan_pubg_android_nonroot",
}
# Legenda sozinha que nao da pra saber qual mod e: bot pergunta.
AMBIGUOUS_CAPTIONS = {
    "athena": "athena android, athena ios, athena rust ou "
              "athena last island",
    "ultima": "ultima ios, ultima free fire ou ultima standoff",
    "contrahax": "contrahax android ou contrahax ios",
    "jarvis": "jarvis standoff ou jarvis oxide ios "
              "(Jarvis Oxide Android saiu da loja)",
    "sapphire": "sapphire oxide ou sapphire counterflame",
    "titan": "titan sem root ou titan root",
    "tracex kernel oxide": "tracex",
    "drip wire": "drip wire android ou drip wire ios",
    "tryn": "tryn android ou tryn ios",
    "kernel": "kernel cheat ou kernel cheat pro",
}
# Arquivos avulsos da entrega Aqua/spoofer, tambem por legenda.
_EXTRA_CAPTIONS = {
    "kernelsu": "kernelsu",
    "dirtyfrag": "dirtyfrag",
    "aquatempsu": "aquatempsu",
    "aqua temp su": "aquatempsu",
    "root": "root",
    "root my android": "root",
    "aqua": "aqua",
    "aqua menu": "aqua",
    "zygisk": "zygisk",
    "spoofer": "spoofer",
}


def mod_label(mod_id: str) -> str:
    if mod_id in OTHER_GAME_MODS:
        return OTHER_GAME_MODS[mod_id][1]
    return {"athena": "Athena Oxide iPhone",
            "ultima": "Ultima Oxide iPhone",
            "athena_android": "Athena Oxide Android (SEM ROOT)",
            }.get(mod_id, mod_id)


def app_slot(mod_id: str) -> str:
    if mod_id == "tracex_kernel_oxide_ios":
        return TRACEX_SLOT
    return f"app_{mod_id}"


def video_slot(mod_id: str) -> str:
    if mod_id == "tracex_kernel_oxide_ios":
        return TRACEX_VIDEO_SLOT
    return f"app_{mod_id}_video"


def label_for_slot(slot: str) -> str:
    if slot in LABELS:
        return LABELS[slot]
    for mod_id in MOD_APPS:
        if slot == app_slot(mod_id):
            return f"Aplicativo {mod_label(mod_id)}"
        if slot == video_slot(mod_id):
            return f"Vídeo de instalação {mod_label(mod_id)}"
    return slot


def app_for_plan(plan_id: str) -> str | None:
    """mod_id do aplicativo que vai junto da key desse plano.

    Aqua (teste/24h/7d/15d/30d), certificado, Gmail e o Jarvis
    Oxide Android removido devolvem None: Aqua tem entrega propria
    (send_delivery_files) e os outros nao tem aplicativo de mod.
    """
    plan = PLANS.get((plan_id or "").lower(), {})
    if plan.get("removed"):
        return None
    mod_id = plan.get("mod")
    return mod_id if mod_id in MOD_APPS else None


def _norm(text: str) -> str:
    t = unicodedata.normalize("NFKD", (text or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t).strip(" .!#")


def slot_for_caption(caption: str):
    """Legenda do Douglas -> (slot, eh_video) ou (None, motivo).

    Aceita a legenda oficial de cada mod, com " video" no fim para
    o video de instalacao. Legenda ambigua devolve ("?", opcoes).
    """
    cap = _norm(caption)
    if not cap:
        return None, None
    is_video = False
    if cap.endswith(" video"):
        is_video = True
        cap = cap[: -len(" video")].strip()
    if cap in AMBIGUOUS_CAPTIONS:
        return "?", AMBIGUOUS_CAPTIONS[cap]
    if cap in _EXTRA_CAPTIONS:
        slot = _EXTRA_CAPTIONS[cap]
        return (("video" if slot == "aqua" else f"{slot}_video")
                if is_video else slot), is_video
    mod_id = _CAPTION_ALIASES.get(cap)
    if mod_id is None:
        for mid, (legenda, _plat, _hint, _note) in MOD_APPS.items():
            if cap == legenda:
                mod_id = mid
                break
    if mod_id is None:
        return None, None
    return (video_slot(mod_id) if is_video
            else app_slot(mod_id)), is_video


def tutorial_text(mod_id: str) -> str:
    """Tutorial limpo ARCANJO MOD: so o necessario, sem nome/logo/
    link de outra loja, sem inventar passo que nao foi verificado.
    iPhone segue o fluxo certificado+eSign ja verificado no guia do
    Tracex; Android e instalar o APK e ativar com a key."""
    legenda, platform, _hint, note = MOD_APPS[mod_id]
    label = mod_label(mod_id)
    if platform == "ios":
        steps = (
            "1. Tenha o certificado GBOX/ESIGN instalado (vendido "
            "separado na seção 🍎 iPhone do bot).\n"
            "2. Salve o arquivo do aplicativo no eSign.\n"
            "3. No eSign, assine o aplicativo com o seu certificado "
            "e instale.\n"
            "4. Abra o aplicativo instalado e insira a key que "
            "acabou de receber. O tempo da key conta da primeira "
            "ativação no aplicativo.")
    elif mod_id == "athena_android":
        steps = (
            "1. Instale o aplicativo Athena Launcher que veio junto "
            "(permita instalar de fontes desconhecidas, se o "
            "Android pedir).\n"
            "2. Siga o passo a passo completo que veio na mensagem "
            "da key, logo acima: apagar o Oxide original, espaço "
            "livre, opções de desenvolvedor desligadas e ativar "
            "com a mesma key.")
    else:
        steps = (
            "1. Instale o aplicativo que veio junto (permita "
            "instalar de fontes desconhecidas, se o Android "
            "pedir).\n"
            "2. Abra o aplicativo e insira a key que acabou de "
            "receber. O tempo da key conta da primeira ativação "
            "no aplicativo.")
    text = (f"📲 ARCANJO MOD — Como instalar: {label}\n{steps}")
    if note:
        text += f"\n{note}"
    text += ("\n⚠️ Nenhum mod é 100% seguro: não garantimos que não "
             "dá ban, nem compatibilidade com todos os aparelhos.\n"
             "Suporte no grupo oficial: https://t.me/outimooxidechets")
    return text


def channel_fallback_text(mod_id: str) -> str:
    """Sem aplicativo salvo no bot: canal + qual arquivo procurar,
    sem prometer que ele esta la nem que funciona."""
    _legenda, _platform, hint, _note = MOD_APPS[mod_id]
    return (
        f"📦 Aplicativo do {mod_label(mod_id)}: ainda não está "
        "salvo aqui no bot. Baixe no canal de arquivos "
        "https://t.me/multipanelfiles\n"
        f"✅ Procure {hint}.\n"
        "Se não achar ou ficar na dúvida de qual arquivo é, não "
        "baixe arquivo parecido: chama o suporte no grupo oficial "
        "https://t.me/outimooxidechets que a gente te passa o "
        "certo.")


def aqua_tutorial_text() -> str:
    return (
        "📲 ARCANJO MOD — Como instalar: Aqua Oxide Android\n"
        "1. Siga o vídeo de instalação que veio junto, na ordem "
        "dos arquivos acima.\n"
        "2. Abra o aplicativo do mod e insira a key que acabou "
        "de receber. O tempo da key conta da primeira ativação.\n"
        "⚠️ Nenhum mod é 100% seguro: não garantimos que não dá "
        "ban. Root temporário só sai reiniciando o celular.\n"
        "Suporte no grupo oficial: https://t.me/outimooxidechets")


def caption_list_text() -> str:
    """Lista de legendas pro Douglas (manual do dono)."""
    lines = []
    for mod_id in sorted(MOD_APPS,
                         key=lambda m: MOD_APPS[m][0]):
        lines.append(f"• {MOD_APPS[mod_id][0]} — {mod_label(mod_id)}")
    lines.append("• aqua — AQUA Menu (reenvia quando sair versão "
                 "nova)")
    lines.append("• aquatempsu — AquaTempSU")
    lines.append("• kernelsu / dirtyfrag / root — arquivos da "
                 "entrega Aqua")
    return "\n".join(lines)


def apps_status_text() -> str:
    """O que ja esta salvo no bot vs o que falta (/apps do dono)."""
    data = load()
    saved, missing = [], []
    for mod_id in sorted(MOD_APPS, key=lambda m: MOD_APPS[m][0]):
        legenda = MOD_APPS[mod_id][0]
        has_app = bool(data.get(app_slot(mod_id), {}).get("file_id"))
        has_video = bool(
            data.get(video_slot(mod_id), {}).get("file_id"))
        line = (f"{'✅' if has_app else '❌'} {legenda} — "
                f"{mod_label(mod_id)}"
                + (" 🎬 vídeo salvo" if has_video else ""))
        (saved if has_app else missing).append(line)
    extra = []
    for slot in SLOTS + SPOOFER_SLOTS:
        ok = bool(data.get(slot, {}).get("file_id"))
        extra.append(f"{'✅' if ok else '❌'} {LABELS[slot]}")
    parts = ["📦 APLICATIVOS SALVOS NO BOT (vão junto da key)",
             f"Salvos: {len(saved)} · Faltando: {len(missing)}"]
    if saved:
        parts += ["", "✅ JÁ SALVOS (cliente recebe o arquivo):",
                  *saved]
    if missing:
        parts += ["", "❌ FALTANDO (cliente recebe só o canal de "
                  "arquivos):", *missing,
                  "", "Pra salvar: manda o arquivo aqui no privado "
                  "com a legenda da lista acima (ex.: drip). "
                  "Vídeo: mesma legenda + video (ex.: drip video)."]
    parts += ["", "Entrega Aqua/outros: " + " · ".join(extra)]
    return "\n".join(parts)


def load() -> dict:
    try:
        with open(DELIVERY_FILES_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_slot(slot: str, file_id: str, kind: str) -> None:
    data = load()
    data[slot] = {"file_id": file_id, "kind": kind}
    with open(DELIVERY_FILES_FILE, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)


def slot_for_name(name: str) -> str | None:
    """Reconhece pelo nome do arquivo (sem legenda). So casos sem
    ambiguidade; o resto Douglas identifica pela legenda."""
    name = (name or "").lower()
    # Tracex Kernel iPhone: so o IPA non-jailbreak entra na entrega.
    # O .tipa e so para aparelho com jailbreak e NAO e salvo aqui,
    # para nao entregar o arquivo errado ao cliente comum.
    if ("tracex" in name or "oxide_kernel" in name) \
            and name.endswith(".ipa") \
            and not any(g in name for g in
                        ("pubg", "valorant", "delta", "counter",
                         "cod", "arena", "wild")):
        return TRACEX_SLOT
    if "aquatempsu" in name:
        return "aquatempsu"
    if "zygisk" in name:
        return "zygisk"
    if "spoofer" in name:
        return "spoofer"
    if "kernelsu" in name:
        return "kernelsu"
    if "dirtyfrag" in name:
        return "dirtyfrag"
    if "aquamenu" in name or "aqua" in name:
        return "aqua"
    if "root" in name:
        return "root"
    return None


def configured_slots(slots: list[str] | None = None) -> list[str]:
    data = load()
    return [s for s in (slots or SLOTS)
            if data.get(s, {}).get("file_id")]
