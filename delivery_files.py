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
LABELS = {
    "kernelsu": "KernelSU",
    "dirtyfrag": "DirtyFrag",
    "root": "root-my-android",
    "aqua": "AQUA Menu",
    "video": "Vídeo de instalação",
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
    if "kernelsu" in name:
        return "kernelsu"
    if "dirtyfrag" in name:
        return "dirtyfrag"
    if "aquamenu" in name or "aqua" in name:
        return "aqua"
    if "root" in name:
        return "root"
    return None


def configured_slots() -> list[str]:
    data = load()
    return [s for s in SLOTS if data.get(s, {}).get("file_id")]
