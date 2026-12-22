"""Solicitações de revendedor (reseller_applications.json no DATA_DIR)."""
import json, threading, uuid
from datetime import datetime, timezone
from config import APPLICATIONS_FILE
_lock=threading.Lock()
def _load():
    try:
        with open(APPLICATIONS_FILE,encoding="utf-8") as f: data=json.load(f)
    except (FileNotFoundError,json.JSONDecodeError,TypeError,ValueError): return []
    return data.get("applications",[]) if isinstance(data.get("applications"),list) else []
def _save(a):
    with open(APPLICATIONS_FILE,"w",encoding="utf-8") as f: json.dump({"applications":a},f,indent=2,ensure_ascii=False)
def pending_for(user_id):
    with _lock:
        for a in _load():
            if a.get("user_id")==int(user_id) and a.get("status")=="pending": return a
    return None
def create(user_id,username,first_name,answers):
    with _lock:
        apps=_load()
        for a in apps:
            if a.get("user_id")==int(user_id) and a.get("status")=="pending": return None
        app={"id":uuid.uuid4().hex[:10],"user_id":int(user_id),"username":username or "",
             "first_name":first_name or "","answers":answers,"status":"pending",
             "created_at":datetime.now(timezone.utc).isoformat()}
        apps.append(app); _save(apps); return app
def get(app_id):
    with _lock:
        for a in _load():
            if a.get("id")==app_id: return dict(a)
    return None
def set_status(app_id,status):
    with _lock:
        apps=_load()
        for a in apps:
            if a.get("id")==app_id:
                if a.get("status")!="pending": return None
                a["status"]=status; a["decided_at"]=datetime.now(timezone.utc).isoformat()
                _save(apps); return dict(a)
    return None
def approved_for(user_id):
    """Solicitação aprovada mais recente do usuário (aguardando o pacote)."""
    with _lock:
        found = None
        for a in _load():
            if a.get("user_id")==int(user_id) and a.get("status")=="approved":
                found = a
        return dict(found) if found else None
def mark_package_paid(user_id):
    """Marca a solicitação aprovada como concluída após o pacote entregue."""
    with _lock:
        apps=_load(); changed=False
        for a in apps:
            if a.get("user_id")==int(user_id) and a.get("status")=="approved":
                a["status"]="package_paid"
                a["package_paid_at"]=datetime.now(timezone.utc).isoformat()
                changed=True
        if changed: _save(apps)
        return changed
def list_pending():
    with _lock: return [a for a in _load() if a.get("status")=="pending"]
