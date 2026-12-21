"""Integração com o Mercado Pago — Pix.

Cria um pagamento Pix e consulta o status de um pagamento.
Nenhum token fica aqui: o access token vem de MERCADO_PAGO_ACCESS_TOKEN.
"""
import uuid
from datetime import datetime, timedelta, timezone

import requests

from config import MERCADO_PAGO_ACCESS_TOKEN, MP_WEBHOOK_URL

MP_API = "https://api.mercadopago.com"


def _headers() -> dict:
    return {
        "Authorization": f"Bearer {MERCADO_PAGO_ACCESS_TOKEN}",
        "Content-Type": "application/json",
        # O Mercado Pago exige esta chave para criar pagamentos;
        # sem ela a API recusa com HTTP 400.
        "X-Idempotency-Key": str(uuid.uuid4()),
    }


def create_pix_payment(order_id: str, amount: float, description: str,
                       payer_email: str = "cliente@oultimooxide.com.br") -> dict:
    """Cria um pagamento Pix no Mercado Pago.

    Retorna o JSON do pagamento, que inclui:
      - id: id do pagamento no Mercado Pago
      - point_of_interaction.transaction_data.qr_code: Pix copia e cola
      - point_of_interaction.transaction_data.qr_code_base64: QR code (imagem)
    Levanta requests.HTTPError se a API recusar (ex.: token inválido).
    """
    # Pix vale 1 hora (o padrao do Mercado Pago e 24h: cliente que
    # gera e nao paga fica pendente ate o dia seguinte, com preco e
    # estoque ja podendo ter mudado). Minimo aceito: 30 minutos.
    expira = (datetime.now(timezone(timedelta(hours=-3)))
              + timedelta(hours=1))
    payload = {
        "date_of_expiration": expira.isoformat(timespec="milliseconds"),
        "transaction_amount": round(float(amount), 2),
        "description": description,
        "payment_method_id": "pix",
        "external_reference": order_id,
        "payer": {"email": payer_email},
    }
    if MP_WEBHOOK_URL:
        payload["notification_url"] = MP_WEBHOOK_URL

    resp = requests.post(f"{MP_API}/v1/payments", json=payload,
                         headers=_headers(), timeout=30)
    resp.raise_for_status()
    return resp.json()


def get_payment(mp_payment_id: int) -> dict:
    """Consulta um pagamento pelo id. Retorna o JSON do Mercado Pago."""
    resp = requests.get(f"{MP_API}/v1/payments/{mp_payment_id}",
                        headers=_headers(), timeout=30)
    resp.raise_for_status()
    return resp.json()


def extract_pix_data(payment: dict) -> tuple[str | None, str | None]:
    """Extrai (copia_e_cola, qr_code_base64) de um pagamento Pix."""
    data = payment.get("point_of_interaction", {}).get("transaction_data", {})
    return data.get("qr_code"), data.get("qr_code_base64")
