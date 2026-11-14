"""GitHub Manager Telegram Bot - entry point.   python main.py"""
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from telegram import BotCommand, Update
from telegram.ext import Application, ContextTypes

from core import config as cfg, db
from core.ui import panel, say, sc
from handlers import register
from handlers.admin import sync_all_menus


def start_health_server():
    """Koyeb 'Web Service' ko health check ke liye ek port chahiye (PORT env)."""
    port = int(os.getenv("PORT", "0") or 0)
    if not port:
        return

    class Health(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("0.0.0.0", port), Health)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    cfg.log.info("Health server on port %s", port)


async def post_init(app: Application):
    await db.init()
    await app.bot.set_my_commands([BotCommand(n, sc(d)) for n, d in cfg.COMMANDS])
    await sync_all_menus(app.bot)
    if not cfg.OWNER_IDS:
        cfg.log.warning("OWNER_ID set nahi hai - owner commands (admin/broadcast/maintenance) kaam nahi karenge.")
    if cfg.DB_CHANNEL_ID is None:
        cfg.log.warning("DB_CHANNEL_ID set nahi hai - DB channel archive band rahega.")


async def on_error(update: object, ctx: ContextTypes.DEFAULT_TYPE):
    cfg.log.error("Unhandled error", exc_info=ctx.error)
    if isinstance(update, Update) and update.effective_message:
        try:
            await say(update.effective_message, panel("❌ Error", ["Kuch galat ho gaya, dobara try karo."]))
        except Exception:
            pass


def main():
    start_health_server()
    app = Application.builder().token(cfg.BOT_TOKEN).post_init(post_init).build()
    register(app)
    app.add_error_handler(on_error)
    cfg.log.info("Bot chal raha hai...")
    app.run_polling()


if __name__ == "__main__":
    main()
