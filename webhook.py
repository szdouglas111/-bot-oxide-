"""Webhook do Mercado Pago (Flask).

O Mercado Pago chama POST /webhook/mercadopago quando o status de
um pagamento muda. Aqui confirmamos o pagamento na API do Mercado
Pago e, se aprovado, entregamos a key automaticamente no Telegram.

Rodar: python webhook.py
Depois, configure MP_WEBHOOK_URL com a URL pública deste servidor,
ex.: https://seu-servidor.com/webhook/mercadopago

ATENÇÃO: este servidor precisa estar acessível na internet pública
para o Mercado Pago conseguir chamar. Em produção, use HTTPS e um
servidor sempre ligado (VPS, Render, Railway etc.) — não basta
rodar no celular ou no computador de casa sem expor a porta.
"""
import json
import logging
import os
import threading
import time
from datetime import datetime, timezone

import requests
from flask import Flask, jsonify, request

import aqua_api
import aqua_integration
import delivery_files
import keys_store
import multipanel_api
import multipanel_integration
import orders_store
import receipt_image
import receipts
import referrals
import reseller_applications
import resellers
from config import (ADMIN_TELEGRAM_ID, PLANS, RESELLER_PACKAGE_LABEL,
                    RESELLER_PACKAGE_PLAN_ID, RESELLER_PACKAGE_PLANS,
                    TELEGRAM_BOT_TOKEN, WEBHOOK_HOST, WEBHOOK_PORT)
from payments import get_payment

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("webhook")

app = Flask(__name__)


def _api_mapped(plan_id) -> bool:
    """Plano vendido automatico via API (MultiPanel ou Aqua) com a
    venda automatica ligada: estoque manual 0 e o normal, entao nao
    dispara alerta de estoque baixo (bug Jarvis 2026-12-26 00:27).
    Ultima esta nos candidatos mas sem mapa -> continua alertando."""
    plan_id = str(plan_id or "").lower()
    try:
        if (plan_id in aqua_integration.AQUA_PLANS
                and aqua_api.api_enabled()):
            return True
    except Exception:
        pass
    try:
        if (multipanel_api.api_enabled()
                and multipanel_api.product_map().get(plan_id)):
            return True
    except Exception:
        pass
    return False


def send_telegram_message(chat_id: int, text: str) -> None:
    """Envia uma mensagem via API do Telegram (sem o bot em polling)."""
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    resp = requests.post(url, json={"chat_id": chat_id, "text": text,
                                    "parse_mode": "Markdown"}, timeout=30)
    resp.raise_for_status()


def send_delivery_files(chat_id: int) -> None:
    """Envia apps + vídeo de instalação salvos pelo admin (file_id)."""
    data = delivery_files.load()
    slots = delivery_files.configured_slots()
    if not slots:
        return
    send_telegram_message(
        chat_id,
        "📦 Agora baixe os aplicativos e veja o vídeo de instalação:")
    for slot in slots:
        entry = data[slot]
        method = "sendVideo" if entry.get("kind") == "video" else "sendDocument"
        field = "video" if entry.get("kind") == "video" else "document"
        try:
            resp = requests.post(
                f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/{method}",
                json={"chat_id": chat_id, field: entry["file_id"],
                      "caption": delivery_files.LABELS[slot]},
                timeout=60)
            resp.raise_for_status()
        except requests.HTTPError:
            log.exception("Falha ao enviar arquivo de entrega %s", slot)


TRACEX_KERNEL_PLANS = {
    "tracexkerneloxideios1", "tracexkerneloxideios7",
    "tracexkerneloxideios30",
}


