"""Indicações: quem indicou quem e compras contadas."""
import json
import threading
import time

from config import REFERRALS_FILE

_lock = threading.Lock()
# Um Pix não pago não pode comer o desconto para sempre: a reserva
# vale por 24h e depois o crédito volta sozinho.
RESERVATION_TTL_SECONDS = 24 * 60 * 60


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


def load_all() -> dict:
    """Dados completos das indicações (pro resumo /divulgadores)."""
    with _lock:
        return _load()


def remember_name(user_id: int, label: str) -> None:
    """Guarda o nome/@usuario de quem divulga, pro dono saber
    quem é quem no /divulgadores. Só grava se mudou."""
    label = (label or "").strip()
    if not label:
        return
    with _lock:
        data = _load()
        names = data.setdefault("names", {})
        if names.get(str(user_id)) != label:
            names[str(user_id)] = label
            _save(data)


REWARD_MODES = ("desconto", "dinheiro")


def set_reward_mode(user_id: int, mode: str) -> bool:
    """Guarda a escolha do divulgador: desconto ou dinheiro.

    Quem escolhe dinheiro não ganha novo crédito de desconto
    (count_purchase); quem escolhe desconto (ou nunca escolheu)
    segue com o desconto automático de sempre.
    """
    if mode not in REWARD_MODES:
        return False
    with _lock:
        data = _load()
        modes = data.setdefault("reward_mode", {})
        modes[str(user_id)] = mode
        _save(data)
        return True


def reward_mode_for(user_id: int):
    """'desconto', 'dinheiro' ou None (ainda não escolheu)."""
    with _lock:
        mode = (_load().get("reward_mode") or {}).get(str(user_id))
    return mode if mode in REWARD_MODES else None


def count_purchase(order_id: str, buyer_id: int, plan_id: str = None,
                   is_new_customer: bool = True):
    """Conta a compra para quem indicou. Retorna (referrer_id, total) ou None.

    Além da contagem do desconto, grava a venda em data["sales"]
    (plano + data) pro resumo de comissão dos divulgadores
    (/divulgadores). A regra do desconto não muda.

    Regra do Douglas (2026-12-29): só conta cliente NOVO, que
    nunca comprou na loja. Se o comprador já tinha compra paga
    antes desta (is_new_customer=False, checado no webhook contra
    orders.json excluindo o pedido atual), a compra não conta:
    sem contagem, sem crédito de desconto e sem venda no resumo
    de comissão. A primeira compra conta; a segunda, não.
    """
    if not is_new_customer:
        return None
    with _lock:
        data = _load()
        if order_id in data["counted_orders"]:
            return None
        referrer = data["referred_by"].get(str(buyer_id))
        if not referrer or int(referrer) == int(buyer_id):
            return None
        data["counted_orders"].append(order_id)
        from datetime import datetime, timezone
        data.setdefault("sales", []).append({
            "order_id": order_id,
            "referrer": referrer,
            "buyer": buyer_id,
            "plan_id": plan_id,
            "at": datetime.now(timezone.utc).isoformat(),
        })
        total = int(data["counts"].get(str(referrer), 0)) + 1
        data["counts"][str(referrer)] = total
        # Quem escolheu comissão em dinheiro não ganha crédito de
        # desconto novo (a venda acima continua registrada pro
        # resumo). Crédito já ganho antes fica guardado e utilizável.
        mode = (data.get("reward_mode") or {}).get(str(referrer))
        if total % 2 == 0 and mode != "dinheiro":
            credits = data.setdefault("credits", {})
            credits[str(referrer)] = int(credits.get(str(referrer), 0)) + 1
        _save(data)
        return referrer, total


def count_for(referrer_id: int) -> int:
    with _lock:
        return int(_load()["counts"].get(str(referrer_id), 0))


def _release_expired(data: dict) -> None:
    """Devolve créditos de reservas vencidas (Pix não pago)."""
    reserved = data.setdefault("reserved", {})
    credits = data.setdefault("credits", {})
    now = time.time()
    for order_id, entry in list(reserved.items()):
        if now - float(entry.get("created_at", 0)) > RESERVATION_TTL_SECONDS:
            user_id = str(entry.get("user_id"))
            credits[user_id] = int(credits.get(user_id, 0)) + 1
            del reserved[order_id]


def credits_for(user_id: int) -> int:
    with _lock:
        data = _load()
        _release_expired(data)
        _save(data)
        return int(data.get("credits", {}).get(str(user_id), 0))


def reserve_credit(user_id: int, order_id: str) -> bool:
    """Reserva 1 crédito para este pedido, sem consumir de vez.

    O crédito só é gasto quando o pagamento confirma
    (confirm_credit). Se o Pix falhar ou não for pago, ele volta
    (release_credit ou vencimento da reserva).
    """
    with _lock:
        data = _load()
        _release_expired(data)
        reserved = data.setdefault("reserved", {})
        if order_id in reserved:
            _save(data)
            return True
        credits = data.setdefault("credits", {})
        available = int(credits.get(str(user_id), 0))
        if available <= 0:
            _save(data)
            return False
        credits[str(user_id)] = available - 1
        reserved[order_id] = {"user_id": user_id,
                              "created_at": time.time()}
        _save(data)
        return True


def release_credit(order_id: str) -> None:
    """Devolve o crédito reservado (Pix não gerou / não foi pago)."""
    with _lock:
        data = _load()
        entry = data.setdefault("reserved", {}).pop(order_id, None)
        if entry:
            credits = data.setdefault("credits", {})
            user_id = str(entry.get("user_id"))
            credits[user_id] = int(credits.get(user_id, 0)) + 1
        _save(data)


def confirm_credit(order_id: str) -> None:
    """Pagamento confirmado: o crédito reservado é gasto de vez."""
    with _lock:
        data = _load()
        data.setdefault("reserved", {}).pop(order_id, None)
        _save(data)
