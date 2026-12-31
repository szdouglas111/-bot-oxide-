"""Arquivos entregues junto com a key (apps + vídeo de instalação).

Douglas envia os arquivos para o bot no privado; guardamos só o
file_id do Telegram (não o arquivo) em delivery_files.json no
DATA_DIR. Na entrega, o webhook reenvia pelo file_id.
"""
import json
import os

from config import DATA_DIR

DELIVERY_FILES_FILE = os.path.join(DATA_DIR, "delivery_files.json")

# Ordem de entrega: apps primeiro, vídeo por último.
SLOTS = ["kernelsu", "dirtyfrag", "root", "aqua", "video"]
# Arquivos do spoofer/auto-ban (enviados pela IA, nao na entrega Aqua).
SPOOFER_SLOTS = ["zygisk", "spoofer"]
# App do Tracex Kernel Oxide iPhone: slot separado, entregue SO na
# compra de key Tracex Kernel (nunca junto da entrega Aqua/Android).
TRACEX_SLOT = "tracex_kernel"
TRACEX_VIDEO_SLOT = "tracex_kernel_video"
LABELS = {
    "kernelsu": "KernelSU",
    "dirtyfrag": "DirtyFrag",
    "root": "root-my-android",
    "aqua": "AQUA Menu",
    "video": "Vídeo de instalação",
    "zygisk": "Zygisk-Next",
    "spoofer": "spooferfixautoban.zip",
    "tracex_kernel": "Tracex Kernel Oxide iPhone (IPA)",
    "tracex_kernel_video": "Vídeo de instalação Tracex Kernel",
}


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
    name = (name or "").lower()
    # Tracex Kernel iPhone: so o IPA non-jailbreak entra na entrega.
    # O .tipa e so para aparelho com jailbreak e NAO e salvo aqui,
    # para nao entregar o arquivo errado ao cliente comum.
    if ("tracex" in name or "oxide_kernel" in name) \
            and name.endswith(".ipa"):
        return TRACEX_SLOT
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