def send_tracex_kernel_app(chat_id: int) -> None:
    """Entrega o aplicativo do Tracex Kernel junto da key (pedido do
    Douglas 2026-12-31, para nao precisar refazer tutorial).

    Se o Douglas salvou o IPA non-jailbreak no bot (enviando o
    arquivo no privado), o bot reenvia o proprio arquivo pelo
    file_id. Sem arquivo salvo, manda o canal de arquivos do
    fornecedor indicando exatamente qual arquivo baixar. Nunca
    promete funcionamento para todo cliente nem ausencia de ban.
    """
    steps = (
        "🍎 Como instalar o Tracex Kernel:\n"
        "1. Tenha o certificado GBOX/ESIGN instalado (vendido "
        "separado na seção 🍎 iPhone do bot).\n"
        "2. Salve o arquivo do aplicativo no eSign.\n"
        "3. No eSign, assine o aplicativo com o seu certificado "
        "e instale.\n"
        "4. Abra o aplicativo instalado e insira a key que "
        "acabou de receber. O tempo da key conta da primeira "
        "ativação no aplicativo.\n"
        "⚠️ Nenhum mod é 100% seguro: não garantimos que não dá ban.")
    data = delivery_files.load()
    entry = data.get(delivery_files.TRACEX_SLOT, {})
    if entry.get("file_id"):
        send_telegram_message(
            chat_id,
            "📦 Aqui está o aplicativo do Tracex Kernel "
            "(non-jailbreak, iOS 14 até 27.2.1):")
        resp = requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendDocument",
            json={"chat_id": chat_id, "document": entry["file_id"],
                  "caption": delivery_files.LABELS[
                      delivery_files.TRACEX_SLOT]},
            timeout=60)
        resp.raise_for_status()
    else:
        # Sem IPA salvo no bot: canal de arquivos do fornecedor, com a
        # identificacao exata do arquivo certo (o .tipa e so jailbreak).
        # Underscores escapados para nao quebrar o Markdown.
        send_telegram_message(
            chat_id,
            "📦 Aplicativo do Tracex Kernel: baixe no canal de "
            "arquivos https://t.me/multipanelfiles\n"
            "✅ Baixe o arquivo IPA escrito \"Non-Jailbreak "
            "(iOS 14 ~ iOS 27.2.1)\" (11,2 MB).\n"
            "🚫 NÃO baixe o OXIDE\\_KERNEL\\_1.0.0\\_1798738708.tipa: "
            "esse é só para aparelho com jailbreak.")
    # Video de instalacao do Tracex (pedido do Douglas 2026-12-31):
    # vai depois do aplicativo e antes dos passos, se estiver salvo
    # (admin salva enviando o video no privado com legenda
    # "tracex video"). Falha aqui nao desfaz a key nem o aplicativo:
    # avisa o Douglas e os passos seguem.
    video = data.get(delivery_files.TRACEX_VIDEO_SLOT, {})
    if video.get("file_id"):
        try:
            resp = requests.post(
                f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendVideo",
                json={"chat_id": chat_id, "video": video["file_id"],
                      "caption": "🎬 Vídeo de instalação do Tracex Kernel"},
                timeout=60)
            resp.raise_for_status()
        except Exception:
            log.exception("Falha ao enviar video Tracex p/ %s", chat_id)
            if ADMIN_TELEGRAM_ID:
                try:
                    send_telegram_message(
                        int(ADMIN_TELEGRAM_ID),
                        "⚠️ Key e aplicativo Tracex entregues, mas o "
                        f"vídeo de instalação não saiu sozinho. Cliente "
                        f"id {chat_id}. Mande o vídeo manualmente.")
                except Exception:
                    log.exception("Falha avisar admin video Tracex")
    send_telegram_message(chat_id, steps)


