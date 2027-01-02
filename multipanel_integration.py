"""Integracao MultiPanel <-> bot ARCANJO MOD (etapa 2, 2026-12-25).

Onde entra no codigo vivo (repo szdouglas111/-bot-oxide-):
- webhook.py deliver_key(order): DEPOIS do estoque manual do Douglas
  (prioridade dele, 2026-12-26: manual primeiro se cobre o pedido
  inteiro; so entao a API), so para planos mapeados, e SO depois do
  Pix aprovado (deliver_key ja so roda com pagamento approved).
- bot.py: com estoque manual 0, libera o Pix de plano mapeado somente
  se api_can_sell() confirmar estoque + saldo no MultiPanel (cache de
  60s de products/balance). Senao vale o bloqueio atual + alerta.
- bot.py /multipanel (admin, privado): saldo + produtos com
  product_id/preco/estoque, para descobrir os IDs reais sem chutar.
  Venda automatica LIGADA por padrao (aprovado 2026-12-25) para os
  planos do mapa padrao verificado em multipanel_api.py; emergencia:
  MULTIPANEL_API_ENABLED=0 no Render volta ao estoque manual.

Fluxo seguro:
1. Pix aprovado (webhook) -> deliver_key.
2. Plano mapeado + API ligada -> order(product_id, ref="bot-<order_id>").
   Mesmo ref em retry = mesma compra, sem cobranca dupla.
3. status delivered + keys -> entrega normal do bot (texto/instrucoes/
   comprovante iguais; key NUNCA vai para log nem comprovante).
4. status pending (stock order) ou erro (sem saldo, sem estoque, rede)
   -> NAO entrega de graca nem parcial: fluxo out_of_stock + alerta
   privado pro Douglas com o motivo (o manual ja foi tentado antes e
   nao cobria o pedido inteiro; parcial nao sai do estoque).
5. Plano nao mapeado (Aqua root teste/24h/7d/15d/30d, gmail, pacote de
   revendedor) -> estoque manual primeiro; Aqua root depois cai na
   API da Aqua se o manual nao cobrir.

Mapa plano -> produto (IDs descobertos via action=products, nunca chutados):
  athenaandroid1/7/30  (aa1/aa7/aa30)  Athena Android sem root
  athena1/7/30                         Athena iOS
  ultima1/7/30                         Ultima iOS (mapeado 2026-12-27)
  certificado                          Certificado GBOX/ESIGN
Cuidado ao mapear: conferir titulo/categoria/preco USD de cada produto
(Athena Android != Athena iOS; duracao 1/7/30 dias; certificado 30 dias).
"""
import concurrent.futures
import logging
import threading
import time

import multipanel_api

log = logging.getLogger("multipanel_integration")

# Planos candidatos a API. Aqua/gmail/revenda ficam fora de proposito.
from config import OTHER_GAME_PLAN_IDS

# Derivado do mapa padrao p/ nao repetir o bug do Jarvis (2026-12-26):
# jarvisandroid1 estava mapeado (#256) mas fora desta lista, entao
# api_can_sell/try_api_keys retornavam False/None e o Pix bloqueava
# como "estoque zerado" mesmo com saldo/estoque no MultiPanel.
API_PLAN_CANDIDATES = tuple(multipanel_api.DEFAULT_PRODUCT_MAP) + tuple(
    p for p in OTHER_GAME_PLAN_IDS
    if p not in multipanel_api.DEFAULT_PRODUCT_MAP)


