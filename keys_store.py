"""Estoque de keys separado por plano.

Formato: keys.txt, uma key por linha, com o plano antes da key:
    teste<TAB>KEY-DE-TESTE
    24h<TAB>KEY-DE-24-HORAS
    7d<TAB>KEY-DE-7-DIAS
    15d<TAB>KEY-DE-15-DIAS
    30d<TAB>KEY-DE-30-DIAS

Key com Gmail bônus do fornecedor leva campos extras na mesma linha:
    teste<TAB>KEY<TAB>EMAIL|SENHA<TAB>24-48 horas
O bônus fica pareado com aquela key: não entra no estoque gmail
avulso e só é entregue junto com ela. Linhas antigas de 2 campos
continuam válidas.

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


# Entrada: (plano, key, gmail_bonus ou None, validade_bonus ou None)
Entry = tuple[str, str, "str | None", "str | None"]


def _read_entries() -> list[Entry]:
    entries = []
    try:
        with open(KEYS_FILE, encoding="utf-8") as f:
            for line in f:
                line = line.rstrip("\n")
                if not line.strip() or "\t" not in line:
                    continue
                parts = line.split("\t")
                plan_id, key = parts[0].strip(), parts[1].strip()
                bonus = parts[2].strip() if len(parts) > 2 else ""
                validity = parts[3].strip() if len(parts) > 3 else ""
                if plan_id in PLANS and key:
                    entries.append((plan_id, key, bonus or None,
                                    validity or None))
    except FileNotFoundError:
        return []
    return entries


def _write_entries(entries: list[Entry]) -> None:
    with open(KEYS_FILE, "w", encoding="utf-8") as f:
        for plan_id, key, bonus, validity in entries:
            line = f"{plan_id}\t{key}"
            if bonus:
                line += f"\t{bonus}"
                if validity:
                    line += f"\t{validity}"
            f.write(line + "\n")


def count_available(plan_id: str | None = None) -> int:
    with _lock:
        entries = _read_entries()
        if plan_id is None:
            return len(entries)
        return sum(1 for p, *_ in entries if p == plan_id)


def count_by_plan() -> dict[str, int]:
    with _lock:
        counts = {plan_id: 0 for plan_id in PLANS}
        for plan_id, *_ in _read_entries():
            counts[plan_id] += 1
        return counts


def count_bonus_by_plan() -> dict[str, int]:
    """Quantas keys de cada plano têm Gmail bônus pareado (sem expor dados)."""
    with _lock:
        counts = {plan_id: 0 for plan_id in PLANS}
        for plan_id, _key, bonus, _validity in _read_entries():
            if bonus:
                counts[plan_id] += 1
        return counts


def bonus_exists(bonus: str) -> bool:
    """True se esse Gmail bônus já está pareado ou no estoque gmail avulso."""
    bonus = (bonus or "").strip()
    if not bonus:
        return False
    with _lock:
        return any(bonus in (key, paired)
                   for _p, key, paired, _v in _read_entries())


def count_used() -> int:
    try:
        with open(KEYS_USED_FILE, encoding="utf-8") as f:
            return sum(1 for line in f if line.strip())
    except FileNotFoundError:
        return 0


def add_key(plan_id: str, key: str, bonus: str | None = None,
            bonus_validity: str | None = None) -> bool:
    """Adiciona uma key ao estoque do plano. False se plano/key inválidos ou duplicada.

    bonus: Gmail bônus pareado com esta key (EMAIL|SENHA ou EMAIL:SENHA).
    Não entra no estoque gmail avulso. Bônus duplicado é recusado para
    nunca entregar a mesma conta duas vezes.
    """
    plan_id = (plan_id or "").strip().lower()
    key = (key or "").strip()
    bonus = (bonus or "").strip() or None
    bonus_validity = (bonus_validity or "").strip() or None
    if plan_id not in PLANS or not key:
        return False
    if "\t" in key or "\n" in key:
        return False
    if bonus and ("\t" in bonus or "\n" in bonus or " " in bonus):
        return False
    if bonus_validity and ("\t" in bonus_validity or "\n" in bonus_validity):
        bonus_validity = None
    with _lock:
        entries = _read_entries()
        if any(k == key for _p, k, _b, _v in entries):
            return False
        if bonus and any(bonus in (k, b) for _p, k, b, _v in entries):
            return False
        entries.append((plan_id, key, bonus, bonus_validity if bonus else None))
        _write_entries(entries)
    return True


def pop_key_entry(order_id: str, telegram_id: int,
                  plan_id: str) -> tuple[str, str | None, str | None] | None:
    """Retira a primeira key do plano e retorna (key, bonus, validade).

    O bônus sai junto com a key (pareado) e nunca é registrado em
    keys_used.txt — só a marca "bonus_gmail=sim".
    """
    with _lock:
        entries = _read_entries()
        for i, (p, key, bonus, validity) in enumerate(entries):
            if p != plan_id:
                continue
            del entries[i]
            _write_entries(entries)
            now = datetime.now(timezone.utc).isoformat()
            with open(KEYS_USED_FILE, "a", encoding="utf-8") as f:
                marker = "\tbonus_gmail=sim" if bonus else ""
                f.write(f"{now}\t{order_id}\t{telegram_id}\t{plan_id}\t{key}{marker}\n")
            return key, bonus, validity
    return None


def pop_package_entries(order_id: str, telegram_id: int,
                        plan_ids) -> list[tuple[str, str, "str | None", "str | None"]] | None:
    """Retira 1 key de cada plano, tudo ou nada (pacote do revendedor).

    Se faltar key de qualquer plano, não retira nenhuma e retorna None.
    Retorna [(plano, key, bonus, validade), ...] na ordem de plan_ids.
    """
    with _lock:
        entries = _read_entries()
        chosen = []
        remaining = list(entries)
        for plan_id in plan_ids:
            for i, entry in enumerate(remaining):
                if entry[0] == plan_id:
                    chosen.append(entry)
                    del remaining[i]
                    break
            else:
                return None
        _write_entries(remaining)
        now = datetime.now(timezone.utc).isoformat()
        with open(KEYS_USED_FILE, "a", encoding="utf-8") as f:
            for plan_id, key, bonus, _validity in chosen:
                marker = "\tbonus_gmail=sim" if bonus else ""
                f.write(f"{now}\t{order_id}\t{telegram_id}\t{plan_id}\t{key}{marker}\n")
        return chosen


def pop_key(order_id: str, telegram_id: int, plan_id: str) -> str | None:
    """Compatibilidade: só a key, sem o bônus pareado."""
    entry = pop_key_entry(order_id, telegram_id, plan_id)
    return entry[0] if entry else None


def remove_last_entry(plan_id: str) -> tuple[str, str | None] | None:
    """Remove a última entrada do plano; retorna (key, bonus) ou None.

    O bônus pareado sai junto — não sobra órfão no estoque.
    """
    with _lock:
        entries = _read_entries()
        for i in range(len(entries) - 1, -1, -1):
            if entries[i][0] == plan_id:
                _p, key, bonus, _v = entries.pop(i)
                _write_entries(entries)
                return key, bonus
    return None


def remove_last(plan_id: str) -> bool:
    return remove_last_entry(plan_id) is not None