def deliver_reseller_package(order: dict) -> None:
    """Entrega o pacote de entrada (1 key de cada plano) e libera o
    revendedor. Tudo ou nada: sem as 4 keys, nada sai e ninguém é
    liberado; o admin é avisado para entregar/liberar manualmente."""
    chosen = keys_store.pop_package_entries(
        order["order_id"], order["telegram_id"], RESELLER_PACKAGE_PLANS)
    if not chosen:
        # Aqua API: compra so os planos sem estoque manual (saldo da
        # carteira Aqua), depois retira os manuais. Tudo ou nada.
        def _alert_pkg(texto):
            if ADMIN_TELEGRAM_ID:
                try:
                    send_telegram_message(int(ADMIN_TELEGRAM_ID), texto)
                except Exception:
                    log.exception("Falha avisar admin pacote Aqua")
        missing = [p for p in RESELLER_PACKAGE_PLANS
                   if keys_store.count_available(p) < 1]
        bought = aqua_integration.try_api_package(
            order, missing, alert_admin=_alert_pkg) if missing else None
        if bought:
            chosen = []
            for plan_id in RESELLER_PACKAGE_PLANS:
                if plan_id in bought:
                    code, _txt = bought[plan_id]
                    chosen.append((plan_id, code, None, None))
                else:
                    entry = keys_store.pop_key_entry(
                        order["order_id"], order["telegram_id"], plan_id)
                    if not entry:
                        chosen = None
                        break
                    chosen.append((plan_id, entry[0], entry[1], entry[2]))
            if not chosen:
                _alert_pkg(
                    f"⚠️ Pacote {order['order_id']}: comprei keys na "
                    "Aqua mas o estoque manual sumiu no meio. Confira "
                    "antes de entregar na mao para nao comprar de novo.")
    if not chosen:
        orders_store.update_order(order["order_id"], status="out_of_stock")
        send_telegram_message(
            order["telegram_id"],
            "⚠️ Pagamento confirmado, mas faltou key em estoque para "
            "montar seu pacote de entrada. O suporte vai te enviar "
            f"as keys e liberar sua área de revendedor. Pedido: {order['order_id']}")
        if ADMIN_TELEGRAM_ID:
            try:
                send_telegram_message(
                    int(ADMIN_TELEGRAM_ID),
                    f"🚨 Pacote de entrada pago SEM estoque completo! "
                    f"Pedido {order['order_id']}, candidato id "
                    f"{order['telegram_id']}. Entregue 1 key de cada "
                    "plano (24h, 7d, 15d, 30d) manualmente e libere "
                    f"com /revendedor_add {order['telegram_id']}.")
            except requests.HTTPError:
                log.exception("Falha avisar admin pacote sem estoque")
        log.warning("Pacote pago sem estoque: %s", order["order_id"])
        return
    bonuses = [(b, v) for _p, _k, b, v in chosen if b]
    update_fields = {
        "status": "delivered",
        "key": "\n".join(k for _p, k, _b, _v in chosen),
        "delivered_at": datetime.now(timezone.utc).isoformat(),
    }
    if bonuses:
        update_fields["bonus_gmail"] = "\n".join(b for b, _v in bonuses)
    orders_store.update_order(order["order_id"], **update_fields)
    # Libera o revendedor e conta a compra para a regra dos 7 dias.
    resellers.add_reseller(order["telegram_id"])
    resellers.record_purchase(order["telegram_id"])
    reseller_applications.mark_package_paid(order["telegram_id"])
    lines = [f"✅ Pagamento confirmado! Pedido {order['order_id']}",
             f"{RESELLER_PACKAGE_LABEL}:", ""]
    for plan_id, key, _bonus, _validity in chosen:
        dur = "1 dia" if plan_id == "24h" else PLANS[plan_id]["duration"]
        lines.append(f"Key de {dur}:")
        lines.append(chr(96) + key + chr(96))
    if bonuses:
        lines += ["", "🎁 Gmail bônus (Email|Senha):"]
        for bonus, validity in bonuses:
            lines.append(chr(96) + bonus.replace(chr(96), "") + chr(96))
            lines.append(
                f"⏰ Atenção: esse Gmail é temporário, dura {validity}. Use logo."
                if validity else
                "⏰ Atenção: esse Gmail é temporário (geralmente 24-48 horas). Use logo.")
    lines += ["",
              "🎉 Você agora é revendedor da ARCANJO MOD!",
              "Mande /revenda aqui no bot para comprar mais keys.",
              resellers.WARNING]
    send_telegram_message(order["telegram_id"], "\n".join(lines))
    if ADMIN_TELEGRAM_ID:
        try:
            send_telegram_message(
                int(ADMIN_TELEGRAM_ID),
                f"🤝 Novo revendedor liberado pelo pacote de entrada: "
                f"pedido {order['order_id']}, "
                f"R$ {order['price']:.2f}".replace(".", ",")
                + f", revendedor id {order['telegram_id']}.")
        except requests.HTTPError:
            log.exception("Falha avisar admin novo revendedor")
    # Sem comprovante público, sem arquivos de entrega, sem indicação:
    # é venda de revenda, igual às outras.
    for plan_id in RESELLER_PACKAGE_PLANS:
        try:
            remaining = keys_store.count_available(plan_id)
            if (remaining <= 1 and ADMIN_TELEGRAM_ID
                    and not _api_mapped(plan_id)):
                send_telegram_message(
                    int(ADMIN_TELEGRAM_ID),
                    f"⚠️ Estoque baixo no plano {plan_id}: sobrou "
                    f"{remaining} key(s). Reponha com /addkey.")
        except Exception:
            log.exception("Falha aviso estoque baixo pacote")
    log.info("Pacote de revendedor entregue: pedido %s", order["order_id"])


def deliver_account(order: dict) -> None:
    """Conta level paga: compra direto da Aqua e entrega Gmail +
    senha SO pro comprador, no privado. Credencial nunca vai pra
    comprovante, log, alerta ou pedido gravado."""
    def _alert(texto):
        if ADMIN_TELEGRAM_ID:
            try:
                send_telegram_message(int(ADMIN_TELEGRAM_ID), texto)
            except Exception:
                log.exception("Falha avisar admin conta Aqua")
    got = aqua_integration.try_api_account(order, alert_admin=_alert)
    if not got:
        orders_store.update_order(order["order_id"],
                                  status="out_of_stock")
        send_telegram_message(
            order["telegram_id"],
            "⚠️ Pagamento confirmado, mas a conta não saiu do "
            "fornecedor agora. O suporte vai resolver pra você "
            f"(entrega manual ou devolução). Pedido: "
            f"{order['order_id']}")
        return
    orders_store.update_order(
        order["order_id"], status="delivered",
        delivered_at=datetime.now(timezone.utc).isoformat())
    gmail = str(got["gmail"]).replace("`", "")
    password = str(got["password"]).replace("`", "")
    minutes = got.get("login_minutes_left")
    minutes_txt = (f"⏰ Você tem cerca de {minutes} minutos pra "
                   "entrar: faça login IMEDIATAMENTE, senão o Gmail "
                   "pode não funcionar num aparelho novo.\n"
                   if minutes else
                   "⏰ Entre no jogo IMEDIATAMENTE ao receber.\n")
    send_telegram_message(
        order["telegram_id"],
        f"✅ Pagamento confirmado! Pedido {order['order_id']}\n"
        f"👤 Conta Oxide level {got['level']}\n\n"
        f"📧 Gmail: `{gmail}`\n"
        f"🔑 Senha: `{password}`\n\n"
        + minutes_txt
        + "Entre no Oxide com esse Gmail (login Google) e vincule "
          "um segundo login seu (Discord/Facebook/Gmail pessoal) "
          "pra não perder a conta.\n"
          "⚠️ Gmail temporário, validade curta (poucos dias), sem "
          "garantia contra ban usando hack.\n"
          "🛡️ Garantia de 120 minutos SOMENTE se o Google mostrar "
          "a conta desativada ou bloquear o login pela verificação "
          "da organização: mande print com o Gmail visível pro "
          "suporte dentro do prazo. Senha errada, código do Google "
          "e ban no jogo não são cobertos.\n"
          "Não compartilhe essa conta com ninguém.")
    try:
        post_receipt(order)
    except Exception:
        log.exception("Falha ao postar comprovante %s",
                      order["order_id"])
    try:
        counted = referrals.count_purchase(
            order["order_id"], order["telegram_id"],
            order.get("plan_id"),
            is_new_customer=not orders_store.has_paid_purchase(
                order["telegram_id"],
                exclude_order_id=order["order_id"]))
        if counted and counted[1] % 2 == 0:
            send_telegram_message(
                counted[0],
                f"🎁 Você completou {counted[1]} indicações que "
                "compraram e ganhou R$ 10 de desconto na key de 7, "
                "15 ou 30 dias! Ele entra sozinho na sua próxima "
                "compra.")
    except Exception:
        log.exception("Falha ao contar indicação (conta)")
    log.info("Conta entregue: pedido %s level %s",
             order["order_id"], got["level"])


