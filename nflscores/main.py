from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import aiohttp
from PIL import Image, ImageDraw, ImageFont
from pydartsnut import Dartsnut

REFRESH_INTERVAL_SECONDS = 60 * 30
DEFAULT_LOCATION = """
{
    "name": "Hongkong",
    "lat": 22.302711,
    "lng": 114.177216,
    "timezone": "Asia/Hong_Kong"
}
"""
LEAGUE_DISPLAY = "NFL"
LEAGUE_DISPLAY_OFFSET = -4
SPORT = "football"
LEAGUE = "nfl"
API = f"https://site.api.espn.com/apis/site/v2/sports/{SPORT}/{LEAGUE}/scoreboard"

SHORTENED_WORDS = {
    " PM": "P",
    " AM": "A",
    " - ": " ",
    " / ": " ",
    " of": "",
    "Postponed": "PPD",
    "Overtime": "OT",
    "1st Half": "1H",
    "2nd Half": "2H",
    "1st Quarter": "Q1",
    "2nd Quarter": "Q2",
    "3rd Quarter": "Q3",
    "4th Quarter": "Q4",
}

ALT_COLOR = {
    "LAC": "#1281c4",
    "LAR": "#003594",
    "MIA": "#008E97",
    "NO": "#000000",
    "SEA": "#002244",
    "TB": "#34302B",
    "TEN": "#0C2340",
    "AFC": "#CD1126",
    "NFC": "#003B66",
}


# --- Initialization ---
dartsnut = Dartsnut()

widget_params = dartsnut.widget_params
selected_team = widget_params.get("selectedTeam") or "all"
display_type = widget_params.get("displayType") or "colors"
display_top = widget_params.get("displayTop") or "league"
pregame_display = widget_params.get("pregameDisplay") or "record"
time_color_hex = widget_params.get("displayTimeColor") or "#FFA500"
rotation_speed_raw = widget_params.get("rotationSpeed") or "5"
try:
    rotation_speed = int(rotation_speed_raw) if rotation_speed_raw else 5
except (ValueError, TypeError):
    rotation_speed = 5
location_param = widget_params.get("location")
if location_param is None:
    location_param = DEFAULT_LOCATION

# Handle both dict (from conf.json) and string formats
if isinstance(location_param, dict):
    loc = location_param
elif isinstance(location_param, str):
    try:
        loc = json.loads(location_param)
    except json.JSONDecodeError:
        loc = json.loads(DEFAULT_LOCATION)
else:
    loc = json.loads(DEFAULT_LOCATION)

timezone_name = loc.get("timezone", "Asia/Hong_Kong")

try:
    tz = ZoneInfo(timezone_name)
except Exception:
    tz = ZoneInfo("Asia/Hong_Kong")


# --- Resources ---
CANVAS_SIZE = (64, 32)
current_image = Image.new("RGB", CANVAS_SIZE, (0, 0, 0))
draw = ImageDraw.Draw(current_image)


def load_font(path: str, size: int = None):
    try:
        if path.endswith(".pil"):
            return ImageFont.load(path)
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


font_small = load_font("5x8.pil")
font_medium = load_font("5x8.pil")


# --- Helpers ---
def hex_to_rgb(hex_color: str, fallback=(34, 34, 34)):
    if not hex_color:
        return fallback
    color = hex_color.strip().lstrip("#")
    if len(color) not in (3, 6):
        return fallback
    if len(color) == 3:
        color = "".join([c * 2 for c in color])
    try:
        r = int(color[0:2], 16)
        g = int(color[2:4], 16)
        b = int(color[4:6], 16)
        return (r, g, b)
    except ValueError:
        return fallback


def pick_text_color(rgb):
    if sum(rgb) / 3 > 160:
        return (0, 0, 0)
    return (255, 255, 255)


def shorten_text(text: str) -> str:
    if not text:
        return ""
    for needle, replacement in SHORTENED_WORDS.items():
        text = text.replace(needle, replacement)
    if len(text) > 8:
        return text[:8]
    return text


def measure_text(text: str, font: ImageFont.ImageFont) -> float:
    if hasattr(font, "getlength"):
        return font.getlength(text)
    width, _ = font.getsize(text)
    return width


