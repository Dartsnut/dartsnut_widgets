from __future__ import annotations

import asyncio
import io
import json
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import aiohttp
from PIL import Image, ImageDraw, ImageFont
from pydartsnut import Dartsnut

REFRESH_INTERVAL_SECONDS = 60 * 30
DEFAULT_LOCATION = """
{
    "name": "Shenzhen, Guangdong, China",
    "lat": "22.546",
    "lng": "114.116",
    "timezone": "Asia/Shanghai"
}
"""
LEAGUE_DISPLAY = "NBA"
LEAGUE_DISPLAY_OFFSET = -4
SPORT = "basketball"
LEAGUE = "nba"
API = f"https://site.api.espn.com/apis/site/v2/sports/{SPORT}/{LEAGUE}/scoreboard"

SHORTENED_WORDS = {
    " PM": "P",
    " AM": "A",
    " Wins": "",
    " wins": "",
    " Win": "",
    " win": "",
    " Leads": "",
    " leads": "",
    " Lead": "",
    " lead": "",
    " Series": "",
    " series": "",
    " Tied": "",
    " tied": "",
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
    "GS": "#1D428A",
}

ALT_LOGO = {
    "HOU": "https://b.fssta.com/uploads/application/nba/team-logos/Rockets-alternate.png",
    "PHI": "https://b.fssta.com/uploads/application/nba/team-logos/76ers.png",
    "TOR": "https://b.fssta.com/uploads/application/nba/team-logos/Raptors-alternate.png",
}

MAGNIFY_LOGO = {
    "BOS": 18,
    "CHA": 18,
    "DEN": 14,
    "LAL": 18,
    "MIL": 18,
    "NO": 24,
    "NY": 18,
    "OKC": 24,
    "ORL": 18,
    "PHX": 18,
    "PHI": 14,
    "SA": 18,
    "TOR": 13,
    "WSH": 14,
}

# Scaled for 128x128 - each game section is 64 pixels tall
LOGO_SIZE_HORIZONTAL = 40
LOGO_SIZE_LOGO_ROW = 40
# For top game (y offset 0)
ROW_AWAY_Y_TOP = 16
ROW_HOME_Y_TOP = 40
# For bottom game (y offset 64)
ROW_AWAY_Y_BOTTOM = 80
ROW_HOME_Y_BOTTOM = 104
ROW_HEIGHT = 24
ROW_TEXT_OFFSET = 3
ROW_SCORE_TEXT_OFFSET = 7
GAME_SECTION_HEIGHT = 64

# Layout constants
PADDING_LEFT = 2
PADDING_RIGHT = 4
PADDING_TOP_DATE = 4
DATE_ROW_HEIGHT = 14
DATE_ROW_BOTTOM = 18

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

timezone_name = loc.get("timezone", "Asia/Shanghai")
try:
    tz = ZoneInfo(timezone_name)
except Exception:
    tz = ZoneInfo("Asia/Shanghai")

# --- Resources ---
CANVAS_SIZE = (128, 128)
current_image = Image.new("RGB", CANVAS_SIZE, (0, 0, 0))
draw = ImageDraw.Draw(current_image)

# Logo cache
logo_cache: dict[str, Image.Image] = {}


# --- Font Loading ---
def load_font(font_name: str) -> ImageFont.ImageFont:
    font_path = f"./{font_name}.pil"
    try:
        return ImageFont.load(font_path)
    except OSError:
        return ImageFont.load_default()


font_primary = load_font("Dina_r400-6")


# --- Helper Functions ---
def hex_to_rgb(hex_color: str, fallback=(34, 34, 34)) -> tuple[int, int, int]:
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


