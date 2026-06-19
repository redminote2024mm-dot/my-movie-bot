import os
import logging
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes
from rapidfuzz import process, fuzz
from dotenv import load_dotenv

# Load environment variables
load_dotenv()
TOKEN = os.getenv("TELEGRAM_TOKEN")
try:
    OWNER_ID = int(os.getenv("OWNER_ID", "0"))
except ValueError:
    OWNER_ID = 0

ALLOWED_CHANNELS = os.getenv("ALLOWED_CHANNELS", "").split(",")

# Logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# --- Health Check Server for 24/7 Hosting ---
class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot is alive!")

def run_health_server():
    port = int(os.getenv("PORT", "8080"))
    server = HTTPServer(('0.0.0.0', port), HealthCheckHandler)
    logger.info(f"Starting health check server on port {port}...")
    server.serve_forever()

# --- Database Logic ---
DB_PATH = 'movies.db'

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    # Movies table
    c.execute('''CREATE TABLE IF NOT EXISTS movies
                 (name TEXT PRIMARY KEY, link TEXT)''')
    # Settings table for global values like how-to-watch video
    c.execute('''CREATE TABLE IF NOT EXISTS settings
                 (key TEXT PRIMARY KEY, value TEXT)''')
    conn.commit()
    conn.close()

def set_setting(key, value):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, value))
    conn.commit()
    conn.close()

def get_setting(key):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT value FROM settings WHERE key=?", (key,))
    row = c.fetchone()
    conn.close()
    return row[0] if row else None

def add_movie(name, link):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("INSERT OR REPLACE INTO movies VALUES (?, ?)", (name.lower().strip(), link.strip()))
    conn.commit()
    conn.close()

def delete_movie(name):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("DELETE FROM movies WHERE name=?", (name.lower().strip(),))
    conn.commit()
    conn.close()

def get_movie(query):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT * FROM movies")
    movies = c.fetchall()
    conn.close()
    
    if not movies:
        return None
    
    names = [m[0] for m in movies]
    match = process.extractOne(query.lower().strip(), names, scorer=fuzz.token_sort_ratio)
    
    if match and match[1] >= 75:
        for m in movies:
            if m[0] == match[0]:
                return m
    return None

def list_movies():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT name FROM movies")
    movies = c.fetchall()
    conn.close()
    return [m[0] for m in movies]

# --- Admin Commands ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("မင်္ဂလာပါ! Bot အဆင်သင့်ဖြစ်နေပါပြီ။\n(Bot is ready! Admin commands are restricted to the owner.)")

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        return
    help_text = (
        "🛠 *Admin Commands:*\n\n"
        "/add Name | Link - ဇာတ်ကားအသစ်ထည့်ရန်\n"
        "/delete Name - ဇာတ်ကားဖျက်ရန်\n"
        "/list - ရှိသမျှဇာတ်ကားများကြည့်ရန်\n"
        "/setvideo Link - ကြည့်နည်း Video Link ကို သတ်မှတ်ရန်\n\n"
        "ဥပမာ: `/add Iron Man | https://link.com`"
    )
    await update.message.reply_text(help_text, parse_mode='Markdown')

async def set_video_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        return
    video_link = " ".join(context.args).strip()
    if not video_link:
        await update.message.reply_text("အသုံးပြုပုံ: /setvideo Video_Link")
        return
    set_setting("how_to_watch", video_link)
    await update.message.reply_text(f"✅ ကြည့်နည်း Video Link ကို ပြောင်းလဲပြီးပါပြီ: {video_link}")

async def add_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        return
    try:
        text = " ".join(context.args)
        if "|" not in text:
            await update.message.reply_text("အသုံးပြုပုံ: /add ဇာတ်ကားအမည် | Download Link")
            return
        parts = [p.strip() for p in text.split("|")]
        if len(parts) != 2:
            await update.message.reply_text("အသုံးပြုပုံ: /add ဇာတ်ကားအမည် | Download Link")
            return
        add_movie(parts[0], parts[1])
        await update.message.reply_text(f"✅ ထည့်သွင်းပြီးပါပြီ: *{parts[0]}*", parse_mode='Markdown')
    except Exception as e:
        await update.message.reply_text(f"❌ အမှားအယွင်း: {str(e)}")

async def delete_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        return
    name = " ".join(context.args).strip()
    if not name:
        await update.message.reply_text("အသုံးပြုပုံ: /delete ဇာတ်ကားအမည်")
        return
    delete_movie(name)
    await update.message.reply_text(f"🗑 ဖျက်လိုက်ပါပြီ: *{name}*", parse_mode='Markdown')

async def list_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        return
    movies = list_movies()
    if not movies:
        await update.message.reply_text("ဇာတ်ကားစာရင်း မရှိသေးပါ။")
    else:
        text = "🎥 *သိမ်းဆည်းထားသော ဇာတ်ကားများ:*\n\n" + "\n".join([f"• {m}" for m in movies])
        if len(text) > 4000:
            text = text[:4000] + "\n... (more)"
        await update.message.reply_text(text, parse_mode='Markdown')

# --- Main Message Handler ---
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text:
        return
    
    text = update.message.text.strip()
    user_id = update.effective_user.id

    # 1. Auto-delete unauthorized Telegram links
    if "t.me/" in text.lower() or "telegram.me/" in text.lower():
        is_allowed = (user_id == OWNER_ID)
        if not is_allowed:
            for channel in ALLOWED_CHANNELS:
                if channel.strip() and channel.strip().lower() in text.lower():
                    is_allowed = True
                    break
        
        if not is_allowed:
            try:
                await update.message.delete()
                logger.info(f"Deleted unauthorized link from user {user_id}")
                return
            except Exception as e:
                logger.error(f"Failed to delete message: {e}")

    # 2. Movie search
    if text.startswith('/'):
        return

    movie = get_movie(text)
    if movie:
        name, link = movie
        video_link = get_setting("how_to_watch") or "သတ်မှတ်ထားခြင်းမရှိသေးပါ (Not set yet)"
        response = (
            f"🎬 *{name.upper()}*\n\n"
            f"📥 *Download Link:* {link}\n"
            f"📖 *ကြည့်နည်း Video:* {video_link}"
        )
        await update.message.reply_text(response, parse_mode='Markdown')

if __name__ == '__main__':
    init_db()
    threading.Thread(target=run_health_server, daemon=True).start()
    
    if not TOKEN:
        logger.error("TELEGRAM_TOKEN not found in environment variables!")
    else:
        app = ApplicationBuilder().token(TOKEN).build()
        
        app.add_handler(CommandHandler("start", start))
        app.add_handler(CommandHandler("help", help_cmd))
        app.add_handler(CommandHandler("add", add_cmd))
        app.add_handler(CommandHandler("delete", delete_cmd))
        app.add_handler(CommandHandler("list", list_cmd))
        app.add_handler(CommandHandler("setvideo", set_video_cmd))
        
        app.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), handle_message))
        
        logger.info("Bot is starting...")
        app.run_polling()
