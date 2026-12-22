"""Pedidos pendentes/entregues (orders.json).

Um pedido é criado quando o cliente escolhe um plano e o bot gera
o Pix no Mercado Pago. O webhook marca o pedido como pago/entregue
quando o Mercado Pago confirma o pagamento.
"""
import json
import threading
import uuid
from datetime import datetime, timezone

from config import ORDERS_FILE

_lock = threading.Lock()


def _load() -> dict:
    try:
        with open(ORDERS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save(orders: dict) -> None:
    with open(ORDERS_FILE, "w", encoding="utf-8") as f:
        json.dump(orders, f, indent=2, ensure_ascii=False)


def create_order(telegram_id: int, plan_id: str, price: float,
                 mp_payment_id: int | None = None,
                 reseller: bool = False,
                 reseller_package: bool = False) -> dict:
    order_id = f"OX-{uuid.uuid4().hex[:10].upper()}"
    order = {
        "order_id": order_id,
        "telegram_id": telegram_id,
        "plan_id": plan_id,
        "price": price,
        "mp_payment_id": mp_payment_id,
        "reseller": bool(reseller),
        "reseller_package": bool(reseller_package),
        "status": "pending",  # pending | paid | delivered | out_of_stock
        "key": None,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    with _lock:
        orders = _load()
        orders[order_id] = order
        _save(orders)
    return order


def get_order(order_id: str) -> dict | None:
    with _lock:
        return _load().get(order_id)


def find_by_mp_payment_id(mp_payment_id: int) -> dict | None:
    with _lock:
        for order in _load().values():
            if order.get("mp_payment_id") == mp_payment_id:
                return order
    return None


def update_order(order_id: str, **fields) -> dict | None:
    with _lock:
        orders = _load()
        order = orders.get(order_id)
        if not order:
            return None
        order.update(fields)
        _save(orders)
        return order


def list_all_orders() -> list[dict]:
    with _lock:
        return list(_load().values())


def list_orders_for_user(telegram_id: int) -> list[dict]:
    with _lock:
        return [o for o in _load().values()
                if o.get("telegram_id") == telegram_id]
