"""Cliente da Reseller API do MultiPanel (etapa 2, 2026-12-25).

Docs: https://multipanel.site/reseller-api-docs
Base: https://multipanel.site/reseller-api?action=balance|products|order|order_status|orders

Regras de seguranca:
- A chave vem SOMENTE da variavel de ambiente MULTIPANEL_API_KEY
  (Render > Environment). Nunca no codigo, nunca no chat, nunca em log.
- Nenhum log inclui a chave nem as keys compradas.
- order() exige `ref` idempotente: repetir o mesmo ref NAO cobra de novo
  (docs), entao timeout/retry com o mesmo ref e seguro.
- pay padrao = "balance" (so saldo). "auto"/"debt" usam credito/divida
  e so devem ser ligados se Douglas decidir explicitamente.
"""
import json
import logging
import os
import re
import urllib.error
import urllib.parse
import urllib.request

log = logging.getLogger("multipanel_api")

BASE_URL = os.environ.get(
    "MULTIPANEL_API_BASE", "https://multipanel.site/reseller-api")
TIMEOUT_S = float(os.environ.get("MULTIPANEL_TIMEOUT_S", "20"))
# balance = so saldo (seguro). auto/debt = usa limite de credito.
PAY_MODE = os.environ.get("MULTIPANEL_PAY_MODE", "balance").strip().lower()


class MultiPanelError(Exception):
    """Erro da API ou de rede. `code` = codigo da API (ex.: insufficient_balance)."""

    def __init__(self, code, message="", http_status=None):
        super().__init__(f"{code}: {message}".strip())
        self.code = code
        self.message = message
        self.http_status = http_status


def api_key_configured() -> bool:
    return bool(os.environ.get("MULTIPANEL_API_KEY", "").strip())


