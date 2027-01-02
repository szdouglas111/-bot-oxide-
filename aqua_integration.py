"""Integracao Aqua API <-> bot ARCANJO MOD (aprovado 2026-12-25).

Espelha o padrao do MultiPanel ja vivo:
- webhook.py deliver_key: SO depois do Pix aprovado e SO se o
  estoque manual do Douglas nao cobre o pedido inteiro (prioridade
  do estoque dele, 2026-12-26; planos teste/24h/7d/15d/30d,
  inclusive venda de revendedor). Falha/sem saldo/price_changed/
  pending -> alerta privado pro Douglas e entrega manual. Nunca
  entrega de graca/parcial, nunca cobra 2x (Idempotency-Key estavel
  por pedido).
- bot.py: com estoque manual 0, libera o Pix de plano Aqua somente
  se o saldo da carteira Aqua cobre o custo (cache de 60s). Senao
  vale o bloqueio atual + alerta. Pacote de entrada do revendedor:
  planos faltantes podem vir da API se o saldo cobre a soma.
- bot.py /aqua (admin, privado): saldo + custo por plano + venda
  automatica LIGADA/DESLIGADA. Nunca mostra a chave da API.
Emergencia: AQUA_API_ENABLED=0 no Render volta ao estoque manual.
"""
import logging
import threading
import time

import aqua_api

log = logging.getLogger("aqua_integration")

AQUA_PLANS = tuple(aqua_api.PLAN_DAYS)


def _alert(alert_admin, texto):
    if alert_admin:
        try:
            alert_admin(texto)
        except Exception:
            log.exception("Falha alertando admin (Aqua)")


def _buy_one(order_id, plan_id, client, alert_admin):
    """Compra 1 key do plano. Retorna (code, customer_text) ou None."""
    days = aqua_api.PLAN_DAYS[plan_id]
    max_price = aqua_api.PLAN_COST[plan_id]
    ref = aqua_api.make_ref(order_id, plan_id)
    try:
        order = client.order_key(days, max_price, ref)
    except aqua_api.AquaError as exc:
        log.warning("Aqua order falhou pedido %s plano %s: %s",
                    order_id, plan_id, exc.code)
        if exc.code == "insufficient_funds":
            motivo = ("SALDO INSUFICIENTE na carteira Aqua — recarregue "
                      "no bot da Aqua para voltar a vender automatico")
        elif exc.code == "price_changed":
            motivo = (f"o custo subiu para {exc.price} USDT (acima do "
                      f"teto {max_price:.2f}); NAO comprei mais caro")
        elif exc.code == "pending":
            motivo = ("pedido ficou PENDENTE na Aqua (a key pode ja "
                      "ter sido comprada; retry nao cobra de novo)")
        elif exc.code in ("unauthorized", "forbidden"):
            motivo = "chave de API recusada (trocada/revogada?)"
        else:
            motivo = f"erro {exc.code}: {exc.message}".strip()
        _alert(alert_admin,
               f"⚠️ Aqua nao entregou o pedido {order_id} "
               f"(plano {plan_id}): {motivo}. O estoque manual nao "
               "cobria o pedido; entregue a key na mao.")
        return None
    key = order.get("key") or {}
    code = key.get("code")
    if order.get("status") != "delivered" or not code:
        _alert(alert_admin,
               f"⚠️ Pedido {order_id} (plano {plan_id}) voltou da Aqua "
               f"com status {order.get('status')} sem key. Nao "
               "entreguei nada; entregue a key na mao.")
        return None
    # Nao logar a key. So pedido/plano/custo p/ conferencia.
    log.info("Aqua entregou pedido %s plano %s custo %s %s",
             order_id, plan_id, order.get("price"),
             order.get("currency", "USDT"))
    return code, (key.get("customer_text") or "")


def try_api_key(order, client=None, alert_admin=None):
    """Pedido ja PAGO de plano Aqua -> (code, customer_text) ou None
    se o estoque manual nao cobria. Nunca levanta excecao."""
    plan_id = str(order.get("plan_id", "")).lower()
    if plan_id not in AQUA_PLANS or not aqua_api.api_enabled():
        return None
    client = client or _shared_client()
    try:
        return _buy_one(order["order_id"], plan_id, client, alert_admin)
    except Exception:
        log.exception("Aqua try_api_key pedido %s", order.get("order_id"))
        return None


