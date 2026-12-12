"""Indicações: quem indicou quem e compras contadas."""
import json
import threading

from config import REFERRALS_FILE

_lock = threading.Lock()


def _load() -> dict:
    try:
        with open(REFERRALS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"referred_by": {}, "counted_orders": [], "counts": {}}


def _save(data: dict) -> None:
    with open(REFERRALS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def register(referred_id: int, referrer_id: int) -> bool:
    if referred_id == referrer_id:
        return False
    with _lock:
        data = _load()
        if str(referred_id) in data["referred_by"]:
            return False
        data["referred_by"][str(referred_id)] = referrer_id
        _save(data)
        return True


def count_purchase(order_id: str, buyer_id: int):
    """Conta a compra para quem indicou. Retorna (referrer_id, total) ou None."""
    with _lock:
        data = _load()
        if order_id in data["counted_orders"]:
            return None
        referrer = data["referred_by"].get(str(buyer_id))
        if not referrer:
            return None
        data["counted_orders"].append(order_id)
        total = int(data["counts"].get(str(referrer), 0)) + 1
        data["counts"][str(referrer)] = total
        _save(data)
        return referrer, total


def count_for(referrer_id: int) -> int:
    with _lock:
        return int(_load()["counts"].get(str(referrer_id), 0))