# Mapa padrao plano_do_bot -> product_id do MultiPanel.
# IDs VERIFICADOS na resposta real da API (/multipanel do Douglas,
# 2026-12-25 20:31, saldo US$ 16.00): titulo/categoria/preco conferidos
# (Athena Android DAY/WEEK/MONTH US$ 1.50/5/10; Athena iOS DAY/WEEK/
# MONTH US$ 1.50/5/10; GBOX/ESIGN CERTIFICATE US$ 4.00).
# Ultima iOS: Douglas confirmou em 2026-12-27 que atualizou/funciona,
# liberou a venda e mandou print do /multipanel (14:25) com os IDs
# verificados #124 DAY / #125 WEEK / #126 MONTH (estoque 3/11/5).
# #250-252 sao ULTIMA FREE FIRE, nao mapear.
# Douglas aprovou ligar a venda automatica desses planos em
# 2026-12-25 20:32 ("Pode ser então"), sem precisar mexer no Render.
DEFAULT_PRODUCT_MAP = {
    "athenaandroid1": 260,
    "athenaandroid7": 261,
    "athenaandroid30": 262,
    "athena1": 253,
    "athena7": 254,
    "athena30": 255,
    "ultima1": 124,
    "ultima7": 125,
    "ultima30": 126,
    "certificado": 22,
    # Outros jogos confirmados funcionando 2026-12-25 (IDs dos prints
    # do /multipanel do Douglas; precos em config.OTHER_GAME_MODS).
    "tracexpubgios1": 170, "tracexpubgios7": 171, "tracexpubgios30": 172,
    "oasispubgios1": 16,
    "vnhaxpubgios1": 94, "vnhaxpubgios30": 96,
    "kingmodpubgandroid1": 28,
    "zolocheatspubgandroid1": 24, "zolocheatspubgandroid7": 25,
    "zolocheatspubgandroid30": 26,
    "obsidianpubgandroid1": 7, "obsidianpubgandroid30": 9,
    "tracexvalorantios1": 153, "tracexvalorantios7": 154,
    "tracexvalorantios30": 155,
    "tracexdeltaforceios1": 156, "tracexdeltaforceios7": 157,
    "tracexdeltaforceios30": 158,
    "tracexcounterflameios1": 195, "tracexcounterflameios7": 196,
    "tracexcodmios1": 210,
    # Jarvis Oxide Android Lite 1 dia (Douglas confirmou funcionando
    # 2026-12-25; duracao assumida 1 dia, custo US$ 1).
    "jarvisandroid1": 256,
    # Extensoes de mods ja funcionando (status Undetected conferido
    # 2026-12-28; IDs/custos dos prints de 25/12). Gate de estoque/
    # saldo protege: sem estoque nao gera Pix.
    "oasispubgios7": 17, "oasispubgios30": 18,
    "vnhaxpubgios7": 95,
    "kingmodpubgandroid7": 29, "kingmodpubgandroid30": 30,
    "obsidianpubgandroid7": 8,
    "tracexcounterflameios30": 197,
    "tracexcodmios7": 211, "tracexcodmios30": 212,
    # Liberados em atualizacao c/ aplicativo/guia (Douglas 2026-12-29;
    # IDs/custos dos prints de 25/12 na tabela privada). Gate de
    # estoque/saldo protege: sem estoque/saldo nao gera Pix.
    "athenarustios1": 257, "athenarustios7": 258, "athenarustios30": 259,
    "dripffandroid1": 98, "dripffandroid7": 99, "dripffandroid30": 100,
    "aimxballpoolandroid1": 51, "aimxballpoolandroid7": 52,
    "aimxballpoolandroid30": 53,
    # Tracex Oxide Kernel iOS (Douglas aprovou 2026-12-29 23:59;
    # IDs/custos/estoque do /multipanel dele 23:53: #264 US$0.99
    # estoque 9, #265 US$4.95 estoque 5, #266 US$9.90 estoque 9).
    # Gate de estoque/saldo protege: saldo US$9.50 nao cobre o mes.
    "tracexkerneloxideios1": 264, "tracexkerneloxideios7": 265,
    "tracexkerneloxideios30": 266,
    # Viento Oxide Android 1 dia (Douglas aprovou 2026-12-30; painel
    # escreve VIETO #230, US$2.97, estoque 1 nos prints de 29/12
    # 23:53). EM ATUALIZACAO e bloqueado no catalogo: o mapa fica
    # pronto, mas nenhum Pix e gerado enquanto updating=True.
    "vientoandroid1": 230,
    # Novos 2027-01-01 (Douglas: subir todos do painel; IDs/custos
    # dos prints /multipanel 2026-12-29 23:53). Funcionando
    # (Undetected 2026-12-30): King iOS, ContraHax Android, Ultima
    # Standoff2 iOS, Dolphin/Wizard/The Best. Bloqueados em
    # atualizacao: mapa pronto, mas updating=True nao gera Pix.
    "kingpubgios1": 19, "kingpubgios7": 20, "kingpubgios30": 21,
    "contrahaxpubgandroid1": 81, "contrahaxpubgandroid7": 82,
    "contrahaxpubgandroid30": 83,
    "ultimastandoff2ios1": 267, "ultimastandoff2ios7": 268,
    "ultimastandoff2ios30": 269,
    "dolphinpubgios1": 219, "dolphinpubgios7": 220,
    "dolphinpubgios30": 221,
    "wizardballpoolios1": 106, "wizardballpoolios7": 107,
    "wizardballpoolios30": 108,
    "thebestmlbbandroid1": 72, "thebestmlbbandroid7": 73,
    "thebestmlbbandroid30": 74,
    "thebestmlbbroot1": 75, "thebestmlbbroot7": 76,
    "thebestmlbbroot30": 77,
    "cry4meandroid1": 176, "cry4meandroid7": 177,
    "cry4meandroid30": 178,
    "magicandroid1": 189, "magicandroid7": 190, "magicandroid14": 191,
    "etacheatandroid1": 224, "etacheatandroid7": 225,
    "etacheatandroid30": 226,
    "sapphireios1": 204, "sapphireios7": 205, "sapphireios30": 206,
    "jarvisios1": 244, "jarvisios7": 245, "jarvisios30": 246,
    "aqoxideios1": 91, "aqoxideios7": 92, "aqoxideios30": 93,
    "dripwireffandroid1": 160, "dripwireffandroid7": 161,
    "ultimaffios1": 250, "ultimaffios7": 251, "ultimaffios30": 252,
    "gbdcodandroid1": 147, "gbdcodandroid7": 148,
    "gbdcodandroid30": 149,
    "cloudcodios1": 101, "cloudcodios7": 102, "cloudcodios30": 103,
    "contrahaxpubgios1": 167, "contrahaxpubgios7": 168,
    "contrahaxpubgios30": 169,
    "shieldpubgandroid1": 31, "shieldpubgandroid7": 32,
    "shieldpubgandroid30": 33,
    "sapphirecounterflameios1": 241, "sapphirecounterflameios7": 242,
    "sapphirecounterflameios30": 243,
    "tracexarenaios1": 234, "tracexarenaios7": 235,
    "tracexarenaios30": 236,
    "tracexwildriftios1": 231, "tracexwildriftios7": 232,
    "tracexwildriftios30": 233,
    "trynwildriftandroid1": 213, "trynwildriftandroid7": 214,
    "trynwildriftandroid30": 215,
    "trynwildriftios1": 216, "trynwildriftios7": 217,
    "trynwildriftios30": 218,
    "starios1": 227, "starios7": 228, "starios30": 229,
    "hkernelandroid1": 63, "hkernelandroid7": 64,
    "hkernelandroid30": 65,
    "kernelcheatandroid1": 66, "kernelcheatandroid7": 67,
    "kernelcheatandroid30": 68,
    "kernelcheatproandroid1": 69, "kernelcheatproandroid7": 70,
    "kernelcheatproandroid30": 71,
    # Jarvis Standoff 2 Android (Douglas aprovou 2027-01-01;
    # #263 DAY US$1.46 estoque 3, #270 WEEK US$4.85, #271 2WEEK
    # US$9.70). Gate estoque/saldo: sem estoque/saldo nao gera Pix.
    "jarvisstandoff2android1": 263, "jarvisstandoff2android7": 270,
    "jarvisstandoff2android15": 271,
}


