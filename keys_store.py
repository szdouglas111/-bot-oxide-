"""Estoque de keys separado por plano.

Formato: keys.txt, uma key por linha, com o plano antes da key:
    teste<TAB>KEY-DE-TESTE
    24h<TAB>KEY-DE-24-HORAS
    7d<TAB>KEY-DE-7-DIAS
    15d<TAB>KEY-DE-15-DIAS
    30d<TAB>KEY-DE-30-DIAS

Assim, quem compra 30 dias só recebe uma key cadastrada como 30d,
nunca uma key de outro plano. Linhas antigas sem plano são ignoradas
na contagem/entrega (não dá para saber a duração delas).

Quando uma key é entregue, ela é removida de keys.txt e registrada
em keys_used.txt com data, pedido, usuário, plano e key.
"""
import threading
from datetime import datetime, timezone

from config import KEYS_FILE, KEYS_USED_FILE, PLANS

_lock = threading.Lock()


def _read_entries() -> list[tuple[str, str]]:
    entries = []
    try:
        with open(KEYS_FILE, encoding="utf-8") as f:
            for line in f:
                line = line.rstrip("\n")
                if not line.strip() or "\t" not in line:
                    continue
                plan_id, key = line.split("\t", 1)
                plan_id, key = plan_id.strip(), key.strip()
                if plan_id in PLANS and key:
                    entries.append((plan_id, key))
    except FileNotFoundError:
        return []
    return entries


def _write_entries(entries: list[tuple[str, str]]) -> None:
    with open(KEYS_FILE, "w", encoding="utf-8") as f:
        for plan_id, key in entries:
            f.write(f"{plan_id}\t{key}\n")


def count_available(plan_id: str | None = None) -> int:
    with _lock:
        entries = _read_entries()
        if plan_id is None:
            return len(entries)
        return sum(1 for p, _ in entries if p == plan_id)


def count_by_plan() -> dict[str, int]:
    with _lock:
        counts = {plan_id: 0 for plan_id in PLANS}
        for plan_id, _ in _read_entries():
            counts[plan_id] += 1
        return counts


def count_used() -> int:
    try:
        with open(KEYS_USED_FILE, encoding="utf-8") as f:
            return sum(1 for line in f if line.strip())
    except FileNotFoundError:
        return 0


def add_key(plan_id: str, key: str) -> bool:
    """Adiciona uma key ao estoque do plano. False se plano/key inválidos ou duplicada."""
    plan_id = (plan_id or "").strip().lower()
    key = (key or "").strip()
    if plan_id not in PLANS or not key:
        return False
    with _lock:
        entries = _read_entries()
        if any(k == key for _, k in entries):
            return False
        entries.append((plan_id, key))
        _write_entries(entries)
    return True


def pop_key(order_id: str, telegram_id: int, plan_id: str) -> str | None:
    """Retira a primeira key do plano comprado e registra a entrega."""
    with _lock:
        entries = _read_entries()
        for i, (p, key) in enumerate(entries):
            if p != plan_id:
                continue
            del entries[i]
            _write_entries(entries)
            now = datetime.now(timezone.utc).isoformat()
            with open(KEYS_USED_FILE, "a", encoding="utf-8") as f:
                f.write(f"{now}\t{order_id}\t{telegram_id}\t{plan_id}\t{key}\n")
            return key
    return None

def remove_last(plan_id: str) -> bool:
    with _lock:
        entries=_read_entries()
        for i in range(len(entries)-1,-1,-1):
            if entries[i][0]==plan_id:
                del entries[i];_write_entries(entries);return True
    return False