def try_api_package(order, missing_plans, client=None, alert_admin=None):
    """Pacote do revendedor: compra na API so os planos faltantes.

    Retorna {plano: (code, customer_text)} com TODOS os faltantes, ou
    None se algum falhar (as keys ja compradas ficam registradas no
    alerta por plano, sem expor as keys, para entrega manual).
    """
    missing = [p for p in missing_plans if p in AQUA_PLANS]
    if len(missing) != len(list(missing_plans)) or \
            not aqua_api.api_enabled():
        return None
    client = client or _shared_client()
    bought = {}
    for plan_id in missing:
        got = _buy_one(order["order_id"], plan_id, client, alert_admin)
        if not got:
            if bought:
                _alert(alert_admin,
                       f"⚠️ Pacote {order['order_id']}: comprei na Aqua "
                       f"os planos {', '.join(sorted(bought))}, mas "
                       f"faltou {plan_id}. Keys compradas nao foram "
                       "entregues; confira antes de entregar na mao "
                       "para nao comprar de novo.")
            return None
        bought[plan_id] = got
    return bought


# ---------------- Pix com estoque manual 0 (cache curto) ----------------
_CACHE_TTL_S = 60
_CACHE_ERR_TTL_S = 15
_cache = {"at": 0.0, "client_id": None, "snapshot": None, "error": None}
_cache_lock = threading.Lock()


_default_client = None


def _shared_client():
    """Cliente padrao unico: sem isso cada chamada criava um cliente
    novo, o cache de 60s nunca acertava e cada toque no bot batia
    na Aqua do zero (tela carregando por muito tempo)."""
    global _default_client
    if _default_client is None:
        _default_client = aqua_api.AquaClient()
    return _default_client


def clear_cache():
    with _cache_lock:
        _cache.update(at=0.0, client_id=None, snapshot=None, error=None)


def _snapshot(client, now=None):
    """Dict de /v1/products (balance+keys) com cache; levanta AquaError."""
    now = time.time() if now is None else now
    with _cache_lock:
        if _cache["client_id"] == id(client):
            if _cache["snapshot"] is not None and \
                    now - _cache["at"] < _CACHE_TTL_S:
                return _cache["snapshot"]
            if _cache["error"] is not None and \
                    now - _cache["at"] < _CACHE_ERR_TTL_S:
                raise _cache["error"]
    try:
        snapshot = client.products()
    except aqua_api.AquaError as exc:
        with _cache_lock:
            _cache.update(at=now, client_id=id(client),
                          snapshot=None, error=exc)
        raise
    with _cache_lock:
        _cache.update(at=now, client_id=id(client),
                      snapshot=snapshot, error=None)
    return snapshot


def _live_price(snapshot, days):
    for entry in snapshot.get("keys") or []:
        try:
            if int(entry.get("days")) == int(days):
                return float(entry.get("price"))
        except (TypeError, ValueError):
            continue
    return None


def _can_afford(snapshot, plan_ids) -> bool:
    try:
        balance = float(snapshot.get("balance"))
    except (TypeError, ValueError):
        return False
    total = 0.0
    for plan_id in plan_ids:
        price = _live_price(snapshot, aqua_api.PLAN_DAYS[plan_id])
        if price is None or price > aqua_api.PLAN_COST[plan_id]:
            return False  # custo subiu/ sumiu: nao libera Pix
        total += price
    return balance >= total


def api_can_sell(plan_id, qty=1, client=None, now=None) -> bool:
    """True so se API ligada + plano Aqua + saldo cobre o custo."""
    plan_id = str(plan_id or "").lower()
    if plan_id not in AQUA_PLANS or not aqua_api.api_enabled():
        return False
    client = client or _shared_client()
    try:
        snapshot = _snapshot(client, now=now)
    except aqua_api.AquaError as exc:
        log.warning("Aqua api_can_sell %s: %s", plan_id, exc.code)
        return False
    return _can_afford(snapshot, [plan_id] * max(1, int(qty or 1)))


def package_can_sell(missing_plans, client=None, now=None) -> bool:
    """Pacote revendedor: saldo cobre a soma dos planos faltantes."""
    missing = [str(p).lower() for p in missing_plans]
    if not missing or any(p not in AQUA_PLANS for p in missing):
        return False
    if not aqua_api.api_enabled():
        return False
    client = client or _shared_client()
    try:
        snapshot = _snapshot(client, now=now)
    except aqua_api.AquaError as exc:
        log.warning("Aqua package_can_sell: %s", exc.code)
        return False
    return _can_afford(snapshot, missing)