def api_enabled() -> bool:
    """Liga/desliga geral da venda automatica.

    Ligado por padrao quando MULTIPANEL_API_KEY esta configurada
    (aprovado pelo Douglas em 2026-12-25). Interruptor de emergencia:
    MULTIPANEL_API_ENABLED=0 (ou false/nao/no/off) no Render desliga
    tudo e o bot volta ao estoque manual. Sem chave = desligado.
    """
    flag = os.environ.get("MULTIPANEL_API_ENABLED", "").strip().lower()
    if flag in ("0", "false", "nao", "não", "no", "off"):
        return False
    if flag in ("1", "true", "sim", "yes", "on"):
        return True
    return api_key_configured()


def product_map() -> dict:
    """Mapa plano_do_bot -> product_id: padrao verificado + ambiente.

    MULTIPANEL_PRODUCT_MAP='{"athenaandroid1": 123}' sobrescreve ou
    adiciona planos sobre o DEFAULT_PRODUCT_MAP. Valor 0 remove o
    plano do mapa (volta ao estoque manual). Plano fora do mapa =
    continua no estoque manual (/addkey), sem API.
    """
    out = dict(DEFAULT_PRODUCT_MAP)
    raw = os.environ.get("MULTIPANEL_PRODUCT_MAP", "").strip()
    if not raw:
        return out
    try:
        data = json.loads(raw)
    except ValueError:
        log.error("MULTIPANEL_PRODUCT_MAP invalido (nao e JSON); "
                  "usando so o mapa padrao")
        return out
    if isinstance(data, dict):
        for plan_id, pid in data.items():
            plan_id = str(plan_id).strip().lower()
            try:
                pid = int(pid)
            except (TypeError, ValueError):
                log.error("product_id invalido para plano %s", plan_id)
                continue
            if pid <= 0:
                out.pop(plan_id, None)
            else:
                out[plan_id] = pid
    return out


