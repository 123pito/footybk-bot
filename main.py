import os
import requests
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from datetime import datetime, timedelta
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes
from config import COMPETITIONS

FOOTBALL_KEY = os.getenv("FOOTBALL_API_KEY")
TMDB_KEY = os.getenv("TMDB_API_KEY")
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
HEADERS = {"X-Auth-Token": FOOTBALL_KEY}
BASE = "https://api.football-data.org/v4"
SCHEDULE_CODES = ["PL", "PD", "SA", "BL1", "FL1", "CL", "EL", "ECL"]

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

def get_matches_for_date(date_api):
    all_matches = []
    for code in SCHEDULE_CODES:
        try:
            r = requests.get(f"{BASE}/competitions/{code}/matches?dateFrom={date_api}&dateTo={date_api}", headers=HEADERS, timeout=10)
            data = r.json()
            all_matches.extend(data.get("matches", []))
        except:
            pass
    all_matches = sorted(all_matches, key=lambda x: x["utcDate"])
    return all_matches

def format_schedule(matches, date_str):
    if not matches:
        return f"{date_str}\n(All times ET)\n\nNo games on {date_str} in your leagues."
    lines = [f"{date_str}\n(All times ET)\n"]
    battles = []
    for m in matches:
        utc = datetime.fromisoformat(m["utcDate"].replace("Z", "+00:00"))
        et = utc - timedelta(hours=5)
        time_str = et.strftime("%-I:%M")
        home = m["homeTeam"]["name"]
        away = m["awayTeam"]["name"]
        comp = m["competition"]["code"]
        h_pos = a_pos = ""
        if comp in ["PL", "PD", "SA", "BL1", "FL1"]:
            standings = get_standings(comp)
            if home in standings: h_pos = f" ({standings[home]}th)"
            if away in standings: a_pos = f" ({standings[away]}th)"
            h_pos = h_pos.replace("1th", "1st").replace("2th", "2nd").replace("3th", "3rd")
            a_pos = a_pos.replace("1th", "1st").replace("2th", "2nd").replace("3th", "3rd")
        lines.append(f"<b>{time_str}</b> {home}{h_pos} vs {away}{a_pos}")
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
    target = datetime.now()
    if context.args:
        arg = " ".join(context.args).lower().strip()
        if arg == "tomorrow":
            target = datetime.now() + timedelta(days=1)
        elif arg == "today":
            target = datetime.now()
        else:
            parsed = None
            try:
                parsed = datetime.strptime(arg, "%Y-%m-%d")
            except:
                pass
            if not parsed:
                try:
                    clean = arg.replace("/", "-")
                    parsed = datetime.strptime(clean, "%d-%m")
                    parsed = parsed.replace(year=datetime.now().year)
                    if parsed.date() < datetime.now().date() and (datetime.now() - parsed).days > 30:
                        parsed = parsed.replace(year=datetime.now().year + 1)
                except:
                    pass
            if not parsed:
                weekdays = {"monday": 0, "mon": 0, "tuesday": 1, "tue": 1, "tues": 1, "wednesday": 2, "wed": 2, "thursday": 3, "thu": 3, "thur": 3, "thurs": 3, "friday": 4, "fri": 4, "saturday": 5, "sat": 5, "sunday": 6, "sun": 6}
                if arg in weekdays:
                    today_wd = datetime.now().weekday()
                    want_wd = weekdays[arg]
                    days_ahead = (want_wd - today_wd) % 7
                    if days_ahead == 0:
                        days_ahead = 7
                    parsed = datetime.now() + timedelta(days=days_ahead)
            if parsed:
                target = parsed
            else:
                await update.message.reply_text("Use: /schedule, /schedule tomorrow, /schedule 2026-12-27, /schedule 27-12, or /schedule saturday")
                return
    date_str = target.strftime("%A %d %b")
    date_api = target.strftime("%Y-%m-%d")
    try:
        matches = get_matches_for_date(date_api)
        await update.message.reply_text(format_schedule(matches, date_str), parse_mode="HTML")
    except Exception as e:
        await update.message.reply_text("Couldn't fetch schedule, try again in a minute.")

