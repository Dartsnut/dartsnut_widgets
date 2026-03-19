from __future__ import annotations

import asyncio
import base64
import io
import json
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import aiohttp
from PIL import Image, ImageDraw, ImageFont
from pydartsnut import Dartsnut

REFRESH_INTERVAL_SECONDS = 60 * 30
DEFAULT_TIMEZONE = "America/New_York"

F1_URLS = {
    "NRI": "https://raw.githubusercontent.com/jvivona/tidbyt-data/refs/heads/main/formula1/next.json",
    "CS": "https://raw.githubusercontent.com/jvivona/tidbyt-data/refs/heads/main/formula1/constructorStandings.json",
    "DS": "https://raw.githubusercontent.com/jvivona/tidbyt-data/refs/heads/main/formula1/driverStandings.json",
}
METADATA_URLS = {
    "TRACKS": "https://raw.githubusercontent.com/jvivona/tidbyt-data/refs/heads/main/formula1/metadata/tracks.json",
    "NAMES": "https://raw.githubusercontent.com/jvivona/tidbyt-data/refs/heads/main/formula1/metadata/constructor_names.json",
    "LOGOS": "https://raw.githubusercontent.com/jvivona/tidbyt-data/refs/heads/main/formula1/metadata/constructor_logo.json",
}

F1_API_TTL = 1800
METADATA_TTL = 43200


def parse_bool_param(params: dict, key: str, default: bool) -> bool:
    value = params.get(key, default) if params is not None else default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.lower() in ("true", "1", "yes", "on")
    return default


# --- Initialization ---
dartsnut = Dartsnut()
widget_params = dartsnut.widget_params

# Get widget parameters
timezone_name = widget_params.get("$tz", DEFAULT_TIMEZONE)
display = widget_params.get("F1_Information", "NRI")
time_24 = parse_bool_param(widget_params, "time_24", True)
date_us = parse_bool_param(widget_params, "date_us", False)

try:
    tz = ZoneInfo(timezone_name)
except Exception:
    tz = ZoneInfo(DEFAULT_TIMEZONE)

# --- Resources ---
CANVAS_SIZE = (128, 128)
current_image = Image.new("RGB", CANVAS_SIZE, (0, 0, 0))
draw = ImageDraw.Draw(current_image)

# Cache for API data
data_cache: dict[str, tuple[dict, float]] = {}


# --- Font Loading ---
def load_font(font_name: str) -> ImageFont.ImageFont:
    font_path = f"./{font_name}.pil"
    try:
        return ImageFont.load(font_path)
    except OSError:
        return ImageFont.load_default()


font_small = load_font("5x8")
font_default = load_font("6x10")


# --- Helper Functions ---
def text_justify_trunc(length: int, text: str, direction: str) -> str:
    """Justify or truncate text to specified length."""
    chars = list(text)
    textlen = len(chars)

    if textlen < length:
        for _ in range(length - textlen):
            text = " " + text if direction == "right" else text + " "
    else:
        text = "".join(chars[:length])

    return text


def measure_text(text: str, font: ImageFont.ImageFont) -> float:
    """Measure text width."""
    if hasattr(font, "getlength"):
        return font.getlength(text)
    bbox = font.getbbox(text)
    return bbox[2] - bbox[0]


async def get_f1_data(session: aiohttp.ClientSession, url: str, ttl: int) -> dict:
    """Fetch F1 data with caching."""
    now = time.time()

    # Check cache
    if url in data_cache:
        data, cached_time = data_cache[url]
        if now - cached_time < ttl:
            return data

    try:
        async with session.get(
            url, timeout=aiohttp.ClientTimeout(total=10)
        ) as response:
            if response.status != 200:
                print(
                    f"HTTP request failed with status {response.status} for URL {url}"
                )
                # Return cached data if available, otherwise empty dict
                if url in data_cache:
                    return data_cache[url][0]
                return {}

            text = await response.text()
            if text.startswith("Unable"):
                print(f"API having database issues, check again later URL {url}")
                if url in data_cache:
                    return data_cache[url][0]
                return {}

            data = json.loads(text)
            data_cache[url] = (data, now)
            return data
    except Exception as e:
        print(f"Error fetching data from {url}: {e}")
        if url in data_cache:
            return data_cache[url][0]
        return {}


