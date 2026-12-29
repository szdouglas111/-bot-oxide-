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


def known_divulgadores(referrals_data, orders):
    """IDs de todo mundo que já é divulgador, mesmo sem venda.

    Entra quem pegou o link no /indicacao (nome guardado), quem
    já escolheu desconto/dinheiro, quem já trouxe venda contada
    e quem teve o link usado por alguém (referred_by).
    """
    ids = set()
    for key in ("names", "reward_mode"):
        ids.update(str(k) for k in (referrals_data.get(key) or {}))
    ids.update(str(v) for v in
               (referrals_data.get("referred_by") or {}).values() if v)
    ids.update(str(s.get("referrer"))
               for s in collect_sales(referrals_data, orders)
               if s.get("referrer"))
    return ids


def summary_text(referrals_data, orders, plans, names=None, now=None):
    """Painel dos divulgadores (só do dono): /divulgadores.

    Topo: total a pagar na semana (só quem escolheu dinheiro).
    Meio: ranking de quem mais trouxe cliente novo nos últimos
    7 dias, com modo e quanto ganhou. Fim: quem ainda não
    escolheu e quem não trouxe venda no período, pra o Douglas
    saber quem cutucar. Venda contada aqui é só de cliente novo
    (regra 2026-12-29; venda antiga, de antes da regra, pode ter
    sido de cliente que já comprava).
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
    modes = referrals_data.get("reward_mode") or {}
    credits = referrals_data.get("credits") or {}

    def mode_of(referrer):
        mode = modes.get(str(referrer))
        return mode if mode in ("desconto", "dinheiro") else None

    def who(referrer):
        return names.get(str(referrer)) or f"ID {referrer}"

    def mode_label(referrer):
        mode = mode_of(referrer)
        if mode == "dinheiro":
            return "💰 dinheiro"
        if mode == "desconto":
            return "🎁 desconto"
        return "⚠️ ainda não escolheu"

    total_week = sum(b["commission"] for r, b in week_per.items()
                     if mode_of(r) == "dinheiro")
    other_week = sum(b["other"] for b in week_per.values())
    everyone = known_divulgadores(referrals_data, orders)

    lines = [
        f"💰 COMISSÃO DA SEMANA A PAGAR: {_brl(total_week)}",
        f"📣 Painel dos divulgadores — últimos 7 dias "
        f"({since_br} a {now_br})",
        "Só conta cliente novo, que nunca comprou na loja.",
        "Comissão: key de 1 dia = R$ 2,50 · 7 dias = R$ 8,00 · "
        "30 dias = R$ 12,00",
        "———",
    ]

    ranked = sorted(
        ((r, b) for r, b in week_per.items() if b["total"] > 0),
        key=lambda kv: (-kv[1]["total"], -kv[1]["commission"],
                        who(kv[0]).lower()))
    if ranked:
        lines.append("🏆 RANKING DA SEMANA (quem mais trouxe "
                     "cliente novo):")
        medals = {1: "🥇", 2: "🥈", 3: "🥉"}
        for i, (referrer, b) in enumerate(ranked, start=1):
            if i > 1:
                lines.append("")
            lines.append(f"{medals.get(i, '🏅')} {i}º {who(referrer)}"
                         f" — {mode_label(referrer)}")
            cliente = "cliente novo" if b["total"] == 1 \
                else "clientes novos"
            detail = _plan_detail(b)
            lines.append(f"   Trouxe {b['total']} {cliente}"
                         + (f": {detail}" if detail else ""))
            if mode_of(referrer) == "dinheiro":
                lines.append(f"   💵 A receber: "
                             f"{_brl(b['commission'])}")
            elif mode_of(referrer) == "desconto":
                available = int(credits.get(str(referrer), 0))
                lines.append(
                    f"   🎁 Descontos de R$ 10 disponíveis: "
                    f"{available} (entra automático na compra dele)")
            else:
                lines.append(
                    "   ⚠️ Sem escolha ainda: não entra no valor "
                    "a pagar até ele tocar em dinheiro no "
                    "/indicacao")
    else:
        lines.append("Ninguém trouxe cliente novo nesta semana.")
        lines.append(
            "A venda só conta quando um cliente novo entra pelo "
            "link pessoal do divulgador (o link que ele pega no "
            "/indicacao) e paga.")

    lines.append("———")
    lines.append(f"💰 Total da semana a pagar: {_brl(total_week)}")

    unchosen = sorted((r for r in everyone if mode_of(r) is None),
                      key=lambda r: who(r).lower())
    if unchosen:
        lines.append("")
        lines.append("⚠️ AINDA NÃO ESCOLHERAM desconto ou dinheiro:")
        for referrer in unchosen:
            lines.append(f"👤 {who(referrer)}")

    zero = sorted((r for r in everyone
                   if week_per.get(r, {}).get("total", 0) == 0),
                  key=lambda r: who(r).lower())
    if zero:
        lines.append("")
        lines.append("😴 SEM VENDA nos últimos 7 dias:")
        for referrer in zero:
            lines.append(f"👤 {who(referrer)} — "
                         f"{mode_label(referrer)}")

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