async def table_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    code = (context.args[0].upper() if context.args else "PL")
    try:
        r = requests.get(f"{BASE}/competitions/{code}/standings", headers=HEADERS, timeout=10)
        data = r.json()
        lines = [f"<b>{COMPETITIONS.get(code, code)} Table</b>\n"]
        for row in data["standings"][0]["table"][:6]:
            lines.append(f"{row['position']}. {row['team']['name']} - {row['points']} pts")
        lines.append("...")
        for row in data["standings"][0]["table"][-3:]:
            lines.append(f"{row['position']}. {row['team']['name']} - {row['points']} pts")
        await update.message.reply_text("\n".join(lines), parse_mode="HTML")
    except:
        await update.message.reply_text("Use /table PL, PD, SA, BL1, FL1")

async def live(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        all_live = []
        for code in SCHEDULE_CODES:
            try:
                r = requests.get(f"{BASE}/competitions/{code}/matches?status=LIVE", headers=HEADERS, timeout=10)
                all_live.extend(r.json().get("matches", []))
            except:
                pass
        if not all_live:
            await update.message.reply_text("No live games right now.")
            return
        lines = ["<b>LIVE NOW</b>\n"]
        for m in all_live:
            score = m["score"]["fullTime"]
            lines.append(f"{m['homeTeam']['name']} {score['home']} - {score['away']} {m['awayTeam']['name']}")
        await update.message.reply_text("\n".join(lines), parse_mode="HTML")
    except:
        await update.message.reply_text("Couldn't get live scores.")

async def next_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Type a team name, e.g. /next Arsenal - coming in v1.1")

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
    caption = f"<b>{m['title']}</b> ({m.get('release_date','')[:4]})\n{m.get('overview','')[:200]}..."
    if poster_url:
        await update.message.reply_photo(poster_url, caption=caption, parse_mode="HTML")
    else:
        await update.message.reply_text(caption, parse_mode="HTML")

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
    await update.message.reply_text(f"<b>{s['trackName']}</b> - {s['artistName']}\n{s['trackViewUrl']}\nPreview: {s.get('previewUrl','')}", parse_mode="HTML")

async def sticker(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Reply to a photo with /sticker - sticker conversion coming next.")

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
    main()import os
import requests
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from datetime import datetime, timedelta
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes
from config import COMPETITIONS

FOOTBALL_KEY = os.getenv("FOOTBALL_API_KEY")
TMDB_KEY = os.getenv("TMDB_API_KEY")
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
HEADERS = {"X-Auth-Token": FOOTBALL_KEY}
BASE = "https://api.football-data.org/v4"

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
        utc = datetime.fromisoformat(m["utcDate"].replace("Z", "+00:00"))
        et = utc - timedelta(hours=5)
        time_str = et.strftime("%-I:%M")
        home = m["homeTeam"]["name"]
        away = m["awayTeam"]["name"]
        comp = m["competition"]["code"]
        h_pos = a_pos = ""
        if comp in ["PL", "PD", "SA", "BL1", "FL1"]:
            standings = get_standings(comp)
            if home in standings: h_pos = f" ({standings[home]}th)"
            if away in standings: a_pos = f" ({standings[away]}th)"
            h_pos = h_pos.replace("1th", "1st").replace("2th", "2nd").replace("3th", "3rd")
            a_pos = a_pos.replace("1th", "1st").replace("2th", "2nd").replace("3th", "3rd")
        lines.append(f"<b>{time_str}</b> {home}{h_pos} vs {away}{a_pos}")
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
    # Default: today
    target = datetime.now()
    label_extra = ""

    if context.args:
        arg = " ".join(context.args).lower().strip()

        if arg == "tomorrow":
            target = datetime.now() + timedelta(days=1)

        elif arg == "today":
            target = datetime.now()

        else:
            # Try YYYY-MM-DD  e.g. 2026-12-27
            parsed = None
            try:
                parsed = datetime.strptime(arg, "%Y-%m-%d")
            except:
                pass
            # Try DD-MM  e.g. 27-12  or 27/12
            if not parsed:
                try:
                    clean = arg.replace("/", "-")
                    parsed = datetime.strptime(clean, "%d-%m")
                    parsed = parsed.replace(year=datetime.now().year)
                    # if date already passed this year, assume next year
                    if parsed.date() < datetime.now().date() and (datetime.now() - parsed).days > 30:
                        parsed = parsed.replace(year=datetime.now().year + 1)
                except:
                    pass
            # Try weekday  e.g. saturday / sat / mon
            if not parsed:
                weekdays = {"monday": 0, "mon": 0, "tuesday": 1, "tue": 1, "tues": 1, "wednesday": 2, "wed": 2, "thursday": 3, "thu": 3, "thur": 3, "thurs": 3, "friday": 4, "fri": 4, "saturday": 5, "sat": 5, "sunday": 6, "sun": 6}
                if arg in weekdays:
                    today_wd = datetime.now().weekday()
                    want_wd = weekdays[arg]
                    days_ahead = (want_wd - today_wd) % 7
                    if days_ahead == 0:
                        days_ahead = 7
                    parsed = datetime.now() + timedelta(days=days_ahead)

            if parsed:
                target = parsed
            else:
                await update.message.reply_text("Use: /schedule, /schedule tomorrow, /schedule 2026-12-27, /schedule 27-12, or /schedule saturday")
                return

    date_str = target.strftime("%A %d %b")
    date_api = target.strftime("%Y-%m-%d")
    codes = ",".join(COMPETITIONS.keys())
    try:
        r = requests.get(f"{BASE}/matches?competitions={codes}&dateFrom={date_api}&dateTo={date_api}", headers=HEADERS, timeout=15)
        matches = r.json().get("matches", [])
        matches = sorted(matches, key=lambda x: x["utcDate"])
        await update.message.reply_text(format_schedule(matches, date_str), parse_mode="HTML")
    except Exception as e:
        await update.message.reply_text("Couldn't fetch schedule, try again in a minute.")

async def table_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    code = (context.args[0].upper() if context.args else "PL")
    try:
        r = requests.get(f"{BASE}/competitions/{code}/standings", headers=HEADERS, timeout=10)
        data = r.json()
        lines = [f"<b>{COMPETITIONS.get(code, code)} Table</b>\n"]
        for row in data["standings"][0]["table"][:6]:
            lines.append(f"{row['position']}. {row['team']['name']} - {row['points']} pts")
        lines.append("...")
        for row in data["standings"][0]["table"][-3:]:
            lines.append(f"{row['position']}. {row['team']['name']} - {row['points']} pts")
        await update.message.reply_text("\n".join(lines), parse_mode="HTML")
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
        lines = ["<b>LIVE NOW</b>\n"]
        for m in matches:
            score = m["score"]["fullTime"]
            lines.append(f"{m['homeTeam']['name']} {score['home']} - {score['away']} {m['awayTeam']['name']}")
        await update.message.reply_text("\n".join(lines), parse_mode="HTML")
    except:
        await update.message.reply_text("Couldn't get live scores.")

async def next_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Type a team name, e.g. /next Arsenal - coming in v1.1")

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
    caption = f"<b>{m['title']}</b> ({m.get('release_date','')[:4]})\n{m.get('overview','')[:200]}..."
    if poster_url:
        await update.message.reply_photo(poster_url, caption=caption, parse_mode="HTML")
    else:
        await update.message.reply_text(caption, parse_mode="HTML")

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
    await update.message.reply_text(f"<b>{s['trackName']}</b> - {s['artistName']}\n{s['trackViewUrl']}\nPreview: {s.get('previewUrl','')}", parse_mode="HTML")

async def sticker(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Reply to a photo with /sticker - sticker conversion coming next.")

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