# ---------------- /aqua (admin): saldo + custos ----------------
def format_report(snapshot):
    balance = snapshot.get("balance")
    currency = snapshot.get("currency", "USDT")
    try:
        balance_txt = f"{float(balance):.2f}"
    except (TypeError, ValueError):
        balance_txt = str(balance)
    lines = [
        "🔌 AQUA (revendedor)",
        f"💵 Carteira: {balance_txt} {currency}",
        "🤖 Venda automatica: "
        + ("LIGADA" if aqua_api.api_enabled() else "DESLIGADA")
        + " (teste/24h/7d/15d/30d + contas level, inclusive "
          "revendedor nas keys)",
        "",
        "Seu custo por key (teto da compra automatica):",
    ]
    for plan_id in AQUA_PLANS:
        live = _live_price(snapshot, aqua_api.PLAN_DAYS[plan_id])
        live_txt = (f" · agora {live:.2f}" if live is not None else "")
        lines.append(f"• {plan_id}: {aqua_api.PLAN_COST[plan_id]:.2f} "
                     f"{currency}{live_txt}")
    lines += ["",
              "Sem saldo, o Pix do plano zerado nao gera e eu te aviso. "
              "Recarrega no bot da Aqua Shop.",
              "",
              "📦 Tudo que a API da Aqua devolveu:"]
    lines += _catalog_lines(snapshot)
    text = "\n".join(lines)
    return text[:3500] + ("\n…(cortado)" if len(text) > 3500 else "")


_SENSITIVE = ("code", "key", "password", "senha", "email", "token",
              "secret", "credential", "login", "customer_text")


def _safe_value(value):
    if isinstance(value, bool) or value is None:
        return str(value)
    if isinstance(value, (int, float)):
        return f"{value:g}" if isinstance(value, float) else str(value)
    if isinstance(value, str):
        return value[:60]
    return type(value).__name__


def _catalog_lines(snapshot):
    """Lista generica de /v1/products: todas as colecoes/campos, sem
    segredos. Serve pra descobrir se a API vende Gmail/contas alem
    das keys (o script do fornecedor so documenta product=\"key\")."""
    lines = []
    for name, value in (snapshot or {}).items():
        if name in ("ok", "balance", "currency"):
            continue
        if isinstance(value, list):
            lines.append(f"• {name}: {len(value)} item(ns)")
            for item in value[:30]:
                if isinstance(item, dict):
                    fields = [f"{k}={_safe_value(v)}"
                              for k, v in item.items()
                              if not any(s in str(k).lower()
                                         for s in _SENSITIVE)]
                    lines.append("  - " + (", ".join(fields) or "(sem campos)"))
                else:
                    lines.append(f"  - {_safe_value(item)}")
        elif isinstance(value, dict):
            fields = [f"{k}={_safe_value(v)}" for k, v in value.items()
                      if not any(s in str(k).lower() for s in _SENSITIVE)]
            lines.append(f"• {name}: " + (", ".join(fields) or "(vazio)"))
        else:
            lines.append(f"• {name}: {_safe_value(value)}")
    return lines or ["(a API nao devolveu nenhum produto)"]


def fetch_balance(client=None):
    """Saldo ao vivo da carteira Aqua -> float USDT. Levanta AquaError."""
    client = client or _shared_client()
    return float(client.me().get("balance"))


def fetch_report(client=None):
    client = client or _shared_client()
    return format_report(client.products())


# ---- Contas level (Aqua) -------------------------------------------
# /v1/products devolve accounts:[{account_id, level, price}] e
# warranty_minutes. Pedido (guia do fornecedor, prints Douglas
# 2026-12-25 22:05): POST /v1/orders {"product":"account",
# "account_id":..., "max_price":..., "lang":"pt"} + Idempotency-Key;
# resposta order.account {gmail, password, login_minutes_left}.
# Estoque muda toda hora: reler produtos a cada 30-60s e, em
# sold_out/price_changed, recarregar e tentar outra conta do mesmo
# level (1 retry). Gmail avulso NAO tem produto na API (sem colecao
# gmail em /v1/products): continua estoque manual.
USD_BRL = 5.70


def account_price_brl(level, cost_usdt):
    """Custo convertido + margem do Douglas (R$1 em toda conta,
    2026-12-25), arredondado para cima ate ,90. Nunca abaixo de
    custo+margem."""
    import math
    margin = 1.00
    raw = float(cost_usdt) * USD_BRL + margin
    price = math.ceil(raw - 0.90) + 0.90
    return round(max(price, raw), 2)


def account_offers(products):
    """{level: {count, cheapest_usdt, price_brl}} so de levels em
    estoque na API. Sem account_id/credencial no retorno."""
    offers = {}
    for acc in (products or {}).get("accounts") or []:
        try:
            level = int(acc.get("level"))
            price = float(acc.get("price"))
        except (TypeError, ValueError):
            continue
        cur = offers.setdefault(level, {"count": 0, "cheapest": price})
        cur["count"] += 1
        cur["cheapest"] = min(cur["cheapest"], price)
    for level, cur in offers.items():
        cur["price_brl"] = account_price_brl(level, cur["cheapest"])
    return offers