# Serializa entregas: retry simultaneo do webhook nao pode retirar
# duas keys manuais nem entregar duas vezes o mesmo pedido.
_deliver_lock = threading.Lock()


def deliver_key(order: dict) -> None:
    with _deliver_lock:
        _deliver_key(order)


def _deliver_key(order: dict) -> None:
    """Entrega uma key e marca o pedido como entregue.

    Ordem aprovada pelo Douglas (2026-12-26): PRIMEIRO o estoque
    manual dele (se cobre a quantidade inteira, com bonus pareado);
    so quando o manual nao cobre, compra automatico na loja/API do
    fornecedor com o saldo dele (MultiPanel, depois Aqua).
    """
    # Guarda anti-dupla-entrega: relê o pedido gravado; retry depois
    # de entregue nao entrega (nem retira key) de novo.
    try:
        stored = orders_store.get_order(order["order_id"])
    except Exception:
        stored = None
    if stored and (stored.get("status") == "delivered"
                   or stored.get("key")):
        log.info("Entrega repetida ignorada: pedido %s",
                 order["order_id"])
        return
    if order.get("reseller_package") or order.get("plan_id") == RESELLER_PACKAGE_PLAN_ID:
        deliver_reseller_package(order)
        return
    if order.get("account_level") is not None:
        deliver_account(order)
        return
    plan = PLANS.get(order["plan_id"], {})
    qty = plan.get("qty", 1)
    stock_plan = plan.get("stock_plan", order["plan_id"])
    keys = []
    bonuses = []  # (gmail_bonus, validade) pareados com as keys entregues
    def _alert_admin_multipanel(texto):
        if ADMIN_TELEGRAM_ID:
            try:
                send_telegram_message(int(ADMIN_TELEGRAM_ID), texto)
            except Exception:
                log.exception("Falha avisar admin MultiPanel")
    # 1) Estoque manual do Douglas PRIMEIRO, tudo ou nada: so retira
    # se cobre a quantidade inteira (key + Gmail bonus pareado juntos).
    # Parcial nao sai do estoque.
    manual_entries = keys_store.pop_key_entries(
        order["order_id"], order["telegram_id"], stock_plan, qty)
    aqua_customer_text = ""
    if manual_entries:
        for k, bonus, validity in manual_entries:
            keys.append(k)
            if bonus:
                bonuses.append((bonus, validity))
    else:
        # 2) Manual nao cobre: compra automatico na loja/API do
        # fornecedor com o saldo do Douglas, so depois do Pix
        # aprovado. MultiPanel (plano mapeado) e depois Aqua.
        api_keys = multipanel_integration.try_api_keys(
            dict(order, qty=qty), alert_admin=_alert_admin_multipanel)
        if api_keys:
            keys = list(api_keys)
        elif qty == 1:
            # Aqua API (teste/24h/7d/15d/30d, incl. revendedor):
            # compra com o saldo da carteira Aqua. Sem bonus na API.
            got = aqua_integration.try_api_key(
                order, alert_admin=_alert_admin_multipanel)
            if got:
                keys = [got[0]]
                aqua_customer_text = got[1] or ""
    key = "\n".join(keys) if len(keys) == qty else None
    if not key:
        orders_store.update_order(order["order_id"], status="out_of_stock")
        send_telegram_message(
            order["telegram_id"],
            "⚠️ Pagamento confirmado, mas estamos sem keys em estoque "
            "no momento. O suporte vai te enviar sua key manualmente. "
            f"Pedido: {order['order_id']}")
        if ADMIN_TELEGRAM_ID:
            try:
                partial = keys_store.count_available(stock_plan)
                partial_txt = (
                    f" Estoque manual parcial ({partial} de {qty}) "
                    "NAO foi entregue, pra nao entregar incompleto."
                    if 0 < partial < qty else "")
                send_telegram_message(
                    int(ADMIN_TELEGRAM_ID),
                    f"🚨 Pagamento confirmado SEM estoque! "
                    f"Pedido {order['order_id']}, plano {order['plan_id']}, "
                    f"cliente id {order['telegram_id']}. "
                    "Envie a key manualmente e reponha o estoque."
                    + partial_txt)
            except requests.HTTPError:
                log.exception("Falha ao avisar admin sobre venda sem estoque")
        log.warning("Pagamento aprovado sem estoque: %s", order["order_id"])
        return
    update_fields = {"status": "delivered", "key": key,
                     "delivered_at": datetime.now(timezone.utc).isoformat()}
    if bonuses:
        # Guardado no pedido só para recuperação manual se o envio falhar;
        # nunca aparece em comprovante nem em /meuspedidos.
        update_fields["bonus_gmail"] = "\n".join(b for b, _v in bonuses)
    orders_store.update_order(order["order_id"], **update_fields)
    delivery_text = (
        f"✅ Pagamento confirmado! Pedido {order['order_id']}\n"
        f"Plano: {plan.get('label', order['plan_id'])}\n\n"
        f"{chr(10).join(chr(96)+k+chr(96) for k in keys)}\n\n"
        "Guarde sua key com cuidado e não compartilhe com ninguém.")
    if aqua_customer_text and keys and keys[0] not in aqua_customer_text:
        safe = aqua_customer_text
        for ch in ("*", "_", chr(96), "["):
            safe = safe.replace(ch, "\\" + ch)
        delivery_text += "\n\n" + safe
    if plan.get("ios"):
        if order["plan_id"] == "certificado":
            delivery_text += ("\n\n🔐 Esse é o seu certificado GBOX/ESIGN. "
                              "Guarde com cuidado e não compartilhe. "
                              "Suporte de instalação no grupo oficial: "
                              "https://t.me/outimooxidechets")
        else:
            delivery_text += ("\n\n🍎 Instalação no iPhone: esse mod usa "
                              "certificado GBOX/ESIGN para instalar. Se "
                              "ainda não tem o certificado, ele está no "
                              "seção 🍎 iPhone do bot. "
                              "⚠️ ATHENA iOS: funciona nos aparelhos com iOS "
                              "abaixo do 27. Confere tua versão em "
                              "Ajustes > Geral > Sobre. Suporte no "
                              "grupo oficial: https://t.me/outimooxidechets")
    if plan.get("ios") and order["plan_id"].startswith("athena"):
        delivery_text += ("\nRelato de 25/12: cliente jogando "
                          "Athena iOS desde a manhã sem ban até "
                          "aquele momento. É só um relato, não "
                          "garantia: use em aparelho com iOS abaixo do 27.")
    if plan.get("other_game") and plan.get("platform") == "ios":
        delivery_text += (
            "\n\n🍎 Instalação no iPhone: esse mod usa certificado "
            "GBOX/ESIGN para instalar, vendido SEPARADO na seção "
            "🍎 iPhone do bot (sem jailbreak). Se ainda não tem "
            "o certificado, compre ele antes de tentar instalar. "
            "⚠️ Nenhum mod é 100% seguro: não garantimos que não dá "
            "ban. Suporte no grupo oficial: "
            "https://t.me/outimooxidechets")
        if order["plan_id"] == "oasispubgios1":
            delivery_text += (
                "\nOasis PUBG iOS é ESP e usa importação do arquivo "
                "DATA da versão do jogo; peça o passo a passo ao "
                "suporte no grupo oficial.")
    if plan.get("other_game") and plan.get("platform") == "android":
        delivery_text += (
            "\n\n🤖 Instalação no Android: siga as instruções do "
            "suporte no grupo oficial antes de ativar a key: "
            "https://t.me/outimooxidechets\n"
            "⚠️ Nenhum mod é 100% seguro: não garantimos que não dá "
            "ban, e não prometemos compatibilidade com todos os "
            "aparelhos.")
    if plan.get("jarvis_android"):
        delivery_text += (
            "\n\n🛡️ JARVIS OXIDE Android Lite: confira os requisitos "
            "e o passo a passo de instalação no suporte do grupo "
            "oficial antes de ativar a key: "
            "https://t.me/outimooxidechets\n"
            "Auto-farm é bem limitado/não prometido.\n"
            "⚠️ Nenhum mod é 100% seguro: não garantimos que não dá ban.")
    if plan.get("android_sem_root"):
        delivery_text += (
            "\n\n🤖 ATHENA Android (SEM ROOT) — como usar:\n"
            "1. Apague por completo o Oxide original/existente "
            "(Play Store, APKPure etc.). Não instala por cima dele.\n"
            "2. Tenha pelo menos 3–4 GB livres no celular.\n"
            "3. Desligue as opções de desenvolvedor do celular "
            "(Configurações > Opções do desenvolvedor > desligar) e "
            "o root temporário, se tiver usado antes.\n"
            "4. Instale o app Athena Launcher e permita instalar de "
            "fontes desconhecidas (o Installer fica verde no launcher).\n"
            "5. Abra o Athena Launcher, cole a key acima e aperte "
            "Download & Install (ao chegar no menu, aperte Update). "
            "Não feche o launcher até terminar e abrir a janela de "
            "instalação do sistema.\n"
            "6. Abra o Oxide instalado e ative com a mesma key na "
            "tela principal.\n"
            "⚠️ Não é compatível com todos os aparelhos; pode não "
            "funcionar em alguns celulares.\n"
            "🔑 1 key = 1 aparelho. Compartilhar a key bloqueia o "
            "acesso e as reinstalações são limitadas, então não apague "
            "sem necessidade. Reset de key Athena Android é proibido "
            "por segurança: key vinculada a outro aparelho não libera "
            "e não reseta.\n"
            "\n⚠️ Deu erro?\n"
            "• Tela preta: apague e instale de novo. Se continuar, é "
            "problema conhecido da versão 1.3 e o desenvolvedor está "
            "corrigindo.\n"
            "• Não baixa/não carrega ou menu não aparece: confira se "
            "apagou o Oxide original, se as opções de desenvolvedor e "
            "o root temporário estão desligados, cole a key no Athena "
            "Launcher, aperte Update no menu e permita a instalação.\n"
            "• App não instalou: Oxide antigo ainda no celular ou "
            "espaço livre insuficiente.\n"
            "• Installation cancelled by user: desligue o "
            "modo/opções de desenvolvedor, a depuração USB e o "
            "root temporário, apague o Oxide original por completo "
            "e tente de novo.\n"
            "• Tomou ban? Só depois do ban: no Athena, Sistema > "
            "Segurança & HWID > \"HWID Sıfırla (Yeniden Başlat)\" "
            "/ \"Cihaz Kilidini Aç\", resete o HWID e reinicie; "
            "depois entre com conta NOVA. Não resete o HWID em "
            "conta funcionando, porque a troca pode dar ban. "
            "Não é reset de key e não garante desban.\n"
            "• Outro erro: confira o Oxide original apagado e o espaço "
            "livre, reinicie o celular e tente de novo. Se continuar, "
            "mande print do erro + sua key pro suporte.\n"
            "Suporte no grupo oficial: https://t.me/outimooxidechets")
    if bonuses:
        # Bônus vai junto na mesma entrega (inclusive revendedor, que só
        # pula arquivos/comprovante). Dentro de crases p/ copiar fácil e
        # não quebrar o Markdown com "_" do e-mail.
        bonus_lines = ["", "🎁 Gmail bônus (Email|Senha):"]
        for bonus, validity in bonuses:
            bonus_lines.append(chr(96) + bonus.replace(chr(96), "") + chr(96))
            if validity:
                bonus_lines.append(
                    f"⏰ Atenção: esse Gmail é temporário, dura {validity}. "
                    "Use logo.")
            else:
                bonus_lines.append(
                    "⏰ Atenção: esse Gmail é temporário (geralmente "
                    "24-48 horas). Use logo.")
        delivery_text += "\n" + "\n".join(bonus_lines)
    send_telegram_message(order["telegram_id"], delivery_text)
    if order["plan_id"] in TRACEX_KERNEL_PLANS:
        # Aplicativo do Tracex junto da compra (pedido do Douglas
        # 2026-12-31). Isolado: falha aqui nao desfaz a entrega da
        # key nem impede comprovante/indicacao; admin e avisado.
        try:
            send_tracex_kernel_app(order["telegram_id"])
        except Exception:
            log.exception("Falha ao enviar app Tracex %s",
                          order["order_id"])
            if ADMIN_TELEGRAM_ID:
                try:
                    send_telegram_message(
                        int(ADMIN_TELEGRAM_ID),
                        f"⚠️ Key Tracex entregue mas o aplicativo/vídeo nao "
                        f"saiu sozinho. Pedido {order['order_id']}, "
                        f"cliente id {order['telegram_id']}. Mande o "
                        "app do Tracex Kernel manualmente.")
                except Exception:
                    log.exception("Falha avisar admin app Tracex")
    if order.get("reseller"):
        resellers.record_purchase(order["telegram_id"])
        if ADMIN_TELEGRAM_ID:
            try:
                send_telegram_message(int(ADMIN_TELEGRAM_ID),
                    f"🤝 Venda de revendedor entregue: pedido {order['order_id']}, "
                    f"plano {order['plan_id']}, R$ {order['price']:.2f}".replace(".", ",")
                    + f", revendedor id {order['telegram_id']}.")
            except requests.HTTPError:
                log.exception("Falha ao avisar admin da venda de revenda")
    else:
        # Comprovante primeiro e isolado: falha nos arquivos de
        # entrega nao pode impedir o comprovante de postar.
        try:
            post_receipt(order)
        except Exception:
            log.exception("Falha ao postar comprovante %s", order["order_id"])
        if (not order["plan_id"].startswith("gmail")
                and not plan.get("ios")
                and not plan.get("android_sem_root")
                and not plan.get("jarvis_android")
                and not plan.get("other_game")):
            # Apps/vídeo de root Android NÃO vão para compra iPhone
            # nem para o Athena Android sem root.
            try:
                send_delivery_files(order["telegram_id"])
            except Exception:
                log.exception("Falha nos arquivos de entrega %s", order["order_id"])
    # Indicação: conta a compra para quem indicou.
    try:
        # Só conta cliente novo: quem já comprou antes não gera
        # desconto nem comissão pro divulgador (regra 2026-12-29).
        counted = None if order.get("reseller") else referrals.count_purchase(
            order["order_id"], order["telegram_id"], order.get("plan_id"),
            is_new_customer=not orders_store.has_paid_purchase(
                order["telegram_id"],
                exclude_order_id=order["order_id"]))
        if counted:
            referrer_id, total = counted
            if total % 2 == 0:
                send_telegram_message(
                    referrer_id,
                    f"🎁 Você completou {total} indicações que compraram "
                    "e ganhou R$ 10 de desconto na key de 7, 15 ou 30 "
                    "dias! Ele entra sozinho na sua próxima compra.")
            if ADMIN_TELEGRAM_ID:
                send_telegram_message(
                    int(ADMIN_TELEGRAM_ID),
                    f"🎁 Indicação contada: cliente {referrer_id} agora "
                    f"tem {total} indicação(ões) que compraram.")
    except Exception:
        log.exception("Falha ao contar indicação")
    # Estoque baixo: avisa o admin quando sobrar 1 ou 0.
    try:
        remaining = keys_store.count_available(stock_plan)
        if (remaining <= 1 and ADMIN_TELEGRAM_ID
                and not _api_mapped(order["plan_id"])
                and not _api_mapped(stock_plan)):
            send_telegram_message(
                int(ADMIN_TELEGRAM_ID),
                f"⚠️ Estoque baixo no plano {order['plan_id']}: "
                f"sobrou {remaining} key(s). Reponha com /addkey.")
    except Exception:
        log.exception("Falha no aviso de estoque baixo")
    log.info("Key entregue: pedido %s", order["order_id"])


