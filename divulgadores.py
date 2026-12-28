"""Resumo dos divulgadores (comando /divulgadores, só do dono).

Douglas paga comissão semanal pra quem divulga a loja e traz cliente
pelo link pessoal do /indicacao:
  key de 1 dia  -> R$ 2,50
  key de 7 dias -> R$ 8,00
  key de 30 dias -> R$ 12,00

Este módulo só monta o texto do resumo a partir dos dados que já
existem (referrals.json + orders.json). Não muda preço, botão nem o
desconto de indicação (2 compradores indicados = R$ 10 off).

Fonte das vendas, nesta ordem:
1. data["sales"] do referrals.json — registro novo (plano + data)
   gravado a cada compra indicada contada;
2. pedidos antigos de data["counted_orders"] cruzados com o
   orders.json (plano e data vêm do pedido), pra venda passada
   também entrar no resumo.
"""
from datetime import datetime, timedelta, timezone

# Comissão por duração da key (combinado com Douglas 2026-12-28).
COMMISSION = {1: 2.50, 7: 8.00, 30: 12.00}

BR_TZ = timezone(timedelta(hours=-3))  # America/Sao_Paulo


def plan_days(plan_id, plans):
    """Duração em dias do plano, ou None se não for key com comissão.

    Usa a duração cadastrada em config.PLANS ("24h", "1 dia",
    "7 dias", "15 dias", "30 dias"...). Teste, 15 dias, Gmail,
    certificado e conta level não têm comissão combinada: voltam
    None e aparecem separados no resumo, sem valor inventado.
    """
    if not plan_id:
        return None
    if plan_id == "teste":
        return None
    duration = str((plans.get(plan_id) or {}).get("duration", "")).strip()
    if duration in ("24h", "1 dia"):
        return 1
    if duration == "7 dias":
        return 7
    if duration == "30 dias":
        return 30
    return None


def _parse_dt(value):
    try:
        dt = datetime.fromisoformat(value or "")
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def collect_sales(referrals_data, orders):
    """Lista de vendas indicadas: dicts com referrer, plan_id, at.

    `orders` é a lista de pedidos (orders_store.list_all_orders()).
    Pedido de revendedor não conta (o webhook já não conta, e aqui
    a gente ignora de novo por segurança).
    """
    orders_by_id = {o.get("order_id"): o for o in orders or []}
    referred_by = referrals_data.get("referred_by") or {}
    sales = []
    seen = set()

    for entry in referrals_data.get("sales") or []:
        order_id = entry.get("order_id")
        if not order_id or order_id in seen:
            continue
        seen.add(order_id)
        sales.append({
            "order_id": order_id,
            "referrer": entry.get("referrer"),
            "plan_id": entry.get("plan_id"),
            "at": _parse_dt(entry.get("at")),
        })

    for order_id in referrals_data.get("counted_orders") or []:
        if order_id in seen:
            continue
        seen.add(order_id)
        order = orders_by_id.get(order_id) or {}
        if order.get("reseller"):
            continue
        referrer = referred_by.get(str(order.get("telegram_id")))
        sales.append({
            "order_id": order_id,
            "referrer": referrer,
            "plan_id": order.get("plan_id"),
            "at": _parse_dt(order.get("delivered_at")
                            or order.get("created_at")),
        })
    return sales


def _brl(value):
    return f"R$ {value:.2f}".replace(".", ",")


def _tally(sales, plans):
    """{referrer: {days: qtd, 'other': qtd, 'commission': valor}}"""
    per = {}
    for sale in sales:
        referrer = sale.get("referrer")
        if not referrer:
            continue
        bucket = per.setdefault(
            str(referrer), {1: 0, 7: 0, 30: 0, "other": 0,
                            "commission": 0.0, "total": 0})
        bucket["total"] += 1
        days = plan_days(sale.get("plan_id"), plans)
        if days in COMMISSION:
            bucket[days] += 1
            bucket["commission"] += COMMISSION[days]
        else:
            bucket["other"] += 1
    return per


def summary_text(referrals_data, orders, plans, names=None, now=None):
    """Texto do /divulgadores. `names`: {id_str: 'Nome @usuario'}."""
    names = names or {}
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=7)
    sales = collect_sales(referrals_data, orders)

    week = [s for s in sales if s["at"] and s["at"] >= since]
    undated = [s for s in sales if not s["at"]]
    week_per = _tally(week, plans)
    all_per = _tally(sales, plans)

    since_br = since.astimezone(BR_TZ).strftime("%d/%m")
    now_br = now.astimezone(BR_TZ).strftime("%d/%m")
    lines = [
        "📣 DIVULGADORES — COMISSÃO DA SEMANA",
        f"Período: últimos 7 dias ({since_br} a {now_br})",
        "Comissão: 1 dia R$ 2,50 · 7 dias R$ 8,00 · 30 dias R$ 12,00",
        "Só conta venda paga de cliente que entrou pelo link "
        "pessoal do /indicacao do divulgador.",
        "———",
    ]
    if not week_per:
        lines.append("Nenhuma venda indicada paga nos últimos 7 dias.")
    else:
        total_week = 0.0
        ranked = sorted(week_per.items(),
                        key=lambda kv: (-kv[1]["commission"],
                                        -kv[1]["total"]))
        for referrer, b in ranked:
            total_week += b["commission"]
            who = names.get(referrer) or f"ID {referrer}"
            lines.append(f"👤 {who} (ID {referrer})")
            lines.append(
                f"   Vendas pagas: {b['total']} "
                f"(1d: {b[1]} · 7d: {b[7]} · 30d: {b[30]})")
            if b["other"]:
                lines.append(
                    f"   Outras compras sem comissão combinada "
                    f"(teste/15d/Gmail/certificado/conta): {b['other']}")
            lines.append(f"   💵 Comissão a pagar: {_brl(b['commission'])}")
        lines.append("———")
        lines.append(f"💰 TOTAL DA SEMANA: {_brl(total_week)}")

    if all_per:
        total_all = sum(b["commission"] for b in all_per.values())
        total_sales = sum(b["total"] for b in all_per.values())
        lines.append("")
        lines.append(
            f"📚 Desde o começo: {total_sales} venda(s) indicada(s) "
            f"paga(s), comissão acumulada {_brl(total_all)} "
            f"({len(all_per)} divulgador(es)).")
    if undated:
        lines.append(
            f"⚠️ {len(undated)} venda(s) antiga(s) sem data no "
            "registro entraram só no total desde o começo, não na "
            "semana.")
    lines.append("")
    lines.append(
        "Pra não pagar duas vezes a mesma venda, paga sempre no "
        "mesmo dia da semana e confere por este resumo.")
    return "\n".join(lines)