def pick_text_color(rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    if sum(rgb) / 3 > 160:
        return (0, 0, 0)
    return (255, 255, 255)


def measure_text(text: str, font: ImageFont.ImageFont) -> float:
    if hasattr(font, "getlength"):
        return font.getlength(text)
    bbox = font.getbbox(text)
    return bbox[2] - bbox[0]


def get_record(record: str) -> str:
    if not record:
        return ""
    if len(record) > 6:
        return record[:5] + "_"
    return record


def get_team_name(name: str) -> str:
    if len(name) > 9:
        return (name[:8] + "_").upper()
    return name.upper()


def get_background_color(team: str, display_type: str, color: str) -> str:
    if display_type in {"black", "retro"}:
        return "#222"
    usealt = ALT_COLOR.get(team)
    if usealt:
        return usealt
    color_hex = f"#{color}" if color and not color.startswith("#") else color
    if not color_hex or color_hex.lower() in {"#ffffff", "#000000"}:
        return "#222"
    return color_hex


def get_logo_size(team: str, reduction: int = 0) -> int:
    base_size = MAGNIFY_LOGO.get(team, 32)
    size = max(24, base_size - reduction)
    return size


async def get_logo_type(
    session: aiohttp.ClientSession, team: str, logo_url: str
) -> Image.Image | None:
    cache_key = f"{team}:{logo_url}"
    if cache_key in logo_cache:
        return logo_cache[cache_key]

    usealt = ALT_LOGO.get(team)
    if usealt:
        url = usealt
    else:
        url = logo_url.replace("500/scoreboard", "500-dark/scoreboard")
        if "https://a.espncdn.com/" in url:
            url = url.replace(
                "https://a.espncdn.com/", "https://a.espncdn.com/combiner/i?img="
            )
        url = url + "&h=50&w=50"

    try:
        async with session.get(
            url, timeout=aiohttp.ClientTimeout(total=10)
        ) as response:
            if response.status == 200:
                img_data = await response.read()
                img = Image.open(io.BytesIO(img_data)).convert("RGBA")
                logo_cache[cache_key] = img
                return img
    except Exception:
        pass

    # Return transparent placeholder
    try:
        async with session.get(
            "https://i.ibb.co/5LMp8T1/transparent.png",
            timeout=aiohttp.ClientTimeout(total=10),
        ) as response:
            if response.status == 200:
                img_data = await response.read()
                img = Image.open(io.BytesIO(img_data)).convert("RGBA")
                return img
    except Exception:
        pass

    return None


def get_shortened_display(text: str) -> str:
    if len(text) > 8:
        text = text.replace("Final", "F").replace("Game ", "G")
    for needle, replacement in SHORTENED_WORDS.items():
        text = text.replace(needle, replacement)
    return text


def get_odds(the_odds: str, the_ou: str, team: str, homeaway: str) -> str:
    if the_odds == "EVEN" and homeaway == "home":
        return "EVEN"
    odds_array = the_odds.split(" ")
    if len(odds_array) >= 2 and odds_array[0] == team:
        return odds_array[1]
    return the_ou or ""


# --- Layout Helper Functions ---
def get_date_colors() -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    """Get border and text colors for date column based on display type."""
    border_color = hex_to_rgb(
        "#345252" if display_type == "stadium" else "#000", (0, 0, 0)
    )
    text_color = hex_to_rgb(
        "#ffe065" if display_type == "retro" else time_color_hex, (255, 165, 0)
    )
    return border_color, text_color


def render_logo_at_position(
    logo: Image.Image | None, size: int, x: int, y: int
) -> None:
    """Render a logo at the specified position with the given size."""
    if logo:
        logo_resized = logo.resize((size, size), Image.Resampling.LANCZOS)
        current_image.paste(
            logo_resized,
            (x, y),
            logo_resized if logo_resized.mode == "RGBA" else None,
        )


def render_score_text(
    text: str, x: int, y: int, color: tuple[int, int, int], align: str = "left"
) -> None:
    """Render score text with optional alignment."""
    text_width = measure_text(text, font_primary)
    if align == "right":
        x = x - text_width
    elif align == "center":
        x = x - text_width // 2
    draw.text((x, y), text, font=font_primary, fill=color)


# --- Data Fetching and Processing ---
time_color = hex_to_rgb(time_color_hex, (255, 165, 0))

state = {
    "games": [],
    "current_index": 0,
    "last_rotation": time.time(),
}


def process_event(event: dict) -> dict | None:
    try:
        competition = event["competitions"][0]
        home_comp = competition["competitors"][0]
        away_comp = competition["competitors"][1]

        home_team = home_comp["team"]
        away_team = away_comp["team"]

        home_abbr = home_team.get("abbreviation", "")[:3]
        away_abbr = away_team.get("abbreviation", "")[:3]

        home_color_hex = home_team.get("color", "000000")
        away_color_hex = away_team.get("color", "000000")

        home_bg = get_background_color(home_abbr, display_type, home_color_hex)
        away_bg = get_background_color(away_abbr, display_type, away_color_hex)

        home_logo_url = home_team.get(
            "logo", "https://i.ibb.co/5LMp8T1/transparent.png"
        )
        away_logo_url = away_team.get(
            "logo", "https://i.ibb.co/5LMp8T1/transparent.png"
        )

        status = event["status"]["type"]
        game_state = status.get("state", "").lower()
        short_detail = status.get("shortDetail") or status.get("detail") or ""

        home_score = ""
        away_score = ""
        game_time = ""
        home_score_color = "#fff"
        away_score_color = "#fff"

        if game_state == "pre":
            game_time = event.get("date", "")
            if game_time:
                try:
                    dt = datetime.fromisoformat(
                        game_time.replace("Z", "+00:00")
                    ).astimezone(tz)
                    now_local = datetime.now(tz)
                    if dt.date() != now_local.date():
                        game_time = dt.strftime("%b %d")
                    else:
                        game_time = dt.strftime("%I:%M %p").lstrip("0")
                except Exception:
                    pass

            if pregame_display == "odds":
                odds_data = competition.get("odds")
                if odds_data and len(odds_data) > 0:
                    odds_entry = odds_data[0]
                    the_odds = odds_entry.get("details", "")
                    the_ou = str(odds_entry.get("overUnder", ""))
                    home_score = get_odds(the_odds, the_ou, home_abbr, "home")
                    away_score = get_odds(the_odds, the_ou, away_abbr, "away")
            elif pregame_display == "record":
                series = competition.get("series")
                if series:
                    home_wins = series["competitors"][0].get("wins", 0)
                    away_wins = series["competitors"][1].get("wins", 0)
                    home_score = f"{home_wins}-{away_wins}"
                    away_score = f"{away_wins}-{home_wins}"
                else:
                    home_records = home_comp.get("records", [])
                    away_records = away_comp.get("records", [])
                    if home_records and len(home_records) > 0:
                        home_score = home_records[0].get("summary", "0-0")
                    else:
                        home_score = "0-0"
                    if away_records and len(away_records) > 0:
                        away_score = away_records[0].get("summary", "0-0")
                    else:
                        away_score = "0-0"

        elif game_state == "in":
            game_time = short_detail
            home_score = str(home_comp.get("score", ""))
            away_score = str(away_comp.get("score", ""))
            home_score_color = "#fff"
            away_score_color = "#fff"

        elif game_state == "post":
            game_time = short_detail
            game_name = status.get("name", "")
            series = competition.get("series")
            if series:
                series_summary = series.get("summary", "")
                game_time = series_summary.replace("series ", "")
            notes = competition.get("notes", [])
            if notes and len(notes) > 0 and not series:
                headline = notes[0].get("headline", "")
                if " - " in headline:
                    parts = headline.split(" - ")
                    if len(parts) > 1:
                        game_time = f"{parts[1]} / {game_time}"

            if game_name == "STATUS_POSTPONED":
                home_score = ""
                away_score = ""
                game_time = "Postponed"
            else:
                home_score = str(home_comp.get("score", ""))
                away_score = str(away_comp.get("score", ""))
                try:
                    home_int = int(home_score) if home_score else 0
                    away_int = int(away_score) if away_score else 0
                    if home_int > away_int:
                        home_score_color = "#ff0"
                        away_score_color = "#fffc"
                    elif away_int > home_int:
                        home_score_color = "#fffc"
                        away_score_color = "#ff0"
                    else:
                        home_score_color = "#fff"
                        away_score_color = "#fff"
                except ValueError:
                    home_score_color = "#fff"
                    away_score_color = "#fff"

        return {
            "id": event.get("id"),
            "state": game_state,
            "status_text": game_time,
            "home": {
                "abbr": home_abbr,
                "name": home_team.get("shortDisplayName", home_abbr),
                "score": home_score,
                "score_color": hex_to_rgb(home_score_color, (255, 255, 255)),
                "bg": hex_to_rgb(home_bg, (34, 34, 34)),
                "text": pick_text_color(hex_to_rgb(home_bg, (34, 34, 34))),
                "logo_url": home_logo_url,
            },
            "away": {
                "abbr": away_abbr,
                "name": away_team.get("shortDisplayName", away_abbr),
                "score": away_score,
                "score_color": hex_to_rgb(away_score_color, (255, 255, 255)),
                "bg": hex_to_rgb(away_bg, (34, 34, 34)),
                "text": pick_text_color(hex_to_rgb(away_bg, (34, 34, 34))),
                "logo_url": away_logo_url,
            },
        }
    except (KeyError, IndexError, ValueError) as e:
        print(f"Error processing event: {e}")
        return None


async def fetch_scores(session: aiohttp.ClientSession) -> list[dict]:
    now = datetime.now(tz)
    date_past = now - timedelta(days=1)
    date_future = now + timedelta(days=6)

    if selected_team and selected_team.lower() != "all":
        date_str = (
            f"&dates={date_past.strftime('%Y%m%d')}-{date_future.strftime('%Y%m%d')}"
        )
        url = f"{API}?limit=100{date_str}"
    else:
        url = f"{API}?limit=100"

    try:
        async with session.get(
            url, timeout=aiohttp.ClientTimeout(total=10)
        ) as response:
            response.raise_for_status()
            data = await response.json()

        events = data.get("events", [])
        games = []
        game_count = 0
        seen_ids = set()  # Track game IDs to avoid duplicates

        for event in events:
            game = process_event(event)
            if not game:
                continue

            # Skip if we've already seen this game ID
            game_id = game.get("id")
            if game_id and game_id in seen_ids:
                continue
            seen_ids.add(game_id)

            if selected_team and selected_team.upper() != "ALL":
                team_upper = selected_team.upper()
                if (
                    game["home"]["abbr"] == team_upper
                    or game["away"]["abbr"] == team_upper
                ):
                    if game["state"] == "post":
                        games.append(game)
                    elif game_count == 0:
                        if game["state"] == "in":
                            games.clear()
                        games.append(game)
                        game_count += 1
            else:
                games.append(game)

        return games
    except Exception as e:
        print(f"Error fetching NBA scores: {e}")
        return []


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
        print(f"Error refreshing NBA scores: {exc}")


# --- Rendering Functions ---
def render_date_column(
    now: datetime, game: dict, score_number: int, y_offset: int = 0
) -> None:
    """Render date column for a game at the specified y_offset"""
    game_time = game["status_text"]
    canvas_width = 127
    y_top = y_offset + PADDING_TOP_DATE
    y_bottom = y_offset + DATE_ROW_BOTTOM
    border_color, text_color = get_date_colors()

    if display_top == "gameinfo":
        draw.rectangle((0, y_top, canvas_width, y_bottom), fill=border_color)
        status_text = get_shortened_display(game_time)
        render_score_text(
            status_text, canvas_width - PADDING_RIGHT, y_top, text_color, "right"
        )
    else:
        time_box = 40

        if display_top == "league":
            the_time = LEAGUE_DISPLAY
            time_box += LEAGUE_DISPLAY_OFFSET
        else:
            adjusted_time = now + timedelta(seconds=score_number * rotation_speed)
            the_time = adjusted_time.strftime("%I:%M").lstrip(
                "0"
            ) or adjusted_time.strftime("%H:%M")
            if len(the_time) > 4:
                time_box += 8

        # Calculate status text width to determine right box position
        status_text = get_shortened_display(game_time)
        status_width = measure_text(status_text, font_primary)
        right_box_width = status_width + (PADDING_RIGHT * 2)
        right_box_start = canvas_width - right_box_width + 1

        # Left box (time/league)
        draw.rectangle((0, y_top, time_box - 1, y_bottom), fill=border_color)
        draw.text((PADDING_LEFT, y_top), the_time, font=font_primary, fill=text_color)

        # Right box (status)
        draw.rectangle(
            (right_box_start, y_top, canvas_width, y_bottom), fill=border_color
        )
        render_score_text(
            status_text, canvas_width - PADDING_RIGHT, y_top, (255, 255, 255), "right"
        )


def render_retro_single(game: dict, now: datetime, score_number: int, y_offset: int):
    """Render a single game in retro style at y_offset"""
    retro_text_color = (255, 224, 101)  # #ffe065
    away_bg = game["away"]["bg"]
    home_bg = game["home"]["bg"]

    # Away team row
    draw.rectangle(
        (0, y_offset + ROW_AWAY_Y_TOP, 127, y_offset + ROW_AWAY_Y_TOP + ROW_HEIGHT),
        fill=away_bg,
    )
    away_name = get_team_name(game["away"]["name"])
    away_record = get_record(game["away"]["score"])
    draw.text(
        (4, y_offset + ROW_AWAY_Y_TOP + ROW_TEXT_OFFSET),
        away_name[:8],
        font=font_primary,
        fill=retro_text_color,
    )
    record_width = measure_text(away_record, font_primary)
    draw.text(
        (127 - record_width - 4, y_offset + ROW_AWAY_Y_TOP + ROW_TEXT_OFFSET),
        away_record,
        font=font_primary,
        fill=retro_text_color,
    )

    # Home team row
    draw.rectangle(
        (0, y_offset + ROW_HOME_Y_TOP, 127, y_offset + ROW_HOME_Y_TOP + ROW_HEIGHT),
        fill=home_bg,
    )
    home_name = get_team_name(game["home"]["name"])
    home_record = get_record(game["home"]["score"])
    draw.text(
        (4, y_offset + ROW_HOME_Y_TOP + ROW_TEXT_OFFSET),
        home_name[:8],
        font=font_primary,
        fill=retro_text_color,
    )
    record_width = measure_text(home_record, font_primary)
    draw.text(
        (127 - record_width - 4, y_offset + ROW_HOME_Y_TOP + ROW_TEXT_OFFSET),
        home_record,
        font=font_primary,
        fill=retro_text_color,
    )


def render_stadium_single(game: dict, now: datetime, score_number: int, y_offset: int):
    """Render a single game in stadium style at y_offset"""
    text_color = (255, 255, 255)
    bg_color = (15, 48, 39)  # #0f3027
    border_color = (52, 82, 82)  # #345252

    # Away team row
    draw.rectangle(
        (0, y_offset + ROW_AWAY_Y_TOP, 127, y_offset + ROW_AWAY_Y_TOP + ROW_HEIGHT),
        fill=border_color,
    )
    draw.rectangle(
        (
            2,
            y_offset + ROW_AWAY_Y_TOP + 2,
            60,
            y_offset + ROW_AWAY_Y_TOP + ROW_HEIGHT - 2,
        ),
        fill=bg_color,
    )
    draw.rectangle(
        (
            66,
            y_offset + ROW_AWAY_Y_TOP + 2,
            125,
            y_offset + ROW_AWAY_Y_TOP + ROW_HEIGHT - 2,
        ),
        fill=bg_color,
    )
    away_abbr = game["away"]["abbr"][:3].upper()
    away_record = get_record(game["away"]["score"])
    draw.text(
        (4, y_offset + ROW_AWAY_Y_TOP + ROW_TEXT_OFFSET),
        away_abbr,
        font=font_primary,
        fill=game["away"]["score_color"],
    )
    record_width = measure_text(away_record, font_primary)
    draw.text(
        (127 - record_width - 2, y_offset + ROW_AWAY_Y_TOP + ROW_TEXT_OFFSET),
        away_record,
        font=font_primary,
        fill=game["away"]["score_color"],
    )

    # Divider
    divider_y = y_offset + ROW_HOME_Y_TOP - 4
    draw.rectangle((0, divider_y, 127, divider_y + 2), fill=border_color)

    # Home team row
    draw.rectangle(
        (
            0,
            y_offset + ROW_HOME_Y_TOP - 2,
            127,
            y_offset + ROW_HOME_Y_TOP - 2 + ROW_HEIGHT,
        ),
        fill=border_color,
    )
    draw.rectangle(
        (2, y_offset + ROW_HOME_Y_TOP, 60, y_offset + ROW_HOME_Y_TOP + ROW_HEIGHT - 2),
        fill=bg_color,
    )
    draw.rectangle(
        (
            66,
            y_offset + ROW_HOME_Y_TOP,
            125,
            y_offset + ROW_HOME_Y_TOP + ROW_HEIGHT - 2,
        ),
        fill=bg_color,
    )
    home_abbr = game["home"]["abbr"][:3].upper()
    home_record = get_record(game["home"]["score"])
    draw.text(
        (4, y_offset + ROW_HOME_Y_TOP + ROW_TEXT_OFFSET),
        home_abbr,
        font=font_primary,
        fill=game["home"]["score_color"],
    )
    record_width = measure_text(home_record, font_primary)
    draw.text(
        (127 - record_width - 2, y_offset + ROW_HOME_Y_TOP + ROW_TEXT_OFFSET),
        home_record,
        font=font_primary,
        fill=game["home"]["score_color"],
    )


def render_horizontal_single(
    game: dict,
    now: datetime,
    score_number: int,
    home_logo: Image.Image | None,
    away_logo: Image.Image | None,
    y_offset: int,
):
    """Render a single game in horizontal style at y_offset"""
    away_bg = game["away"]["bg"]
    home_bg = game["home"]["bg"]

    # Away team (left)
    draw.rectangle((0, y_offset + 24, 63, y_offset + 63), fill=away_bg)
    if away_logo:
        logo_size = LOGO_SIZE_HORIZONTAL
        logo_resized = away_logo.resize(
            (logo_size, logo_size), Image.Resampling.LANCZOS
        )
        logo_x = (64 - logo_size) // 2
        logo_y = y_offset + 20
        current_image.paste(
            logo_resized,
            (logo_x, logo_y),
            logo_resized if logo_resized.mode == "RGBA" else None,
        )

    # Score overlay (semi-transparent black)
    overlay = Image.new("RGBA", (64, 8), (0, 0, 0, 170))
    current_image.paste(overlay, (0, y_offset + 56), overlay)
    score_text = game["away"]["score"]
    score_width = measure_text(score_text, font_primary)
    draw.text(
        (32 - score_width // 2, y_offset + 56),
        score_text,
        font=font_primary,
        fill=game["away"]["score_color"],
    )

    # Home team (right)
    draw.rectangle((64, y_offset + 24, 127, y_offset + 63), fill=home_bg)
    if home_logo:
        logo_size = LOGO_SIZE_HORIZONTAL
        logo_resized = home_logo.resize(
            (logo_size, logo_size), Image.Resampling.LANCZOS
        )
        logo_x = 64 + (64 - logo_size) // 2
        logo_y = y_offset + 20
        current_image.paste(
            logo_resized,
            (logo_x, logo_y),
            logo_resized if logo_resized.mode == "RGBA" else None,
        )

    # Score overlay (semi-transparent black)
    overlay = Image.new("RGBA", (64, 8), (0, 0, 0, 170))
    current_image.paste(overlay, (64, y_offset + 56), overlay)
    score_text = game["home"]["score"]
    score_width = measure_text(score_text, font_primary)
    draw.text(
        (96 - score_width // 2, y_offset + 56),
        score_text,
        font=font_primary,
        fill=game["home"]["score_color"],
    )


def render_logos_single(
    game: dict,
    now: datetime,
    score_number: int,
    home_logo: Image.Image | None,
    away_logo: Image.Image | None,
    y_offset: int,
):
    """Render a single game in logos style at y_offset"""
    away_bg = game["away"]["bg"]
    home_bg = game["home"]["bg"]

    # Away team row
    draw.rectangle(
        (0, y_offset + ROW_AWAY_Y_TOP, 127, y_offset + ROW_AWAY_Y_TOP + ROW_HEIGHT),
        fill=away_bg,
    )
    if away_logo:
        logo_size = LOGO_SIZE_LOGO_ROW
        logo_resized = away_logo.resize(
            (logo_size, logo_size), Image.Resampling.LANCZOS
        )
        current_image.paste(
            logo_resized,
            (4, y_offset + ROW_AWAY_Y_TOP),
            logo_resized if logo_resized.mode == "RGBA" else None,
        )
    score_text = game["away"]["score"]
    score_width = measure_text(score_text, font_primary)
    draw.text(
        (127 - score_width - 4, y_offset + ROW_AWAY_Y_TOP + ROW_SCORE_TEXT_OFFSET),
        score_text,
        font=font_primary,
        fill=game["away"]["score_color"],
    )

    # Home team row
    draw.rectangle(
        (0, y_offset + ROW_HOME_Y_TOP, 127, y_offset + ROW_HOME_Y_TOP + ROW_HEIGHT),
        fill=home_bg,
    )
    if home_logo:
        logo_size = LOGO_SIZE_LOGO_ROW
        logo_resized = home_logo.resize(
            (logo_size, logo_size), Image.Resampling.LANCZOS
        )
        current_image.paste(
            logo_resized,
            (4, y_offset + ROW_HOME_Y_TOP),
            logo_resized if logo_resized.mode == "RGBA" else None,
        )
    score_text = game["home"]["score"]
    score_width = measure_text(score_text, font_primary)
    draw.text(
        (127 - score_width - 4, y_offset + ROW_HOME_Y_TOP + ROW_SCORE_TEXT_OFFSET),
        score_text,
        font=font_primary,
        fill=game["home"]["score_color"],
    )


def render_black_single(
    game: dict,
    now: datetime,
    score_number: int,
    home_logo: Image.Image | None,
    away_logo: Image.Image | None,
    y_offset: int,
):
    """Render a single game in black style at y_offset"""
    bg_color = (34, 34, 34)  # #222

    # Away team row
    draw.rectangle(
        (0, y_offset + ROW_AWAY_Y_TOP, 127, y_offset + ROW_AWAY_Y_TOP + ROW_HEIGHT),
        fill=bg_color,
    )
    if away_logo:
        logo_size = get_logo_size(game["away"]["abbr"], reduction=12)
        logo_resized = away_logo.resize(
            (logo_size, logo_size), Image.Resampling.LANCZOS
        )
        current_image.paste(
            logo_resized,
            (4, y_offset + ROW_AWAY_Y_TOP),
            logo_resized if logo_resized.mode == "RGBA" else None,
        )
    away_abbr = game["away"]["abbr"][:3]
    away_record = get_record(game["away"]["score"])
    draw.text(
        (36, y_offset + ROW_AWAY_Y_TOP + ROW_SCORE_TEXT_OFFSET),
        away_abbr,
        font=font_primary,
        fill=game["away"]["score_color"],
    )
    record_width = measure_text(away_record, font_primary)
    draw.text(
        (127 - record_width - 4, y_offset + ROW_AWAY_Y_TOP + ROW_SCORE_TEXT_OFFSET),
        away_record,
        font=font_primary,
        fill=game["away"]["score_color"],
    )

    # Home team row
    draw.rectangle(
        (0, y_offset + ROW_HOME_Y_TOP, 127, y_offset + ROW_HOME_Y_TOP + ROW_HEIGHT),
        fill=bg_color,
    )
    if home_logo:
        logo_size = get_logo_size(game["home"]["abbr"], reduction=12)
        logo_resized = home_logo.resize(
            (logo_size, logo_size), Image.Resampling.LANCZOS
        )
        current_image.paste(
            logo_resized,
            (4, y_offset + ROW_HOME_Y_TOP),
            logo_resized if logo_resized.mode == "RGBA" else None,
        )
    home_abbr = game["home"]["abbr"][:3]
    home_record = get_record(game["home"]["score"])
    draw.text(
        (36, y_offset + ROW_HOME_Y_TOP + ROW_SCORE_TEXT_OFFSET),
        home_abbr,
        font=font_primary,
        fill=game["home"]["score_color"],
    )
    record_width = measure_text(home_record, font_primary)
    draw.text(
        (127 - record_width - 4, y_offset + ROW_HOME_Y_TOP + ROW_SCORE_TEXT_OFFSET),
        home_record,
        font=font_primary,
        fill=game["home"]["score_color"],
    )


def render_colors_single(
    game: dict,
    now: datetime,
    score_number: int,
    home_logo: Image.Image | None,
    away_logo: Image.Image | None,
    y_offset: int,
):
    """Render a single game in colors style at y_offset"""
    away_bg = game["away"]["bg"]
    home_bg = game["home"]["bg"]

    # Away team row
    draw.rectangle(
        (0, y_offset + ROW_AWAY_Y_TOP, 127, y_offset + ROW_AWAY_Y_TOP + ROW_HEIGHT),
        fill=away_bg,
    )
    if away_logo:
        logo_size = get_logo_size(game["away"]["abbr"], reduction=12)
        logo_resized = away_logo.resize(
            (logo_size, logo_size), Image.Resampling.LANCZOS
        )
        current_image.paste(
            logo_resized,
            (4, y_offset + ROW_AWAY_Y_TOP),
            logo_resized if logo_resized.mode == "RGBA" else None,
        )
    away_abbr = game["away"]["abbr"][:3]
    away_record = get_record(game["away"]["score"])
    draw.text(
        (36, y_offset + ROW_AWAY_Y_TOP + ROW_SCORE_TEXT_OFFSET),
        away_abbr,
        font=font_primary,
        fill=game["away"]["text"],
    )
    record_width = measure_text(away_record, font_primary)
    draw.text(
        (127 - record_width - 4, y_offset + ROW_AWAY_Y_TOP + ROW_SCORE_TEXT_OFFSET),
        away_record,
        font=font_primary,
        fill=game["away"]["score_color"],
    )

    # Home team row
    draw.rectangle(
        (0, y_offset + ROW_HOME_Y_TOP, 127, y_offset + ROW_HOME_Y_TOP + ROW_HEIGHT),
        fill=home_bg,
    )
    if home_logo:
        logo_size = get_logo_size(game["home"]["abbr"], reduction=12)
        logo_resized = home_logo.resize(
            (logo_size, logo_size), Image.Resampling.LANCZOS
        )
        current_image.paste(
            logo_resized,
            (4, y_offset + ROW_HOME_Y_TOP),
            logo_resized if logo_resized.mode == "RGBA" else None,
        )
    home_abbr = game["home"]["abbr"][:3]
    home_record = get_record(game["home"]["score"])
    draw.text(
        (36, y_offset + ROW_HOME_Y_TOP + ROW_SCORE_TEXT_OFFSET),
        home_abbr,
        font=font_primary,
        fill=game["home"]["text"],
    )
    record_width = measure_text(home_record, font_primary)
    draw.text(
        (127 - record_width - 4, y_offset + ROW_HOME_Y_TOP + ROW_SCORE_TEXT_OFFSET),
        home_record,
        font=font_primary,
        fill=game["home"]["score_color"],
    )


async def render_frame(session: aiohttp.ClientSession):
    games = state["games"]
    now = datetime.now(tz)

    if not games:
        draw.rectangle((0, 0, 127, 127), fill=(0, 0, 0))
        draw.text((16, 12), "NBA", font=font_primary, fill=time_color)
        draw.text((16, 36), "NO DATA", font=font_primary, fill=(255, 255, 255))
        dartsnut.update_frame_buffer(current_image)
        return

    # Handle rotation
    current_time = time.time()
    if current_time - state["last_rotation"] >= rotation_speed:
        if len(games) > 1:
            state["current_index"] = (state["current_index"] + 1) % len(games)
        state["last_rotation"] = current_time

    # Get up to 2 games to display
    game1_idx = state["current_index"] % len(games) if games else 0

    if len(games) > 1:
        game2_idx = (game1_idx + 1) % len(games)
        # Ensure game2 is different from game1
        if game2_idx == game1_idx:
            game2_idx = (game2_idx + 1) % len(games)
    else:
        game2_idx = None  # No second game available

    game1 = games[game1_idx]
    game2 = games[game2_idx] if game2_idx is not None else None

    # Clear canvas
    draw.rectangle((0, 0, 127, 127), fill=(0, 0, 0))

    # Load logos for both games
    game1_home_logo = await get_logo_type(
        session, game1["home"]["abbr"], game1["home"]["logo_url"]
    )
    game1_away_logo = await get_logo_type(
        session, game1["away"]["abbr"], game1["away"]["logo_url"]
    )

    if game2:
        game2_home_logo = await get_logo_type(
            session, game2["home"]["abbr"], game2["home"]["logo_url"]
        )
        game2_away_logo = await get_logo_type(
            session, game2["away"]["abbr"], game2["away"]["logo_url"]
        )
    else:
        game2_home_logo = None
        game2_away_logo = None

    # Render top game (y_offset = 0)
    render_date_column(now, game1, game1_idx, 0)
    if display_type == "retro":
        render_retro_single(game1, now, game1_idx, 0)
    elif display_type == "stadium":
        render_stadium_single(game1, now, game1_idx, 0)
    elif display_type == "horizontal":
        render_horizontal_single(
            game1, now, game1_idx, game1_home_logo, game1_away_logo, 0
        )
    elif display_type == "logos":
        render_logos_single(game1, now, game1_idx, game1_home_logo, game1_away_logo, 0)
    elif display_type == "black":
        render_black_single(game1, now, game1_idx, game1_home_logo, game1_away_logo, 0)
    else:  # colors (default)
        render_colors_single(game1, now, game1_idx, game1_home_logo, game1_away_logo, 0)

    # Render bottom game (y_offset = 64) - only if we have a second game
    if game2:
        render_date_column(now, game2, game2_idx, 64)
        if display_type == "retro":
            render_retro_single(game2, now, game2_idx, 64)
        elif display_type == "stadium":
            render_stadium_single(game2, now, game2_idx, 64)
        elif display_type == "horizontal":
            render_horizontal_single(
                game2, now, game2_idx, game2_home_logo, game2_away_logo, 64
            )
        elif display_type == "logos":
            render_logos_single(
                game2, now, game2_idx, game2_home_logo, game2_away_logo, 64
            )
        elif display_type == "black":
            render_black_single(
                game2, now, game2_idx, game2_home_logo, game2_away_logo, 64
            )
        else:  # colors (default)
            render_colors_single(
                game2, now, game2_idx, game2_home_logo, game2_away_logo, 64
            )
    else:
        # If only 1 game, show "No more games" or leave bottom half empty
        draw.rectangle((0, 64, 127, 127), fill=(0, 0, 0))
        draw.text((16, 76), "NO MORE", font=font_primary, fill=(128, 128, 128))
        draw.text((16, 100), "GAMES", font=font_primary, fill=(128, 128, 128))

    dartsnut.update_frame_buffer(current_image)


async def update_scores_loop(session: aiohttp.ClientSession):
    while dartsnut.running:
        await asyncio.sleep(REFRESH_INTERVAL_SECONDS)
        await refresh_scores(session)


async def render_loop(session: aiohttp.ClientSession):
    while dartsnut.running:
        try:
            await render_frame(session)
        except Exception as exc:
            print(f"Render error: {exc}")
        await asyncio.sleep(0.1)


async def main():
    if not dartsnut.running:
        return

    timeout = aiohttp.ClientTimeout(total=10)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        await refresh_scores(session)
        # Initial render
        await render_frame(session)
        # Run both loops concurrently
        await asyncio.gather(update_scores_loop(session), render_loop(session))


if __name__ == "__main__":
    asyncio.run(main())
