"""Revendedores autorizados (resellers.json no DATA_DIR).
Regra: no mínimo 1 compra paga a cada 7 dias, senão acesso cortado."""
import json, threading
from datetime import datetime, timedelta, timezone
from config import RESELLERS_FILE
_lock=threading.Lock()
RULE_DAYS=7
WARNING=("⚠️ Regra do revendedor: precisa fazer no mínimo 1 venda/compra "
"a cada 7 dias, senão o bot corta automaticamente o acesso de revendedor.")
def _now(): return datetime.now(timezone.utc)
def _load():
    try:
        with open(RESELLERS_FILE,encoding="utf-8") as f: data=json.load(f)
    except (FileNotFoundError,json.JSONDecodeError,TypeError,ValueError): return {}
    # compat formato antigo lista
    if isinstance(data.get("resellers"),list):
        return {str(int(x)):{"added_at":_now().isoformat(),"last_purchase_at":None} for x in data["resellers"]}
    return data.get("resellers",{}) if isinstance(data.get("resellers"),dict) else {}
def _save(d):
    with open(RESELLERS_FILE,"w",encoding="utf-8") as f: json.dump({"resellers":d},f,indent=2,ensure_ascii=False)
def _expired(entry):
    ref=entry.get("last_purchase_at") or entry.get("added_at")
    try: dt=datetime.fromisoformat(ref)
    except (TypeError,ValueError): return False
    if dt.tzinfo is None: dt=dt.replace(tzinfo=timezone.utc)
    return _now()-dt>timedelta(days=RULE_DAYS)
def check_and_cut(telegram_id):
    """(is_reseller, was_cut_now)"""
    with _lock:
        d=_load(); e=d.get(str(int(telegram_id)))
        if not e: return (False,False)
        if _expired(e):
            del d[str(int(telegram_id))]; _save(d); return (False,True)
        return (True,False)
def is_reseller(telegram_id): return check_and_cut(telegram_id)[0]
def add_reseller(telegram_id):
    with _lock:
        d=_load()
        if str(int(telegram_id)) in d: return False
        d[str(int(telegram_id))]={"added_at":_now().isoformat(),"last_purchase_at":None}; _save(d); return True
def remove_reseller(telegram_id):
    with _lock:
        d=_load()
        if str(int(telegram_id)) not in d: return False
        del d[str(int(telegram_id))]; _save(d); return True
def list_resellers():
    with _lock: return sorted(int(k) for k in _load())
def record_purchase(telegram_id):
    with _lock:
        d=_load(); e=d.get(str(int(telegram_id)))
        if e: e["last_purchase_at"]=_now().isoformat(); _save(d)
def cut_expired():
    """Remove vencidos, retorna ids cortados."""
    with _lock:
        d=_load(); cut=[int(k) for k,v in d.items() if _expired(v)]
        for k in cut: del d[str(k)]
        if cut: _save(d)
        return cut
