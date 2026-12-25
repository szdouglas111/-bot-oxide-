"""Roda o bot do Telegram e o webhook do Mercado Pago juntos.

No Render só temos um serviço, então o Flask do webhook roda numa
thread e o bot em polling roda no processo principal. Assim o bot
responde /start e o webhook entrega a key quando o Pix é aprovado.

Resiliência (2026-12-25): se o polling cair (conflito de instância
durante deploy, erro de rede, token), o processo NÃO morre junto —
senão a thread daemon do Flask morre também, /health vira 502 e o
webhook de pagamento para. Em vez disso, espera e tenta o polling
de novo, mantendo health/webhook no ar.
"""
import logging
import threading
import time

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("oultimooxide-main")


def run_webhook():
    from webhook import app
    from config import WEBHOOK_HOST, WEBHOOK_PORT
    log.info("Webhook Flask em %s:%s", WEBHOOK_HOST, WEBHOOK_PORT)
    app.run(host=WEBHOOK_HOST, port=WEBHOOK_PORT, threaded=True)


def run_bot_forever():
    import bot
    delay = 5
    while True:
        try:
            bot.main()
            log.warning("Polling do bot encerrou sem erro; "
                        "reiniciando em %ss", delay)
        except SystemExit:
            raise
        except BaseException:
            log.exception("Polling do bot caiu; reiniciando em %ss "
                          "(webhook/health continuam no ar)", delay)
        time.sleep(delay)
        delay = min(delay * 2, 120)


if __name__ == "__main__":
    t = threading.Thread(target=run_webhook, daemon=True)
    t.start()
    run_bot_forever()
