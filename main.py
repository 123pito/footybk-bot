import os
import requests
from datetime import datetime, timedelta
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, ContextTypes, filters
from config import COMPETITIONS
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

# Dummy web server so Render Free Web Service stays alive
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"FootyBK Bot is alive")
    def log_message(self, *args):
        pass

def run_web():
    port = int(os.environ.get("PORT", 10000))
    HTTPServer(("0.0.0.0", port), Handler).serve_forever()

FOOTBALL_KEY = os.getenv("FOOTBALL_API_KEY")
TMDB_KEY = os.getenv("TMDB_API_KEY")
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")

HEADERS = {"X-Auth-Token": FOOTBALL_KEY}
BASE = "https://api.football-data.org/v4"

def get_standings(code):
    try:
        r = requests.get(f"{BASE}/competitions/{code}/standings", headers=HEADERS, timeout=10)
        data = r.json()
        pos = {}
        for table in data.get("standings", []):
            if table["type"] == "TOTAL":
                for row in table["table"]:
                    pos[row["team"]["name"]] = row["position"]
        return pos
    except:
        return {}

def format_schedule(matches, date_str):
    if not matches:
        return f"{date_str}\n(All times ET)\n\nNo games today in your leagues."
    lines = [f"{date_str}\n(All times ET)\n"]
    battles = []
    for m in matches:
        # Convert UTC to ET
        utc = datetime.fromisoformat(m["utcDate"].replace("Z", "+00:00"))
        et = utc - timedelta(hours=4)  # EDT, adjust to 5 in winter
        time_str = et.strftime("%-I:%M").replace(":00", ":00")
        home = m["homeTeam"]["name"]
        away = m["awayTeam"]["name"]
        comp = m["competition"]["code"]
        h_pos = a_pos = ""
        if comp in ["PL", "PD", "SA", "BL1", "FL1"]:
            standings = get_standings(comp)
            if home in standings: h_pos = f" ({standings[home]}th)"
            if away in standings: a_pos = f" ({standings[away]}th)"
            # Clean up 1st, 2nd, 3rd
            h_pos = h_pos.replace("1th", "1st").replace("2th", "2nd").replace("3th", "3rd")
            a_pos = a_pos.replace("1th", "1st").replace("2th", "2nd").replace("3th", "3rd")
        lines.append(f"**{time_str}** {home}{h_pos} vs {away}{a_pos}")
        # Best battles = both teams top 7
        if h_pos and a_pos:
            try:
                hp = int(h_pos.strip(" ()stndrh"))
                ap = int(a_pos.strip(" ()stndrh"))
                if hp <= 7 and ap <= 7:
                    battles.append(f"{home} vs {away}")
            except: pass
    if battles:
        lines.append(f"\nBest battles to spot: {', '.join(battles[:4])}.")
    return "\n".join(lines)

async def schedule(update: Update, context: ContextTypes.DEFAULT_TYPE):
    day = "today"
    if context.args and context.args[0] == "tomorrow":
        day = "tomorrow"
    target = datetime.now() + timedelta(days=1 if day=="tomorrow" else 0)
    date_str = target.strftime("%A %d %b")
    date_api = target.strftime("%Y-%m-%d")
    codes = ",".join(COMPETITIONS.keys())
    try:
        r = requests.get(f"{BASE}/matches?competitions={codes}&dateFrom={date_api}&dateTo={date_api}", headers=HEADERS, timeout=15)
        matches = r.json().get("matches", [])
        matches = sorted(matches, key=lambda x: x["utcDate"])
        await update.message.reply_text(format_schedule(matches, date_str), parse_mode="Markdown")
    except Exception as e:
        await update.message.reply_text("Couldn't fetch schedule, try again in a minute.")

async def table_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    code = (context.args[0].upper() if context.args else "PL")
    try:
        r = requests.get(f"{BASE}/competitions/{code}/standings", headers=HEADERS, timeout=10)
        data = r.json()
        lines = [f"**{COMPETITIONS.get(code, code)} Table**\n"]
        for row in data["standings"][0]["table"][:6]:
            lines.append(f"{row['position']}. {row['team']['name']} - {row['points']} pts")
        lines.append("...")
        for row in data["standings"][0]["table"][-3:]:
            lines.append(f"{row['position']}. {row['team']['name']} - {row['points']} pts")
        await update.message.reply_text("\n".join(lines), parse_mode="Markdown")
    except:
        await update.message.reply_text("Use /table PL, PD, SA, BL1, FL1")

async def live(update: Update, context: ContextTypes.DEFAULT_TYPE):
    codes = ",".join(COMPETITIONS.keys())
    try:
        r = requests.get(f"{BASE}/matches?competitions={codes}&status=LIVE", headers=HEADERS, timeout=10)
        matches = r.json().get("matches", [])
        if not matches:
            await update.message.reply_text("No live games right now.")
            return
        lines = ["**LIVE NOW**\n"]
        for m in matches:
            score = m["score"]["fullTime"]
            lines.append(f"{m['homeTeam']['name']} {score['home']} - {score['away']} {m['awayTeam']['name']} ({m['minute'] if 'minute' in m else ''})")
        await update.message.reply_text("\n".join(lines), parse_mode="Markdown")
    except:
        await update.message.reply_text("Couldn't get live scores.")

async def next_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Type a team name, e.g. /next Arsenal — coming in v1.1, we need team search first. For now use /schedule")

async def poster(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = " ".join(context.args)
    if not query:
        await update.message.reply_text("Use: /poster Dune")
        return
    r = requests.get(f"https://api.themoviedb.org/3/search/movie?api_key={TMDB_KEY}&query={query}")
    results = r.json().get("results", [])
    if not results:
        await update.message.reply_text("No movie found.")
        return
    m = results[0]
    poster_url = f"https://image.tmdb.org/t/p/w500{m['poster_path']}" if m.get("poster_path") else None
    caption = f"**{m['title']}** ({m.get('release_date','')[:4]})\n⭐ {m.get('vote_average')} / 10\n{m.get('overview','')[:200]}..."
    if poster_url:
        await update.message.reply_photo(poster_url, caption=caption, parse_mode="Markdown")
    else:
        await update.message.reply_text(caption, parse_mode="Markdown")

async def song(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = " ".join(context.args)
    if not query:
        await update.message.reply_text("Use: /song Kendrick - Not Like Us")
        return
    r = requests.get(f"https://itunes.apple.com/search?term={query}&media=music&limit=1")
    results = r.json().get("results", [])
    if not results:
        await update.message.reply_text("No song found.")
        return
    s = results[0]
    await update.message.reply_text(f"🎵 **{s['trackName']}** - {s['artistName']}\n{s['trackViewUrl']}\nPreview: {s.get('previewUrl','')}", parse_mode="Markdown")

async def sticker(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Reply to a photo with /sticker — sticker conversion coming in the next build. For now send a photo and I'll test it with you.")

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("FootyBK Bot is live! Try:\n/schedule\n/table PL\n/live\n/poster Dune\n/song Bad Bunny - DTMF")

def main():
    threading.Thread(target=run_web, daemon=True).start()
    app = Application.builder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("schedule", schedule))
    app.add_handler(CommandHandler("table", table_cmd))
    app.add_handler(CommandHandler("live", live))
    app.add_handler(CommandHandler("next", next_cmd))
    app.add_handler(CommandHandler("poster", poster))
    app.add_handler(CommandHandler("song", song))
    app.add_handler(CommandHandler("sticker", sticker))
    app.run_polling()

if __name__ == "__main__":
    main()