def get_record_text(record: str) -> str:
    if not record:
        return ""
    if len(record) > 6:
        return record[:5] + "_"
    return record


def get_background_color(team_abbrev: str, color_hex: str) -> str:
    if display_type in {"black", "retro"}:
        return "#222222"
    alt = ALT_COLOR.get(team_abbrev)
    if alt:
        return alt
    color = (
        f"#{color_hex}" if color_hex and not color_hex.startswith("#") else color_hex
    )
    if not color or color.lower() in {"#ffffff", "#000000"}:
        return "#222222"
    return color


def parse_datetime(dt_str: str) -> datetime | None:
    if not dt_str:
        return None
    try:
        return datetime.fromisoformat(dt_str.replace("Z", "+00:00")).astimezone(tz)
    except ValueError:
        return None


def pick_score_display(team: dict, game_state: str, odds: dict | None) -> str:
    if game_state == "pre":
        if pregame_display == "odds" and odds:
            return odds.get(team["homeAway"], "") or ""
        if pregame_display == "record":
            return get_record_text(team.get("record", "0-0"))
        return ""
    return team.get("score", "")


def build_team_payload(team_data: dict) -> dict:
    team = team_data.get("team", {})
    abbr = team.get("abbreviation", "")[:3]
    color_hex = team.get("color", "000000")
    bg_hex = get_background_color(abbr, color_hex)
    bg_rgb = hex_to_rgb(bg_hex)
    text_color = pick_text_color(bg_rgb)
    records = team_data.get("records") or []
    record = records[0]["summary"] if records else "0-0"
    return {
        "abbr": abbr,
        "short_name": team.get("shortDisplayName", abbr),
        "score": team_data.get("score", ""),
        "record": record,
        "bg": bg_rgb,
        "text": text_color,
        "score_color": text_color,
        "homeAway": team_data.get("homeAway", ""),
    }


def build_odds_map(
    detail: str | None, over_under: str | None, home_abbr: str, away_abbr: str
) -> dict:
    odds = {}
    if not detail:
        return odds
    if detail == "EVEN":
        odds["home"] = "EVEN"
        odds["away"] = over_under or ""
        return odds
    parts = detail.split(" ")
    if len(parts) < 2:
        return odds
    favorite = parts[0]
    number = parts[1]
    if favorite == home_abbr:
        odds["home"] = number
        odds["away"] = over_under or ""
    elif favorite == away_abbr:
        odds["away"] = number
        odds["home"] = over_under or ""
    return odds


def process_event(event: dict) -> dict:
    competition = event["competitions"][0]
    home_comp = competition["competitors"][0]
    away_comp = competition["competitors"][1]

    odds_data = {}
    if competition.get("odds"):
        odds_entry = competition["odds"][0]
        detail = odds_entry.get("details")
        over_under = odds_entry.get("overUnder")
        odds_data = build_odds_map(
            detail,
            str(over_under) if over_under else None,
            home_comp["team"]["abbreviation"],
            away_comp["team"]["abbreviation"],
        )
    status = event["status"]["type"]
    state = status.get("state", "").lower()
    short_detail = status.get("shortDetail") or status.get("detail") or ""
    if state == "pre":
        start_time = parse_datetime(event.get("date"))
        if start_time:
            short_detail = start_time.strftime("%b %d %I:%M%p").replace(" 0", " ")
    if state == "post" and short_detail.lower().startswith("final"):
        short_detail = short_detail.replace("Final", "F")
    home_team = build_team_payload(home_comp)
    away_team = build_team_payload(away_comp)

    if state == "post":
        try:
            home_score = int(home_team["score"] or 0)
            away_score = int(away_team["score"] or 0)
            if home_score > away_score:
                home_team["score_color"] = (255, 255, 0)
            elif away_score > home_score:
                away_team["score_color"] = (255, 255, 0)
        except ValueError:
            pass

    return {
        "id": event.get("id"),
        "state": state,
        "status_text": short_detail,
        "home": home_team,
        "away": away_team,
        "odds": odds_data,
    }


time_color = hex_to_rgb(time_color_hex, (255, 165, 0))

state = {
    "games": [],
    "current_index": 0,
    "last_rotation": time.time(),
}


