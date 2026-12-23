import os
import io
import requests
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from datetime import datetime, timedelta
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes
from config import COMPETITIONS
from PIL import Image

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

def find_team(query):
    q = query.lower().strip()
    nick = {"man city": "manchester city", "man utd": "manchester united", "man united": "manchester united", "spurs": "tottenham", "real": "real madrid", "barca": "barcelona", "bayern": "bayern munich", "psg": "paris saint-germain", "juve": "juventus", "inter": "inter", "milan": "milan", "atletico": "atlético madrid", "atleti": "atlético madrid"}
    if q in nick:
        q = nick[q]
    best = None
    for code in ["PL", "PD", "SA", "BL1", "FL1", "CL"]:
        try:
            r = requests.get(f"{BASE}/competitions/{code}/teams", headers=HEADERS, timeout=10)
            teams = r.json().get("teams", [])
            for t in teams:
                name = t["name"].lower()
                short = (t.get("shortName") or "").lower()
                tla = (t.get("tla") or "").lower()
                if q == name or q == short or q == tla:
                    return t
                if not best and (q in name or q in short):
                    best = t
        except:
            pass
    return best

async def next_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = " ".join(context.args).strip()
    if not query:
        await update.message.reply_text("Use: /next Arsenal  or  /next Real Madrid")
        return
    try:
        team = find_team(query)
        if not team:
            await update.message.reply_text(f"Couldn't find a team called '{query}'. Try full name, e.g. /next Arsenal, /next Barcelona")
            return
        team_id = team["id"]
        team_name = team["name"]
        today = datetime.now()
        date_from = today.strftime("%Y-%m-%d")
        date_to = (today + timedelta(days=30)).strftime("%Y-%m-%d")
        all_next = []
        for code in SCHEDULE_CODES:
            try:
                r = requests.get(f"{BASE}/competitions/{code}/matches?dateFrom={date_from}&dateTo={date_to}&status=SCHEDULED", headers=HEADERS, timeout=10)
                for m in r.json().get("matches", []):
                    if m["homeTeam"]["id"] == team_id or m["awayTeam"]["id"] == team_id:
                        all_next.append(m)
            except:
                pass
        all_next = sorted(all_next, key=lambda x: x["utcDate"])
        if not all_next:
            await update.message.reply_text(f"No upcoming games found for {team_name}.")
            return
        lines = [f"<b>Next for {team_name}</b>\n"]
        for m in all_next[:3]:
            utc = datetime.fromisoformat(m["utcDate"].replace("Z", "+00:00"))
            et = utc - timedelta(hours=5)
            date_str = et.strftime("%a %d %b")
            time_str = et.strftime("%-I:%M %p")
            comp = m["competition"]["name"]
            lines.append(f"<b>{date_str}</b> - {time_str} ET\n{m['homeTeam']['name']} vs {m['awayTeam']['name']} ({comp})")
            lines.append("")
        await update.message.reply_text("\n".join(lines).strip(), parse_mode="HTML")
    except Exception as e:
        await update.message.reply_text("Couldn't fetch next games, try again in a minute.")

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
    msg = update.message
    # Must reply to a photo
    target = msg.reply_to_message
    if not target or not target.photo:
        await msg.reply_text("Reply to a photo with /sticker - like this:\n1. Long-press a photo\n2. Reply\n3. Type /sticker")
        return
    try:
        # Get biggest version of the photo
        photo = target.photo[-1]
        file = await context.bot.get_file(photo.file_id)
        data = io.BytesIO()
        await file.download_to_memory(data)
        data.seek(0)
        img = Image.open(data).convert("RGBA")
        # Resize to fit inside 512x512, keep ratio
        img.thumbnail((512, 512), Image.LANCZOS)
        # Paste onto 512x512 transparent canvas so Telegram accepts it as sticker
        canvas = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
        x = (512 - img.width) // 2
        y = (512 - img.height) // 2
        canvas.paste(img, (x, y), img)
        out = io.BytesIO()
        canvas.save(out, format="WEBP")
        out.seek(0)
        out.name = "sticker.webp"
        await msg.reply_sticker(sticker=out)
    except Exception as e:
        await msg.reply_text("Couldn't make that sticker, try a different photo.")

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("FootyBK Bot is live! Try:\n/schedule\n/table PL\n/live\n/next Arsenal\n/poster Dune\n/song Bad Bunny - DTMF\nReply to a photo with /sticker")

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