def post_receipt(order: dict) -> None:
    """Posta comprovante da venda no tópico marcado pelo admin.

    Comprovante profissional em imagem (pedido do Douglas 2026-12-22).
    Se gerar/enviar a imagem falhar, cai para o comprovante de texto e
    avisa o admin — o comprovante nunca some por causa da imagem.
    Venda de revendedor/pacote nem chega aqui (sem comprovante público).
    """
    dest = receipts.load()
    if not dest.get("chat_id"):
        log.warning("Comprovante sem destino: rode /comprovanteaqui no topico")
        if ADMIN_TELEGRAM_ID:
            try:
                send_telegram_message(int(ADMIN_TELEGRAM_ID),
                    "⚠️ Venda entregue mas comprovante nao postou: destino nao configurado. "
                    "Mande /comprovanteaqui dentro do topico Comprovante.")
            except Exception:
                log.exception("Falha ao avisar admin do comprovante sem destino")
        return
    plan = PLANS.get(order["plan_id"], {})
    plan_label = (order.get("label") or plan.get("label")
                  or order["plan_id"])
    price = f"{order['price']:.2f}".replace(".", ",")
    text = ("💳 *Comprovante de venda*\n"
            f"Plano: {plan_label}\n"
            f"Valor: R$ {price} via Pix\n"
            f"Pedido: {order['order_id']}\n"
            "✅ Pagamento confirmado e entrega automática.")
    # 1) Tenta a imagem profissional.
    # ATENÇÃO: legenda SEM parse_mode. Com Markdown, o "_" de
    # oultimooxide_bot abre um itálico que nunca fecha e o Telegram
    # rejeita o sendPhoto inteiro (400 can't parse entities) — era
    # por isso que a imagem falhava em TODA venda (2026-12-25).
    # Sem parse_mode o link continua clicável (detecção automática).
    image_error = None
    try:
        png = receipt_image.build_receipt_png(
            plan_label, float(order["price"]), order["order_id"])
    except Exception as exc:
        png = None
        image_error = f"gerar imagem: {exc!r}"
        log.exception("Falha ao gerar comprovante em imagem %s",
                      order["order_id"])
    if png:
        caption = ("✅ Venda confirmada — pagamento aprovado "
                   "e entrega automática.\n"
                   "Compre pelo bot oficial: "
                   "https://t.me/oultimooxide_bot")
        # 1a) com legenda; 1b) se o Telegram recusar, foto sem legenda.
        # Só depois disso cai para o comprovante de texto.
        for attempt_caption in (caption, None):
            data = {"chat_id": dest["chat_id"]}
            if attempt_caption:
                data["caption"] = attempt_caption
            if dest.get("message_thread_id"):
                data["message_thread_id"] = dest["message_thread_id"]
            try:
                resp = requests.post(
                    f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto",
                    data=data,
                    files={"photo": ("comprovante.png", png, "image/png")},
                    timeout=60)
                if resp.status_code == 200:
                    return
                image_error = (f"sendPhoto HTTP {resp.status_code}: "
                               f"{resp.text[:300]}")
                log.error("Comprovante imagem recusado %s: %s",
                          order["order_id"], image_error)
            except Exception as exc:
                image_error = f"sendPhoto: {exc!r}"
                log.exception("Falha no sendPhoto do comprovante %s",
                              order["order_id"])
    if image_error:
        log.error("Comprovante em imagem falhou %s; usando texto. Motivo: %s",
                  order["order_id"], image_error)
        if ADMIN_TELEGRAM_ID:
            try:
                send_telegram_message(int(ADMIN_TELEGRAM_ID),
                    "⚠️ Comprovante em imagem falhou na venda "
                    f"{order['order_id']}; postei o comprovante de "
                    "texto no lugar. Motivo: "
                    + "".join(c for c in image_error[:200]
                              if c not in "*_`["))
            except Exception:
                log.exception("Falha ao avisar admin da imagem do comprovante")
    # 2) Fallback: comprovante de texto (o de sempre).
    payload = {"chat_id": dest["chat_id"], "text": text,
               "parse_mode": "Markdown"}
    if dest.get("message_thread_id"):
        payload["message_thread_id"] = dest["message_thread_id"]
    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
            json=payload, timeout=30)
        resp.raise_for_status()
    except Exception:
        log.exception("Falha ao postar comprovante %s", order["order_id"])
        if ADMIN_TELEGRAM_ID:
            try:
                send_telegram_message(int(ADMIN_TELEGRAM_ID),
                    "⚠️ Falha ao postar comprovante da venda "
                    f"{order['order_id']}. Confira se o bot e admin do grupo "
                    "e mande /comprovanteaqui no topico Comprovante.")
            except Exception:
                log.exception("Falha ao avisar admin do comprovante")


