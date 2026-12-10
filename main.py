"""Roda o bot do Telegram e o webhook do Mercado Pago juntos.

No Render (plano grátis) só temos um serviço, então o Flask do
webhook roda numa thread e o bot em polling roda no processo
principal. Assim o bot responde /start e o webhook entrega a key
quando o Pix é aprovado.
"""
import logging
import threading

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("oultimooxide-main")

def run_webhook():
    from webhook import app
    from config import WEBHOOK_HOST, WEBHOOK_PORT
    log.info("Webhook Flask em %s:%s", WEBHOOK_HOST, WEBHOOK_PORT)
    app.run(host=WEBHOOK_HOST, port=WEBHOOK_PORT)

if __name__ == "__main__":
    t = threading.Thread(target=run_webhook, daemon=True)
    t.start()
    import bot
    bot.main()
