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


def display_name(first_name=None, last_name=None, username=None):
    """Nome reconhecível do divulgador: 'Nome Sobrenome @usuario'.

    Sem nome nem @usuario, volta '' e a tela mostra só o ID.
    """
    parts = [str(p).strip() for p in (first_name, last_name)
             if p and str(p).strip()]
    label = " ".join(parts)
    if username and str(username).strip():
        label = (label + f" @{str(username).strip().lstrip('@')}").strip()
    return label


def _plan_detail(bucket):
    """'2 de 1 dia, 1 de 7 dias' — só plano acima de zero."""
    labels = {1: "de 1 dia", 7: "de 7 dias", 30: "de 30 dias"}
    return ", ".join(f"{bucket[d]} {labels[d]}"
                     for d in (1, 7, 30) if bucket[d])


def summary_text(referrals_data, orders, plans, names=None, now=None):
    """Texto do /divulgadores. `names`: {id_str: 'Nome @usuario'}.

    Mesmo padrão do /resumo novo: o valor a pagar em destaque na
    primeira linha, um bloco curto por divulgador, sem código
    interno e sem zero à toa.
    """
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
    # Escolha de cada divulgador no /indicacao: só quem escolheu
    # dinheiro entra no valor a pagar. Desconto ganha automático
    # no bot; quem não escolheu fica separado até escolher.
    modes = referrals_data.get("reward_mode") or {}

    def mode_of(referrer):
        mode = modes.get(str(referrer))
        return mode if mode in ("desconto", "dinheiro") else None

    total_week = sum(b["commission"] for r, b in week_per.items()
                     if mode_of(r) == "dinheiro")
    other_week = sum(b["other"] for b in week_per.values())

    lines = [
        f"💰 COMISSÃO DA SEMANA: {_brl(total_week)}",
        f"📣 Divulgadores — últimos 7 dias ({since_br} a {now_br})",
        "Comissão: key de 1 dia = R$ 2,50 · 7 dias = R$ 8,00 · "
        "30 dias = R$ 12,00",
        "———",
    ]
    if not week_per:
        lines.append("Ninguém trouxe venda paga nesta semana.")
        lines.append(
            "A venda só conta quando o cliente entra pelo link "
            "pessoal do divulgador (o link que ele pega no "
            "/indicacao) e paga.")
    else:
        ranked = sorted(week_per.items(),
                        key=lambda kv: (-kv[1]["commission"],
                                        -kv[1]["total"]))
        money = [(r, b) for r, b in ranked if mode_of(r) == "dinheiro"]
        others = [(r, b) for r, b in ranked if mode_of(r) != "dinheiro"]
        if money:
            lines.append("💰 ESCOLHERAM DINHEIRO (pagar):")
            for i, (referrer, b) in enumerate(money):
                if i:
                    lines.append("")
                who = names.get(referrer) or f"ID {referrer}"
                lines.append(f"👤 {who} — 💰 dinheiro")
                lines.append(f"💵 A receber: {_brl(b['commission'])}")
                paid = b[1] + b[7] + b[30]
                if paid:
                    venda = "venda paga" if paid == 1 else "vendas pagas"
                    lines.append(
                        f"   Trouxe {paid} {venda}: {_plan_detail(b)}")
                else:
                    lines.append(
                        "   Nenhuma venda que dá comissão nesta semana")
        else:
            lines.append("Ninguém que escolheu dinheiro trouxe "
                         "venda paga nesta semana.")
        if others:
            lines.append("")
            lines.append("🎁 DESCONTO / AINDA NÃO ESCOLHEU "
                         "(não pagar — desconto é automático):")
            for referrer, b in others:
                who = names.get(referrer) or f"ID {referrer}"
                label = ("🎁 desconto" if mode_of(referrer) == "desconto"
                         else "⚠️ ainda não escolheu")
                paid = b[1] + b[7] + b[30]
                venda = "venda paga" if paid == 1 else "vendas pagas"
                detail = f": {_plan_detail(b)}" if paid else ""
                lines.append(
                    f"👤 {who} — {label} · trouxe {paid} {venda}{detail}")
        lines.append("———")
        lines.append(f"💰 Total da semana a pagar: {_brl(total_week)}")

    if all_per:
        total_all = sum(b["commission"] for r, b in all_per.items()
                        if mode_of(r) == "dinheiro")
        total_sales = sum(b["total"] for b in all_per.values())
        lines.append("")
        lines.append(
            f"📚 Desde o começo (só quem é dinheiro): "
            f"{_brl(total_all)} de comissão "
            f"({total_sales} vendas pagas trazidas pelos "
            "divulgadores)")
    if other_week:
        compra = "compra" if other_week == 1 else "compras"
        lines.append(
            f"Sem comissão combinada: {other_week} {compra} "
            "(teste, 15 dias, Gmail, certificado ou conta) — "
            "não entra no valor acima.")
    if undated:
        lines.append(
            f"⚠️ {len(undated)} venda(s) antiga(s) sem data "
            "entraram só no acumulado, não nesta semana.")
    lines.append("")
    lines.append(
        "📌 Paga sempre no mesmo dia da semana, pra não pagar "
        "a mesma venda duas vezes.")
    return "\n".join(lines)
