"""Destino dos comprovantes de venda no grupo do Telegram.

Douglas manda /comprovanteaqui dentro do tópico comprovantes-pix;
guardamos chat_id + message_thread_id em receipts.json no DATA_DIR.
"""
import json
import os

from config import DATA_DIR

RECEIPTS_FILE = os.path.join(DATA_DIR, "receipts.json")


def load() -> dict:
    try:
        with open(RECEIPTS_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save(chat_id: int, message_thread_id: int | None) -> None:
    with open(RECEIPTS_FILE, "w", encoding="utf-8") as fh:
        json.dump({"chat_id": chat_id,
                   "message_thread_id": message_thread_id}, fh)
