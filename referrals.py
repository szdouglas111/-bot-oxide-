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
        return {"referred_by": {}, "counted_orders": [], "counts": {},
                "credits": {}}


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
        if total % 2 == 0:
            credits = data.setdefault("credits", {})
            credits[str(referrer)] = int(credits.get(str(referrer), 0)) + 1
        _save(data)
        return referrer, total


def count_for(referrer_id: int) -> int:
    with _lock:
        return int(_load()["counts"].get(str(referrer_id), 0))


def credits_for(user_id: int) -> int:
    with _lock:
        return int(_load().get("credits", {}).get(str(user_id), 0))


def use_credit(user_id: int) -> bool:
    """Consome 1 crédito de desconto (R$ 10). False se não tiver."""
    with _lock:
        data = _load()
        credits = data.setdefault("credits", {})
        available = int(credits.get(str(user_id), 0))
        if available <= 0:
            return False
        credits[str(user_id)] = available - 1
        _save(data)
        return True