@app.route("/webhook/mercadopago", methods=["POST"])
def mercadopago_webhook():
    data = request.get_json(silent=True) or {}
    log.info("Webhook recebido: %s", data)

    # O Mercado Pago envia {"type": "payment", "data": {"id": 123}}
    # (em versões antigas, "topic": "payment" e "id").
    mp_payment_id = None
    if data.get("type") == "payment":
        mp_payment_id = (data.get("data") or {}).get("id")
    elif data.get("topic") == "payment":
        mp_payment_id = data.get("id")
    if not mp_payment_id:
        return jsonify({"ok": True, "ignored": True}), 200

    order = orders_store.find_by_mp_payment_id(int(mp_payment_id))
    if not order:
        log.warning("Pagamento %s sem pedido conhecido", mp_payment_id)
        return jsonify({"ok": True, "unknown_order": True}), 200
    if order["status"] == "delivered":
        return jsonify({"ok": True, "already_delivered": True}), 200

    try:
        payment = get_payment(int(mp_payment_id))
    except requests.HTTPError:
        log.exception("Falha ao consultar pagamento %s", mp_payment_id)
        return jsonify({"ok": False}), 502

    status = payment.get("status")
    log.info("Pagamento %s status=%s pedido=%s",
             mp_payment_id, status, order["order_id"])
    if status == "approved":
        orders_store.update_order(order["order_id"], status="paid")
        # Pagou: o crédito de indicação reservado é gasto de vez.
        referrals.confirm_credit(order["order_id"])
        deliver_key(orders_store.get_order(order["order_id"]))
    return jsonify({"ok": True}), 200