def try_api_keys(order, client=None, alert_admin=None):
    """Tenta comprar a(s) key(s) do pedido ja PAGO na API.

    Retorna lista de keys, ou None se nao entregar.
    alert_admin(texto): callback opcional p/ avisar Douglas no privado.
    Nunca levanta excecao para o webhook: falha vira fallback + alerta.
    """
    plan_id = str(order.get("plan_id", "")).lower()
    if plan_id not in API_PLAN_CANDIDATES:
        return None
    if not multipanel_api.api_enabled():
        return None
    product_id = multipanel_api.product_map().get(plan_id)
    if not product_id:
        return None  # nao mapeado ainda: estoque manual, sem alerta
    qty = int(order.get("qty") or 1)
    ref = multipanel_api.make_ref(order["order_id"])
    client = client or _shared_client()
    try:
        result = client.order(product_id, ref=ref, quantity=qty)
    except multipanel_api.MultiPanelError as exc:
        log.warning("MultiPanel order falhou pedido %s plano %s: %s",
                    order.get("order_id"), plan_id, exc.code)
        if alert_admin:
            motivo = ("SALDO INSUFICIENTE no MultiPanel — deposite para "
                      "voltar a vender automatico"
                      if exc.code in ("insufficient_balance",
                                      "credit_limit", "debt_not_allowed")
                      else f"erro {exc.code}: {exc.message}")
            alert_admin(
                f"⚠️ MultiPanel nao entregou o pedido {order['order_id']} "
                f"(plano {plan_id}): {motivo}. O estoque manual nao "
                "cobria o pedido; entregue a key na mao.")
        return None
    keys = [k for k in (result.get("keys") or []) if k]
    if result.get("status") == "delivered" and len(keys) >= qty:
        # Nao logar as keys. So pedido/plano/total USD p/ conferencia.
        log.info("MultiPanel entregou pedido %s plano %s total US$ %s",
                 order.get("order_id"), plan_id, result.get("total"))
        return keys[:qty]
    # pending (stock order) ou keys faltando: nao entregar parcial/de graca.
    if alert_admin:
        alert_admin(
            f"⚠️ Pedido {order['order_id']} (plano {plan_id}) ficou "
            f"PENDENTE no MultiPanel (status {result.get('status')}, "
            f"faltam {result.get('pending')} key(s)). Nao entreguei nada "
            "ainda; confira depois com order_status ref "
            f"{ref} ou entregue manualmente.")
    return None


# ---------------- Pix com estoque manual 0 (cache curto) ----------------
# products+balance sao cacheados por 60s: cliente clicando nao vira
# enxurrada na API (limite 120 req/min). Erro tambem cacheia 15s.
_CACHE_TTL_S = 60
_CACHE_ERR_TTL_S = 15
_cache = {"at": 0.0, "client_id": None, "snapshot": None, "error": None}
_cache_lock = threading.Lock()


_default_client = None


def _shared_client():
    """Cliente padrao unico p/ o cache de 60s acertar (sem isso cada
    toque criava cliente novo e buscava do zero, tela carregando)."""
    global _default_client
    if _default_client is None:
        _default_client = multipanel_api.MultiPanelClient()
    return _default_client


def clear_cache():
    with _cache_lock:
        _cache.update(at=0.0, client_id=None, snapshot=None, error=None)


def _snapshot(client, now=None):
    """(balance_dict, products_list) com cache; levanta MultiPanelError."""
    now = time.time() if now is None else now
    with _cache_lock:
        fresh = (now - _cache["at"] < _CACHE_TTL_S
                 and _cache["client_id"] == id(client)
                 and _cache["snapshot"] is not None)
        err_fresh = (now - _cache["at"] < _CACHE_ERR_TTL_S
                     and _cache["client_id"] == id(client)
                     and _cache["error"] is not None)
        if fresh:
            return _cache["snapshot"]
        if err_fresh:
            raise _cache["error"]
    try:
        # Balance e products em PARALELO (2026-12-27): em sequencia eram
        # ate 20s+20s e o gate do bot desistia antes (bloqueio falso
        # do Athena 1d/30d mesmo com estoque e saldo).
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            fut_balance = pool.submit(client.balance)
            fut_products = pool.submit(client.products)
            snapshot = (fut_balance.result(), fut_products.result())
    except multipanel_api.MultiPanelError as exc:
        with _cache_lock:
            _cache.update(at=now, client_id=id(client),
                          snapshot=None, error=exc)
        raise
    with _cache_lock:
        _cache.update(at=now, client_id=id(client),
                      snapshot=snapshot, error=None)
    return snapshot