def fetch_account_offers(client=None):
    """(offers, balance, warranty_minutes) ou levanta AquaError.
    Cache de 60s do snapshot (guia: atualizar a cada 30-60s)."""
    client = client or _shared_client()
    products = _snapshot(client)
    return (account_offers(products), products.get("balance"),
            products.get("warranty_minutes"))


def account_candidates(products, level, max_price=None):
    """Contas do level ordenadas por preco (mais barata primeiro).
    INTERNO: traz account_id; nunca mostrar/logar pro cliente."""
    out = []
    for acc in (products or {}).get("accounts") or []:
        try:
            if int(acc.get("level")) != int(level):
                continue
            price = float(acc.get("price"))
        except (TypeError, ValueError):
            continue
        account_id = acc.get("account_id") or acc.get("id")
        if not account_id:
            continue
        if max_price is not None and price > float(max_price) + 1e-9:
            continue
        out.append({"account_id": str(account_id), "price": price})
    return sorted(out, key=lambda c: c["price"])


def cheapest_account(level, client=None):
    """(candidato, balance, warranty) da conta mais barata do level
    no snapshot (cache 60s), ou (None, balance, warranty)."""
    client = client or _shared_client()
    products = _snapshot(client)
    cands = account_candidates(products, level)
    return (cands[0] if cands else None, products.get("balance"),
            products.get("warranty_minutes"))


def try_api_account(order, client=None, alert_admin=None):
    """Pedido de conta JA PAGO -> dict {gmail, password,
    login_minutes_left, level, cost} ou None (suporte resolve).
    Compra direto da Aqua; sold_out/price_changed/not_for_sale ->
    recarrega produtos e tenta 1 outra conta do mesmo level ate o
    max_price do pedido. Nunca loga credencial nem account_id."""
    if not aqua_api.api_enabled():
        return None
    try:
        level = int(order.get("account_level"))
        max_price = float(order.get("account_max_price_usdt"))
    except (TypeError, ValueError):
        _alert(alert_admin,
               f"⚠️ Pedido de conta {order.get('order_id')} sem "
               "level/max_price gravado; entregue na mao.")
        return None
    client = client or _shared_client()
    tried = set()
    last_code = "sold_out"
    for attempt in range(2):
        try:
            products = client.products()  # estoque fresco na entrega
        except aqua_api.AquaError as exc:
            last_code = exc.code
            break
        cands = [c for c in account_candidates(products, level,
                                               max_price)
                 if c["account_id"] not in tried]
        if not cands:
            last_code = "sold_out"
            break
        cand = cands[0]
        tried.add(cand["account_id"])
        ref = aqua_api.make_ref(order["order_id"],
                                "acc" if attempt == 0 else "acc2")
        try:
            bought = client.order_account(cand["account_id"],
                                          max_price, ref)
        except aqua_api.AquaError as exc:
            last_code = exc.code
            log.warning("Aqua conta pedido %s level %s tentativa %s: %s",
                        order["order_id"], level, attempt + 1, exc.code)
            if exc.code in ("sold_out", "price_changed",
                            "not_for_sale") and attempt == 0:
                continue  # recarrega e tenta outra do mesmo level
            break
        account = bought.get("account") or {}
        if (bought.get("status") != "delivered"
                or not account.get("gmail")
                or not account.get("password")):
            last_code = str(bought.get("status") or "sem_conta")
            break
        log.info("Aqua conta entregue pedido %s level %s custo %s %s",
                 order["order_id"], level, bought.get("price"),
                 bought.get("currency", "USDT"))
        return {"gmail": account["gmail"],
                "password": account["password"],
                "login_minutes_left":
                    account.get("login_minutes_left"),
                "level": level, "cost": bought.get("price")}
    motivos = {
        "sold_out": "contas desse level acabaram/encareceram na Aqua",
        "price_changed": "preco da conta subiu acima do teto",
        "not_for_sale": "conta saiu de venda na Aqua",
        "insufficient_funds": "SALDO INSUFICIENTE na carteira Aqua",
        "pending": "pedido ficou PENDENTE na Aqua (pode ja ter "
                   "comprado; nao compre de novo sem conferir)",
        "unauthorized": "chave de API recusada",
        "forbidden": "chave de API recusada/conta bloqueada",
    }
    _alert(alert_admin,
           f"🚨 Conta level {level} PAGA e NAO entregue: pedido "
           f"{order.get('order_id')}, cliente id "
           f"{order.get('telegram_id')}: "
           f"{motivos.get(last_code, 'erro ' + last_code)}. "
           "Entregue na mao ou devolva o Pix.")
    return None
