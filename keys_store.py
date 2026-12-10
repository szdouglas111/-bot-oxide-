"""Estoque de keys.

Formato: keys.txt, uma key por linha. Sem cabeçalho, sem vírgula.
Exemplo (keys.txt.example):
    OXIDE-AAAA-1111
    OXIDE-BBBB-2222

Quando uma key é entregue, ela é removida de keys.txt e registrada
em keys_used.txt com data, pedido e usuário — nunca é entregue 2 vezes.
"""
import threading
from datetime import datetime, timezone

from config import KEYS_FILE, KEYS_USED_FILE

_lock = threading.Lock()


def _read_keys() -> list[str]:
    try:
        with open(KEYS_FILE, encoding="utf-8") as f:
            return [line.strip() for line in f if line.strip()]
    except FileNotFoundError:
        return []


def count_available() -> int:
    with _lock:
        return len(_read_keys())


def count_used() -> int:
    try:
        with open(KEYS_USED_FILE, encoding="utf-8") as f:
            return sum(1 for line in f if line.strip())
    except FileNotFoundError:
        return 0


def add_key(key: str) -> bool:
    """Adiciona uma key ao estoque. Retorna False se vazia ou duplicada."""
    key = (key or "").strip()
    if not key:
        return False
    with _lock:
        existing = _read_keys()
        if key in existing:
            return False
        with open(KEYS_FILE, "a", encoding="utf-8") as f:
            f.write(key + "\n")
    return True


def pop_key(order_id: str, telegram_id: int) -> str | None:
    """Retira a primeira key disponível e registra a entrega.

    Retorna a key, ou None se o estoque estiver vazio.
    """
    with _lock:
        keys = _read_keys()
        if not keys:
            return None
        key = keys.pop(0)
        with open(KEYS_FILE, "w", encoding="utf-8") as f:
            for k in keys:
                f.write(k + "\n")
        now = datetime.now(timezone.utc).isoformat()
        with open(KEYS_USED_FILE, "a", encoding="utf-8") as f:
            f.write(f"{now}\t{order_id}\t{telegram_id}\t{key}\n")
    return key
