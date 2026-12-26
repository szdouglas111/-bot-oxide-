"""Cliente da API de revendedor da Aqua Shop (aprovado 2026-12-25).

Base https://shop-api.aquamod.dev, Authorization: Bearer AQUA_API_KEY
(a chave fica so no Render, nunca em codigo/chat/log).
Endpoints (do shop_bot.py do fornecedor):
  /v1/me       -> {ok, balance, currency}
  /v1/products -> {ok, balance, currency, keys:[{days, price}]}
  POST /v1/orders {product:"key", days, lang:"pt", max_price}
  POST /v1/orders {product:"account", account_id, lang:"pt",
       max_price} -> order.account {gmail, password,
       login_minutes_left} (guia do fornecedor, print 2026-12-25)
       + header Idempotency-Key (mesma chave = nunca cobra 2x)
       -> {ok, order:{order_id, status, price, currency,
                      key:{code, customer_text}}}
  /v1/orders/{id}?lang=pt -> status do pedido (pending -> delivered)
Erros: price_changed (com price), insufficient_funds, not_for_sale,
unauthorized/forbidden e temporarios (network/internal_error/
rate_limited/http_5xx), que podem ser tentados de novo com a MESMA
Idempotency-Key sem cobranca dupla.
"""
import json
import os
import time
import urllib.error
import urllib.request

API_URL = "https://shop-api.aquamod.dev"
LANG = "pt"

# Plano do bot -> dias da key Aqua. "teste" e a primeira compra: a key
# manual dele sempre foi de 1 dia, entao mapeia para days=1 (a trava de
# primeira compra continua no bot.py, antes do Pix).
PLAN_DAYS = {"teste": 1, "24h": 1, "7d": 7, "15d": 15, "30d": 30}
# Custo do Douglas na Aqua (USDT, print 2026-12-25). Usado como
# max_price: se o custo subir, a compra NAO sai mais cara sozinha
# (price_changed -> fallback manual + alerta), nao come a margem.
PLAN_COST = {"teste": 0.75, "24h": 0.75, "7d": 3.56,
             "15d": 6.00, "30d": 10.50}

_TEMPORARY = ("network", "internal_error", "rate_limited")


class AquaError(Exception):
    def __init__(self, code, message="", price=None):
        super().__init__(f"{code}: {message}".strip())
        self.code = str(code or "unknown")
        self.message = str(message or "")
        self.price = price

    @property
    def temporary(self):
        return self.code in _TEMPORARY or self.code.startswith("http_5")


def api_key_configured() -> bool:
    return bool(os.environ.get("AQUA_API_KEY", "").strip())


def api_enabled() -> bool:
    """Ligada quando a chave esta no Render; emergencia: AQUA_API_ENABLED=0."""
    if os.environ.get("AQUA_API_ENABLED", "").strip() == "0":
        return False
    return api_key_configured()


def make_ref(order_id, plan_id=None) -> str:
    """Idempotency-Key estavel por pedido (retry = mesma compra)."""
    ref = f"bot-{order_id}"
    return f"{ref}-{plan_id}" if plan_id else ref


class AquaClient:
    def __init__(self, api_key=None, transport=None, sleep=time.sleep,
                 poll_interval_s=8, poll_timeout_s=120, retries=3,
                 request_timeout_s=15):
        self._api_key = (api_key if api_key is not None
                         else os.environ.get("AQUA_API_KEY", "")).strip()
        # transport(method, url, body, headers) -> dict JSON (testes).
        self._transport = transport or self._http
        self._sleep = sleep
        self.poll_interval_s = poll_interval_s
        self.poll_timeout_s = poll_timeout_s
        self.retries = max(1, int(retries))
        self.request_timeout_s = request_timeout_s

    # ---------------- transporte ----------------
    def _http(self, method, url, body, headers):
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            url, data=data, method=method,
            headers={"Content-Type": "application/json",
                     "User-Agent": "oultimooxide-bot/1.0", **headers})
        try:
            with urllib.request.urlopen(req, timeout=self.request_timeout_s) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                payload = json.loads(exc.read().decode("utf-8"))
            except Exception:
                payload = {}
            if isinstance(payload, dict) and payload.get("error"):
                return payload
            return {"ok": False, "error": f"http_{exc.code}",
                    "message": f"HTTP {exc.code}"}
        except Exception:
            return {"ok": False, "error": "network"}

    def _call(self, method, path, body=None, idempotency_key=None,
              retries=None):
        headers = {"Authorization": "Bearer " + self._api_key}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        last = None
        for attempt in range(retries or self.retries):
            try:
                result = self._transport(method, API_URL + path,
                                         body, headers)
            except Exception:
                result = {"ok": False, "error": "network"}
            if not isinstance(result, dict):
                result = {"ok": False, "error": "internal_error"}
            if result.get("ok"):
                return result
            last = AquaError(result.get("error"),
                             result.get("message"),
                             price=result.get("price"))
            if not last.temporary or attempt == (retries or self.retries) - 1:
                raise last
            self._sleep(2 * (attempt + 1))
        raise last  # pragma: no cover

    # ---------------- endpoints ----------------
    def me(self):
        return self._call("GET", "/v1/me", retries=1)

    def products(self):
        return self._call("GET", "/v1/products", retries=1)

    def order_status(self, order_id):
        result = self._call(
            "GET", f"/v1/orders/{order_id}?lang={LANG}")
        return result.get("order") or {}

    def order_key(self, days, max_price, idempotency_key):
        return self._place_order(
            {"product": "key", "days": int(days), "lang": LANG,
             "max_price": float(max_price)}, idempotency_key)

    def order_account(self, account_id, max_price, idempotency_key):
        """Compra 1 conta level (guia 2026-12-25: product:"account"
        + account_id da lista /v1/products, sempre max_price)."""
        return self._place_order(
            {"product": "account", "account_id": str(account_id),
             "lang": LANG, "max_price": float(max_price)},
            idempotency_key)

    def _place_order(self, body, idempotency_key):
        """POST /v1/orders; espera pending virar delivered.

        Retorna o dict do pedido. Levanta AquaError em erro claro
        (price_changed/sold_out/insufficient_funds/...) ou se
        continuar pending apos o timeout (code="pending": pode ja
        ter sido comprado; retry com a mesma Idempotency-Key nao
        cobra de novo).
        """
        result = self._call(
            "POST", "/v1/orders", body,
            idempotency_key=idempotency_key)
        order = result.get("order") or {}
        waited = 0
        while order.get("status") == "pending" and \
                waited < self.poll_timeout_s:
            self._sleep(self.poll_interval_s)
            waited += self.poll_interval_s
            try:
                fresh = self.order_status(order.get("order_id"))
            except AquaError:
                break
            if fresh:
                order = fresh
        if order.get("status") == "pending":
            raise AquaError(
                "pending",
                "pedido ainda pendente na Aqua; nao entreguei nada")
        return order