def make_ref(order_id) -> str:
    """Ref idempotente por pedido do bot (letras/numeros/_ . : -, max 64)."""
    ref = re.sub(r"[^A-Za-z0-9_.:-]", "-", f"bot-{order_id}")
    return ref[:64]


class MultiPanelClient:
    """transporte injetavel p/ testes mock: fn(method, url, headers, body_bytes)
    -> (http_status, dict_json). Padrao: urllib (sem dependencia nova)."""

    def __init__(self, api_key=None, transport=None, timeout=TIMEOUT_S):
        self._key = (api_key if api_key is not None
                     else os.environ.get("MULTIPANEL_API_KEY", "")).strip()
        self._transport = transport or self._urllib_transport
        self._timeout = timeout

    def _urllib_transport(self, method, url, headers, body):
        req = urllib.request.Request(url, data=body, headers=headers,
                                     method=method)
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, json.loads(exc.read().decode("utf-8"))
            except Exception:
                raise MultiPanelError("http_error", f"HTTP {exc.code}",
                                      exc.code)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            # Timeout de rede num order: repetir com o MESMO ref e seguro.
            raise MultiPanelError("network", str(exc))

    def _call(self, action, params=None, body=None):
        if not self._key:
            raise MultiPanelError(
                "not_configured",
                "MULTIPANEL_API_KEY nao configurada no ambiente")
        query = {"action": action}
        query.update(params or {})
        url = BASE_URL + "?" + urllib.parse.urlencode(query)
        headers = {"X-API-Key": self._key, "Accept": "application/json"}
        payload = None
        method = "GET"
        if body is not None:
            method = "POST"
            payload = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        status, data = self._transport(method, url, headers, payload)
        if not isinstance(data, dict):
            raise MultiPanelError("bad_response", "resposta nao-JSON", status)
        if not data.get("success"):
            err = data.get("error") or {}
            # Nunca logar headers/chave; so codigo + mensagem da API.
            log.warning("MultiPanel %s falhou: %s %s", action,
                        err.get("code"), err.get("message"))
            raise MultiPanelError(err.get("code", "unknown"),
                                  err.get("message", ""), status)
        return data

    def balance(self) -> dict:
        """{balance, debt, debt_limit, credit_available, currency: USD}"""
        return self._call("balance")

    def products(self) -> list:
        """Produtos com preco DO Douglas (USD) e estoque (null = manual)."""
        return self._call("products").get("products", [])

    def order(self, product_id, ref, quantity=1, pay=None) -> dict:
        """Compra key(s). Retorna o objeto order (com keys se delivered).

        status pode ser "pending" (stock order: sem estoque agora, keys
        chegam depois; consultar com order_status). Nesse caso NAO
        entregar nada ao cliente ainda.
        """
        if not (1 <= int(quantity) <= 50):
            raise MultiPanelError("bad_request", "quantity fora de 1-50")
        body = {"product_id": int(product_id), "quantity": int(quantity),
                "ref": make_ref(ref) if not str(ref).startswith("bot-")
                else str(ref)[:64],
                "pay": pay or PAY_MODE}
        data = self._call("order", body=body)
        return data.get("order", {})

    def order_status(self, order_id=None, ref=None) -> dict:
        params = {}
        if order_id is not None:
            params["order_id"] = order_id
        elif ref:
            params["ref"] = ref
        else:
            raise MultiPanelError("bad_request",
                                  "order_status precisa order_id ou ref")
        return self._call("order_status", params=params).get("order", {})

    def orders(self, limit=20) -> list:
        limit = max(1, min(100, int(limit)))
        return self._call("orders", params={"limit": limit}).get("orders", [])