_STARTED_AT = time.time()
_HEARTBEAT_FILE = os.environ.get(
    "BOT_HEARTBEAT_FILE", "/tmp/oultimooxide_bot_heartbeat")
# Heartbeat do polling (bot.py grava a cada ~30s com o updater vivo).
# Health só é ok com polling vivo: em 2026-12-25 o health respondia
# 200 com o polling morto e o bot sem responder nem /estoque.
_HEARTBEAT_MAX_AGE_S = 120
_STARTUP_GRACE_S = 180


@app.route("/health", methods=["GET"])
def health():
    try:
        age = time.time() - os.path.getmtime(_HEARTBEAT_FILE)
    except OSError:
        age = None
    polling_ok = age is not None and age <= _HEARTBEAT_MAX_AGE_S
    supervisor = None
    try:
        with open(os.environ.get(
                "BOT_STATUS_FILE",
                "/tmp/oultimooxide_bot_status.json")) as f:
            supervisor = json.load(f)
    except (OSError, ValueError):
        pass
    if polling_ok:
        return jsonify({"ok": True, "bot": "oultimooxide",
                        "polling": True,
                        "heartbeat_age_s": round(age),
                        "supervisor": supervisor}), 200
    if time.time() - _STARTED_AT < _STARTUP_GRACE_S:
        # Subindo ainda (deploy): não derruba a instância nova antes
        # do primeiro heartbeat, mas também não finge polling vivo.
        return jsonify({"ok": True, "bot": "oultimooxide",
                        "polling": "starting",
                        "heartbeat_age_s": None if age is None
                        else round(age),
                        "supervisor": supervisor}), 200
    return jsonify({"ok": False, "bot": "oultimooxide",
                    "polling": False,
                    "heartbeat_age_s": None if age is None
                    else round(age),
                    "supervisor": supervisor}), 503


if __name__ == "__main__":
    app.run(host=WEBHOOK_HOST, port=WEBHOOK_PORT)
