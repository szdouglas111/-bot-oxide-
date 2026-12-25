"""Roda o bot do Telegram e o webhook do Mercado Pago juntos.

No Render só temos um serviço, então este processo roda o Flask do
webhook numa thread e supervisiona o bot (polling) num SUBPROCESSO.

Por que subprocesso (2026-12-25): a versão anterior chamava
bot.main() em loop no mesmo processo. O run_polling() do
python-telegram-bot fecha o event loop ao sair (close_loop=True) e
ele continua sendo o loop "atual"; a 2ª tentativa morria na hora
com RuntimeError: Event loop is closed — para sempre. Resultado:
Flask/health de pé (200) com o polling morto e o bot sem responder
nem /estoque. Subprocesso novo a cada restart = event loop novo.

Resiliência:
- Se o subprocesso do bot cair (conflito de instância no deploy,
  rede, crash), ele é reiniciado com backoff sem derrubar o
  webhook/health (senão o pagamento para junto).
- Watchdog: o bot grava um heartbeat (arquivo) a cada ~30s enquanto
  o polling está rodando. Se o heartbeat ficar velho demais com o
  subprocesso vivo (polling travado), o supervisor mata e reinicia.
- /health (webhook.py) lê o mesmo heartbeat e só responde ok com o
  polling vivo de verdade.
"""
import json
import logging
import os
import re
import signal
import subprocess
import sys
import threading
import time

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("oultimooxide-main")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
HEARTBEAT_FILE = os.environ.get(
    "BOT_HEARTBEAT_FILE", "/tmp/oultimooxide_bot_heartbeat")
# Sem heartbeat novo por mais que isso (com o filho vivo) = travado.
HEARTBEAT_STALE_S = 150
# Tempo pro filho subir e gravar o 1º heartbeat antes do watchdog cobrar.
STARTUP_GRACE_S = 240

_child = None
_stopping = False
STATUS_FILE = os.environ.get(
    "BOT_STATUS_FILE", "/tmp/oultimooxide_bot_status.json")
_status = {"restarts": 0, "last_rc": None, "child_started_at": None,
           "last_lines": []}
_TOKEN_RE = re.compile(r"\d{6,}:[A-Za-z0-9_-]{20,}")


def _write_status():
    try:
        with open(STATUS_FILE, "w") as f:
            json.dump(_status, f)
    except OSError:
        pass


def _pump_child_output(proc):
    """Copia a saída do bot pros logs do Render e guarda as últimas
    linhas (sem token) pro /health mostrar por que ele caiu."""
    try:
        for line in proc.stdout:
            print(line, end="", flush=True)
            clean = _TOKEN_RE.sub("***", line.rstrip())[-300:]
            if clean:
                _status["last_lines"] = (_status["last_lines"]
                                         + [clean])[-8:]
                _write_status()
    except Exception:
        pass


def run_webhook():
    from webhook import app
    from config import WEBHOOK_HOST, WEBHOOK_PORT
    log.info("Webhook Flask em %s:%s", WEBHOOK_HOST, WEBHOOK_PORT)
    app.run(host=WEBHOOK_HOST, port=WEBHOOK_PORT, threaded=True)


def _heartbeat_age():
    try:
        return time.time() - os.path.getmtime(HEARTBEAT_FILE)
    except OSError:
        return None


def _terminate_child():
    global _child
    if _child is not None and _child.poll() is None:
        _child.terminate()
        try:
            _child.wait(timeout=15)
        except subprocess.TimeoutExpired:
            _child.kill()
            _child.wait(timeout=10)


def _on_signal(signum, _frame):
    global _stopping
    log.info("Sinal %s recebido; encerrando bot e processo.", signum)
    _stopping = True
    _terminate_child()
    raise SystemExit(0)


def supervise_bot():
    """Mantém `python bot.py` vivo, reiniciando com backoff."""
    global _child
    delay = 5
    env = dict(os.environ)
    env["BOT_HEARTBEAT_FILE"] = HEARTBEAT_FILE
    while not _stopping:
        # Heartbeat velho de uma vida anterior não pode fingir que
        # esta nova está viva.
        try:
            os.remove(HEARTBEAT_FILE)
        except OSError:
            pass
        started = time.time()
        _child = subprocess.Popen(
            [sys.executable, "-u", os.path.join(BASE_DIR, "bot.py")],
            cwd=BASE_DIR, env=env, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, bufsize=1)
        threading.Thread(target=_pump_child_output, args=(_child,),
                         daemon=True).start()
        _status["child_started_at"] = int(started)
        _status["restarts"] += 1
        _write_status()
        log.info("Bot (polling) iniciado, pid %s.", _child.pid)
        killed_by_watchdog = False
        while _child.poll() is None:
            if _stopping:
                break
            time.sleep(5)
            age = _heartbeat_age()
            uptime = time.time() - started
            if uptime > STARTUP_GRACE_S and (age is None
                                              or age > HEARTBEAT_STALE_S):
                log.error(
                    "Watchdog: heartbeat %s (uptime %.0fs); polling "
                    "travado/morto com processo vivo. Reiniciando o bot.",
                    "ausente" if age is None else f"de {age:.0f}s atrás",
                    uptime)
                killed_by_watchdog = True
                _terminate_child()
                break
        rc = _child.poll()
        _status["last_rc"] = rc
        _write_status()
        uptime = time.time() - started
        if _stopping:
            break
        if uptime > 180 and not killed_by_watchdog:
            delay = 5  # rodou bem por um tempo: backoff recomeça
        log.warning(
            "Bot encerrou (rc=%s, uptime %.0fs); reiniciando em %ss "
            "(webhook/health continuam no ar).", rc, uptime, delay)
        # Espera interrompível pelo sinal de parada.
        for _ in range(delay):
            if _stopping:
                break
            time.sleep(1)
        delay = min(delay * 2, 60)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)
    t = threading.Thread(target=run_webhook, daemon=True)
    t.start()
    supervise_bot()