def decode_base64_image(b64_string: str) -> Image.Image:
    """Decode base64 string to PIL Image."""
    try:
        img_data = base64.b64decode(b64_string)
        return Image.open(io.BytesIO(img_data)).convert("RGBA")
    except Exception:
        return None


def render_marquee_text(
    text: str,
    y: int,
    font: ImageFont.ImageFont,
    color: tuple[int, int, int] = (255, 255, 255),
    width: int = None,
):
    """Render scrolling marquee text."""
    if width is None:
        width = CANVAS_SIZE[0]

    text_width = measure_text(text, font)

    if text_width <= width:
        # Text fits, center it
        x = (width - text_width) // 2
        draw.text((x, y), text, font=font, fill=color)
    else:
        # Text is too long, scroll it
        scroll_offset = text_width - int((time.time() * 20) % (text_width + width))
        draw.text((scroll_offset, y), text, font=font, fill=color)


async def render_next_race_info(session: aiohttp.ClientSession):
    """Render Next Race Information."""
    year = datetime.now(tz).strftime("%Y")
    url = F1_URLS["NRI"]
    f1_data = await get_f1_data(session, url, F1_API_TTL)

    if not f1_data or "MRData" not in f1_data:
        draw.rectangle((0, 0, 127, 127), fill=(0, 0, 0))
        draw.text((32, 60), "NO DATA", font=font_default, fill=(255, 255, 255))
        return

    f1_cached = f1_data["MRData"]

    if not f1_cached.get("RaceTable", {}).get("Races"):
        draw.rectangle((0, 0, 127, 127), fill=(0, 0, 0))
        draw.text((32, 60), "NO RACES", font=font_default, fill=(255, 255, 255))
        return

    # Get tracks metadata
    tracks_data = await get_f1_data(session, METADATA_URLS["TRACKS"], METADATA_TTL)

    next_race = f1_cached["RaceTable"]["Races"][0]

    # Clear canvas
    draw.rectangle((0, 0, 127, 127), fill=(0, 0, 0))

    # Marquee text at top
    race_name = next_race["raceName"]
    locality = next_race["Circuit"]["Location"]["locality"]
    country = next_race["Circuit"]["Location"]["country"]
    marquee_text = f" {race_name} - {locality} {country}"
    render_marquee_text(marquee_text, 5, font_small, (255, 255, 255))

    # Divider line
    draw.rectangle((0, 18, 127, 18), fill=(160, 0, 160))  # #a0a

    # Track image and info - larger for 128x128
    circuit_id = next_race["Circuit"]["circuitId"].lower()
    track_image = None
    if tracks_data and circuit_id in tracks_data:
        track_b64 = tracks_data[circuit_id]
        track_image = decode_base64_image(track_b64)

    # Date and time handling
    race_date = next_race["date"]
    race_time = next_race.get("time", "TBD")

    if race_time == "TBD":
        date_and_time_str = race_date + "T12:00:00Z"
        time_str = "TBD"
    else:
        date_and_time_str = race_date + "T" + race_time

    try:
        dt = datetime.strptime(date_and_time_str, "%Y-%m-%dT%H:%M:%SZ")
        dt = dt.replace(tzinfo=ZoneInfo("UTC")).astimezone(tz)

        if time_str != "TBD":
            if time_24:
                time_str = dt.strftime("%H:%M")
            else:
                time_str = (
                    dt.strftime("%I:%M%p")
                    .lstrip("0")
                    .replace("AM", "A")
                    .replace("PM", "P")
                )

        if date_us:
            date_str = dt.strftime("%b %d")
        else:
            date_str = dt.strftime("%d %b")
    except Exception:
        date_str = race_date
        time_str = race_time if race_time != "TBD" else "TBD"

    # Render track image (50% width for 128x128)
    if track_image:
        # Scale to 50% width (64px), calculate height proportionally
        # Original aspect ratio from 56x46 is approximately 1.217:1
        map_width = 64
        map_height = int(map_width / 1.217)  # Approximately 53px
        track_image = track_image.resize(
            (map_width, map_height), Image.Resampling.LANCZOS
        )
        # Center horizontally
        map_x = (128 - map_width) // 2
        current_image.paste(
            track_image,
            (map_x, 20),
            track_image if track_image.mode == "RGBA" else None,
        )

    # Date, time, and round info (centered, moved up)
    info_y_start = 80
    date_width = measure_text(date_str, font_default)
    time_width = measure_text(time_str, font_default)
    round_text = "Race " + next_race["round"]
    round_width = measure_text(round_text, font_default)

    draw.text(
        (64 - date_width // 2, info_y_start),
        date_str,
        font=font_default,
        fill=(255, 255, 255),
    )
    draw.text(
        (64 - time_width // 2, info_y_start + 12),
        time_str,
        font=font_default,
        fill=(255, 255, 255),
    )
    draw.text(
        (64 - round_width // 2, info_y_start + 24),
        round_text,
        font=font_default,
        fill=(255, 255, 255),
    )


async def render_constructor_standings(session: aiohttp.ClientSession):
    """Render Constructor Standings."""
    url = F1_URLS["CS"]
    f1_data = await get_f1_data(session, url, F1_API_TTL)

    if not f1_data or "MRData" not in f1_data:
        draw.rectangle((0, 0, 127, 127), fill=(0, 0, 0))
        draw.text((32, 60), "NO DATA", font=font_default, fill=(255, 255, 255))
        return

    f1_cached = f1_data["MRData"]

    if not f1_cached.get("StandingsTable", {}).get("StandingsLists"):
        draw.rectangle((0, 0, 127, 127), fill=(0, 0, 0))
        draw.text((32, 60), "NO DATA", font=font_default, fill=(255, 255, 255))
        return

    # Get metadata
    logos_data = await get_f1_data(session, METADATA_URLS["LOGOS"], METADATA_TTL)
    names_data = await get_f1_data(session, METADATA_URLS["NAMES"], METADATA_TTL)

    standings = f1_cached["StandingsTable"]["StandingsLists"][0]
    constructor_standings = standings["ConstructorStandings"]

    if len(constructor_standings) < 3:
        draw.rectangle((0, 0, 127, 127), fill=(0, 0, 0))
        draw.text((32, 60), "NO DATA", font=font_default, fill=(255, 255, 255))
        return

    # Clear canvas
    draw.rectangle((0, 0, 127, 127), fill=(0, 0, 0))

    # Title
    draw.text((16, 2), "WCC Standings", font=font_default, fill=(255, 255, 255))

    # Divider
    draw.rectangle((0, 18, 127, 18), fill=(160, 0, 160))  # #a0a

    # Top 3 constructors - more spacing for 128x128
    y_positions = [22, 50, 78]

    for i in range(3):
        constructor = constructor_standings[i]
        constructor_id = constructor["Constructor"]["constructorId"]
        points = str(constructor["points"])
        points_str = text_justify_trunc(3, points, "right")

        # Logo (larger for 128x128)
        logo_image = None
        if logos_data and constructor_id in logos_data:
            logo_b64 = logos_data[constructor_id]
            logo_image = decode_base64_image(logo_b64)

        y = y_positions[i]

        if logo_image:
            logo_image = logo_image.resize((28, 14), Image.Resampling.LANCZOS)
            current_image.paste(
                logo_image, (0, y), logo_image if logo_image.mode == "RGBA" else None
            )

        # Position number
        draw.text((0, y + 14), str(i + 1), font=font_small, fill=(255, 255, 255))

        # Points and name (marquee) - start after logo area (28px)
        constructor_name = (
            names_data.get(constructor_id, constructor_id)
            if names_data
            else constructor_id
        )
        name_str = text_justify_trunc(24, constructor_name, "left")
        marquee_text = f"{points_str} pts - {name_str}"
        # Create a temporary image for the marquee area
        marquee_width = 100
        marquee_x = 28
        text_width = measure_text(marquee_text, font_small)
        if text_width <= marquee_width:
            x = marquee_x + (marquee_width - text_width) // 2
            draw.text((x, y), marquee_text, font=font_small, fill=(255, 255, 255))
        else:
            scroll_offset = text_width - int(
                (time.time() * 20) % (text_width + marquee_width)
            )
            draw.text(
                (marquee_x + scroll_offset, y),
                marquee_text,
                font=font_small,
                fill=(255, 255, 255),
            )


async def render_driver_standings(session: aiohttp.ClientSession):
    """Render Driver Standings."""
    url = F1_URLS["DS"]
    f1_data = await get_f1_data(session, url, F1_API_TTL)

    if not f1_data or "MRData" not in f1_data:
        draw.rectangle((0, 0, 127, 127), fill=(0, 0, 0))
        draw.text((32, 60), "NO DATA", font=font_default, fill=(255, 255, 255))
        return

    f1_cached = f1_data["MRData"]

    if not f1_cached.get("StandingsTable", {}).get("StandingsLists"):
        draw.rectangle((0, 0, 127, 127), fill=(0, 0, 0))
        draw.text((32, 60), "NO DATA", font=font_default, fill=(255, 255, 255))
        return

    standings = f1_cached["StandingsTable"]["StandingsLists"][0]
    driver_standings = standings["DriverStandings"]

    if len(driver_standings) < 3:
        draw.rectangle((0, 0, 127, 127), fill=(0, 0, 0))
        draw.text((32, 60), "NO DATA", font=font_default, fill=(255, 255, 255))
        return

    # Clear canvas
    draw.rectangle((0, 0, 127, 127), fill=(0, 0, 0))

    # Title
    draw.text((16, 2), "WDC Standings", font=font_default, fill=(255, 255, 255))

    # Divider
    draw.rectangle((0, 18, 127, 18), fill=(160, 0, 160))  # #a0a

    # Top 3 drivers - more spacing for 128x128
    y_positions = [22, 50, 78]

    for i in range(3):
        driver = driver_standings[i]
        family_name = driver["Driver"]["familyName"]
        points = str(driver["points"])
        points_str = text_justify_trunc(3, points, "right")

        y = y_positions[i]

        # Points box (larger for 128x128)
        draw.rectangle((0, y, 27, y + 12), fill=(0, 0, 0))
        draw.text((4, y), points_str, font=font_small, fill=(255, 255, 255))

        # Spacer
        draw.rectangle((30, y, 32, y + 8), fill=(0, 0, 0))

        # Driver name
        draw.text((36, y), family_name, font=font_default, fill=(255, 255, 255))


async def render_frame(session: aiohttp.ClientSession):
    """Render the current frame based on display mode."""
    if display == "NRI":
        await render_next_race_info(session)
    elif display == "CS":
        await render_constructor_standings(session)
    else:  # DS
        await render_driver_standings(session)

    dartsnut.update_frame_buffer(current_image)


async def main():
    if not dartsnut.running:
        return

    timeout = aiohttp.ClientTimeout(total=10)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        # Initial render
        await render_frame(session)

        # Render loop
        while dartsnut.running:
            try:
                await render_frame(session)
            except Exception as exc:
                print(f"Render error: {exc}")
            await asyncio.sleep(0.1)


if __name__ == "__main__":
    asyncio.run(main())