def api_can_sell_reason(plan_id, qty=1, client=None, now=None):
    """(pode_vender, motivo) — motivo exato p/ alerta privado do dono.

    True so se: API ligada + plano candidato mapeado + produto com
    estoque numerico >= qty + saldo cobre preco*qty. Qualquer duvida
    ou erro = False com o motivo (estoque zero, saldo insuficiente
    com valores, produto ausente, erro/timeout da API), p/ o Douglas
    nao ficar cego como no bloqueio do Athena em 26-27/12/2026.
    Nunca inclui chave nem key no motivo.
    """
    plan_id = str(plan_id or "").lower()
    if plan_id not in API_PLAN_CANDIDATES:
        return False, f"plano {plan_id} nao e candidato MultiPanel"
    if not multipanel_api.api_enabled():
        return False, "API MultiPanel desligada/sem chave no Render"
    product_id = multipanel_api.product_map().get(plan_id)
    if not product_id:
        return False, f"plano {plan_id} sem produto mapeado na MultiPanel"
    client = client or _shared_client()
    try:
        balance_data, products = _snapshot(client, now=now)
    except multipanel_api.MultiPanelError as exc:
        log.warning("MultiPanel api_can_sell %s: %s", plan_id, exc.code)
        return False, (f"erro/timeout da API MultiPanel "
                       f"({exc.code}: {exc.message})")
    product = next((p for p in products
                    if int(p.get("id") or 0) == int(product_id)), None)
    if not product:
        return False, f"produto #{product_id} ausente na lista MultiPanel"
    if product.get("in_stock") is False:
        return False, f"#{product_id} marcado sem estoque (in_stock=false)"
    stock = product.get("stock")
    if not isinstance(stock, (int, float)) or isinstance(stock, bool):
        return False, (f"#{product_id} estoque sem numero "
                       f"({stock!r}); nao libera Pix")
    if stock < qty:
        return False, f"#{product_id} estoque {stock:g} < {qty} pedido(s)"
    try:
        price = float(product.get("price"))
        balance = float(balance_data.get("balance"))
    except (TypeError, ValueError):
        return False, f"#{product_id} preco/saldo ilegivel na API"
    if balance < price * qty:
        return False, (f"saldo MultiPanel US$ {balance:.2f} < "
                       f"US$ {price * qty:.2f} (#{product_id})")
    return True, (f"ok: #{product_id} estoque {stock:g}, "
                  f"saldo US$ {balance:.2f}")


def api_can_sell(plan_id, qty=1, client=None, now=None) -> bool:
    """Wrapper booleano de api_can_sell_reason (compatibilidade)."""
    return api_can_sell_reason(plan_id, qty=qty, client=client,
                               now=now)[0]


# ---------------- /multipanel (admin): saldo + product_ids ----------------
_RELEVANT_WORDS = ("ATHENA", "ULTIMA", "CERTIF", "GBOX", "ESIGN")


def _product_line(product, highlight=False):
    stock = product.get("stock")
    stock_txt = ("manual/sem numero" if stock is None else str(stock))
    try:
        price_txt = f"US$ {float(product.get('price')):.2f}"
    except (TypeError, ValueError):
        price_txt = f"US$ {product.get('price')}"
    mark = "⭐ " if highlight else ""
    return (f"{mark}#{product.get('id')} {product.get('title')} | "
            f"{product.get('category')} | {price_txt} | "
            f"estoque {stock_txt}")


def format_report(balance_data, products, chunk_limit=3400):
    """Relatorio do /multipanel em pedacos <= chunk_limit (Telegram).
    Relevantes (Athena/Ultima/certificado) primeiro, com ⭐.
    Nunca inclui a chave da API."""
    mapped = multipanel_api.product_map()
    lines = [
        "🌐 MULTIPANEL (revendedor)",
        f"💵 Saldo: US$ {float(balance_data.get('balance') or 0):.2f} "
        f"({balance_data.get('currency', 'USD')}) · "
        f"divida US$ {float(balance_data.get('debt') or 0):.2f}",
        "🤖 Venda automatica: "
        + ("LIGADA" if multipanel_api.api_enabled() else "DESLIGADA")
        + " · planos mapeados: "
        + (", ".join(sorted(mapped)) if mapped else "nenhum ainda"),
        "",
        "⭐ Mapeados / Athena / Ultima / certificado (confira titulo, "
        "plataforma e dias antes de mapear):",
    ]
    relevant, others = [], []
    for product in products or []:
        haystack = (f"{product.get('title', '')} "
                    f"{product.get('category', '')}").upper()
        if (any(word in haystack for word in _RELEVANT_WORDS)
                or product.get("id") in set(mapped.values())):
            relevant.append(product)
        else:
            others.append(product)
    lines += [_product_line(p, highlight=True) for p in relevant] or \
        ["(nenhum produto Athena/Ultima/certificado na lista)"]
    if others:
        lines += ["", f"📦 Outros produtos ({len(others)}):"]
        lines += [_product_line(p) for p in others]
    chunks, current = [], ""
    for line in lines:
        if current and len(current) + len(line) + 1 > chunk_limit:
            chunks.append(current)
            current = line
        else:
            current = f"{current}\n{line}" if current else line
    if current:
        chunks.append(current)
    return chunks


def fetch_balance(client=None):
    """Saldo ao vivo do MultiPanel -> float US$. Levanta MultiPanelError."""
    client = client or _shared_client()
    return float(client.balance().get("balance"))


def fetch_report(client=None):
    """Saldo + produtos frescos (sem cache) -> pedacos de texto.
    Levanta MultiPanelError com codigo/mensagem (sem a chave)."""
    client = client or _shared_client()
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        fut_balance = pool.submit(client.balance)
        fut_products = pool.submit(client.products)
        return format_report(fut_balance.result(), fut_products.result())