async def fetch_scores(session: aiohttp.ClientSession) -> list[dict]:
    async with session.get(API, timeout=10) as response:
        response.raise_for_status()
        data = await response.json()
    events = data.get("events", [])
    games = []
    seen_ids = set()  # Track game IDs to avoid duplicates
    for event in events:
        try:
            game = process_event(event)
            # Skip if we've already seen this game ID
            game_id = game.get("id")
            if game_id and game_id in seen_ids:
                continue
            seen_ids.add(game_id)
            games.append(game)
        except (KeyError, IndexError):
            continue
    if selected_team and selected_team.lower() != "all":
        upper_team = selected_team.upper()
        games = [
            g
            for g in games
            if g["home"]["abbr"] == upper_team or g["away"]["abbr"] == upper_team
        ]
    return games


async def refresh_scores(session: aiohttp.ClientSession) -> None:
    """Fetch and update scoreboard state."""
    try:
        games = await fetch_scores(session)
        state["games"] = games
        if games:
            state["current_index"] = state["current_index"] % len(games)
        else:
            state["current_index"] = 0
    except Exception as exc:
        print(f"Error fetching NFL scores: {exc}")


async def update_scores_loop(session: aiohttp.ClientSession):
    while dartsnut.running:
        await asyncio.sleep(REFRESH_INTERVAL_SECONDS)
        await refresh_scores(session)


def header_texts(now: datetime, game: dict) -> tuple[str, str]:
    if display_top == "time":
        left = now.strftime("%I:%M").lstrip("0") or now.strftime("%H:%M")
        right = shorten_text(game["status_text"])
    elif display_top == "gameinfo":
        left = shorten_text(game["status_text"])
        right = ""
    else:
        left = LEAGUE_DISPLAY
        right = shorten_text(game["status_text"])
    if not left:
        left = LEAGUE_DISPLAY
    return left, right


def render_team_row(start_y: int, team: dict, game_state: str, odds: dict | None):
    draw.rectangle((0, start_y, 63, start_y + 9), fill=team["bg"])
    draw.text((1, start_y + 1), team["abbr"], font=font_medium, fill=team["text"])
    score_text = pick_score_display(team, game_state, odds) or ""
    text_width = measure_text(score_text, font_medium)
    text_x = max(34, int(62 - text_width))
    draw.text(
        (text_x, start_y + 1), score_text, font=font_medium, fill=team["score_color"]
    )


def render_game(game: dict):
    draw.rectangle((0, 0, 63, 31), fill=(0, 0, 0))
    now = datetime.now(tz)
    left_text, right_text = header_texts(now, game)
    draw.rectangle((0, 0, 63, 7), fill=(0, 0, 0))
    draw.text((1, 2), left_text, font=font_small, fill=time_color)
    if right_text:
        right_width = measure_text(right_text, font_small)
        draw.text(
            (63 - right_width, 2), right_text, font=font_small, fill=(255, 255, 255)
        )
    render_team_row(12, game["away"], game["state"], game["odds"])
    render_team_row(22, game["home"], game["state"], game["odds"])


def render_no_games():
    draw.rectangle((0, 0, 63, 31), fill=(0, 0, 0))
    draw.text((8, 8), "NFL", font=font_small, fill=time_color)
    draw.text((8, 18), "NO DATA", font=font_medium, fill=(255, 255, 255))


def render_frame():
    games = state["games"]
    if not games:
        render_no_games()
    else:
        now = time.time()
        if now - state["last_rotation"] >= rotation_speed:
            state["current_index"] = (state["current_index"] + 1) % len(games)
            state["last_rotation"] = now
        game = games[state["current_index"]]
        render_game(game)
    dartsnut.update_frame_buffer(current_image)


async def render_loop():
    while dartsnut.running:
        try:
            render_frame()
        except Exception as exc:
            print(f"Render error: {exc}")
        await asyncio.sleep(0.1)


async def main():
    if not dartsnut.running:
        return
    timeout = aiohttp.ClientTimeout(total=10)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        await refresh_scores(session)
        render_frame()
        await asyncio.gather(update_scores_loop(session), render_loop())


if __name__ == "__main__":
    asyncio.run(main())
