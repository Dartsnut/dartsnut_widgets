from __future__ import annotations

import asyncio
import base64
import io
import json
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from PIL import Image, ImageDraw, ImageFont
from pydartsnut import Dartsnut

CANVAS_SIZE = (128, 128)
DEFAULT_LOCATION = """
{
    "name": "Shenzhen, Guangdong, China",
    "lat": "22.546",
    "lng": "114.116",
    "timezone": "Asia/Shanghai"
}
"""
DEFAULT_TIMEZONE = "Asia/Shanghai"
DEFAULT_ITEMS_TO_DISPLAY = "both"
DEFAULT_24_HOUR = False

SUNRISE_ICON_B64 = """iVBORw0KGgoAAAANSUhEUgAAAB0AAAAOCAYAAADT0Rc6AAAAAXNSR0IArs4c6QAAAERlWElmTU0AKgAAAAgAAYdpAAQAAAABAAAAGgAAAAAAA6ABAAMAAAABAAEAAKACAAQAAAABAAAAHaADAAQAAAABAAAADgAAAAD5O/sDAAAA8klEQVQ4Eb1UMQoCMRDMiWBlJdcKVoK1jfgjH+RnrrKQa6xtBVvRxgdEJjrLZkmOHHqmSXYzs5PZ5M65gYa/bX2u9DjaaHwAtstHlE4Fm/ms0nmIVPUxyuX2R3qjdG0FwYMg3fnDxLvzyUlsDvQ+WaHDlJg9aBBEcrWWLduBbDuE0WOREiRdC/e+05RbthEtzQ1iIB6L5hgq317v4bFpcboQpwrPJTGIf9peFBThzjv9PCIQSj4V4LRLxBxoIRxp4RCb10v81zPvjIW6YmnvYv/M/kFYCPNlNw2cUrzmar7NDx6LU6uknZS6S+GYs/X/Hr8A8WR14FqWMJkAAAAASUVORK5CYII="""
SUNSET_ICON_B64 = """iVBORw0KGgoAAAANSUhEUgAAAB0AAAAOCAYAAADT0Rc6AAAAAXNSR0IArs4c6QAAAERlWElmTU0AKgAAAAgAAYdpAAQAAAABAAAAGgAAAAAAA6ABAAMAAAABAAEAAKACAAQAAAABAAAAHaADAAQAAAABAAAADgAAAAD5O/sDAAAAyElEQVQ4EWNgGADASAs7582b9x/Z3KSkJBR7UDjICqnBRrYc2WImahiOywxki5DV4LX0/2trlGBC1kgMG9mnyOpZkDkgSxhFj+IMckLyMLPQLcPlY5h6BpjvQDQMgyRh4nCFFDCw+gpuwbUzDAxaJmDj8YUAqfZjWIpiIcw0KlsMt/T/Qfb/DNd/wqzBTWuyMzDa/4Trw60QtwxYs+K0zySn0vtZvHj14pKHieN2Eo1kcAYTzPcwl8H4+NwBUouuDqYfnz66yAEAg+FU6JspIAwAAAAASUVORK5CYII="""

ZENITH = 90.8333333
RAD = math.pi / 180

# Layout constants for 128x128
PADDING = 8
SECTION_SPACING = 12


@dataclass
class Location:
    lat: float
    lng: float


def decode_icon(data: str) -> Image.Image:
    return Image.open(io.BytesIO(base64.b64decode(data))).convert("RGBA")


def parse_location(payload: str | dict | None) -> Location:
    try:
        if payload is None or payload == "":
            data = json.loads(DEFAULT_LOCATION)
        elif isinstance(payload, dict):
            if not payload:  # Empty dict
                data = json.loads(DEFAULT_LOCATION)
            else:
                data = payload
        else:
            payload_str = str(payload).strip()
            if not payload_str:
                data = json.loads(DEFAULT_LOCATION)
            else:
                data = json.loads(payload_str)
    except (TypeError, json.JSONDecodeError):
        data = json.loads(DEFAULT_LOCATION)
    lat = float(data.get("lat", 0) or 0)
    lng = float(data.get("lng", 0) or 0)
    return Location(lat=lat, lng=lng)


def parse_bool(value, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return value != 0
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


FONT_CANDIDATES = [
    "5x8.pil",
]


def load_font(size: int) -> ImageFont.ImageFont:
    for path in FONT_CANDIDATES:
        try:
            if path.endswith(".pil"):
                return ImageFont.load(path)
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


dartsnut = Dartsnut()
widget_params = dartsnut.widget_params

location_param = widget_params.get("location")
location = parse_location(location_param)


def _location_dict(payload: str | dict | None) -> dict:
    """Parse location payload to dict for timezone extraction."""
    try:
        if payload is None or payload == "":
            return json.loads(DEFAULT_LOCATION)
        if isinstance(payload, dict):
            return payload if payload else json.loads(DEFAULT_LOCATION)
        return (
            json.loads(str(payload).strip())
            if str(payload).strip()
            else json.loads(DEFAULT_LOCATION)
        )
    except (TypeError, json.JSONDecodeError):
        return json.loads(DEFAULT_LOCATION)


def get_timezone() -> str:
    """Get timezone from location payload."""
    return _location_dict(location_param).get("timezone", DEFAULT_TIMEZONE)


try:
    tz = ZoneInfo(get_timezone())
except ZoneInfoNotFoundError:
    tz = ZoneInfo(DEFAULT_TIMEZONE)

items_to_display = (
    str(
        widget_params.get("items_to_display", DEFAULT_ITEMS_TO_DISPLAY)
        or DEFAULT_ITEMS_TO_DISPLAY
    )
    .strip()
    .lower()
)
if items_to_display not in {"both", "sunrise", "sunset"}:
    items_to_display = DEFAULT_ITEMS_TO_DISPLAY

display_24_hour = parse_bool(widget_params.get("24_hour"), DEFAULT_24_HOUR)

sunrise_icon = decode_icon(SUNRISE_ICON_B64)
sunset_icon = decode_icon(SUNSET_ICON_B64)

body_font = load_font(8)
title_font = load_font(10)

current_image = Image.new("RGB", CANVAS_SIZE, (0, 0, 0))
draw = ImageDraw.Draw(current_image)


def _normalize_angle(value: float) -> float:
    normalized = value % 360.0
    return normalized + 360 if normalized < 0 else normalized


def _calc_solar_event(
    date: datetime, lat: float, lng: float, sunrise: bool
) -> Optional[datetime]:
    day_of_year = date.timetuple().tm_yday
    lng_hour = lng / 15.0
    approx_time = (
        day_of_year + ((6 - lng_hour) / 24.0)
        if sunrise
        else day_of_year + ((18 - lng_hour) / 24.0)
    )

    mean_anomaly = (0.9856 * approx_time) - 3.289
    sun_true_long = (
        mean_anomaly
        + (1.916 * math.sin(RAD * mean_anomaly))
        + (0.020 * math.sin(2 * RAD * mean_anomaly))
        + 282.634
    )
    sun_true_long = _normalize_angle(sun_true_long)

    right_ascension = math.degrees(math.atan(0.91764 * math.tan(RAD * sun_true_long)))
    right_ascension = _normalize_angle(right_ascension)
    l_quadrant = math.floor(sun_true_long / 90.0) * 90.0
    ra_quadrant = math.floor(right_ascension / 90.0) * 90.0
    right_ascension += l_quadrant - ra_quadrant
    right_ascension /= 15.0

    sin_dec = 0.39782 * math.sin(RAD * sun_true_long)
    cos_dec = math.cos(math.asin(sin_dec))
    cos_h = (math.cos(RAD * ZENITH) - (sin_dec * math.sin(RAD * lat))) / (
        cos_dec * math.cos(RAD * lat)
    )

    if cos_h > 1:
        return None  # Sun never rises
    if cos_h < -1:
        return None  # Sun never sets

    cos_h = max(-1.0, min(1.0, cos_h))
    hour_angle = (
        360.0 - math.degrees(math.acos(cos_h))
        if sunrise
        else math.degrees(math.acos(cos_h))
    )
    hour_angle /= 15.0

    local_mean_time = hour_angle + right_ascension - (0.06571 * approx_time) - 6.622
    utc_hours = (local_mean_time - lng_hour) % 24

    return datetime(date.year, date.month, date.day, tzinfo=timezone.utc) + timedelta(
        hours=utc_hours
    )


def compute_sun_times(
    now_local: datetime,
) -> tuple[Optional[datetime], Optional[datetime]]:
    base_date = datetime(
        now_local.year, now_local.month, now_local.day, tzinfo=timezone.utc
    )
    sunrise_utc = _calc_solar_event(base_date, location.lat, location.lng, True)
    sunset_utc = _calc_solar_event(base_date, location.lat, location.lng, False)
    sunrise_local = sunrise_utc.astimezone(tz) if sunrise_utc else None
    sunset_local = sunset_utc.astimezone(tz) if sunset_utc else None
    return sunrise_local, sunset_local


def format_time(dt_obj: Optional[datetime]) -> str:
    if dt_obj is None:
        return "None"
    if display_24_hour:
        return dt_obj.strftime("%H:%M")
    formatted = dt_obj.strftime("%I:%M%p")
    return formatted.lstrip("0")


def format_date(dt_obj: datetime) -> str:
    """Format date as MM/DD/YYYY."""
    return dt_obj.strftime("%m/%d/%Y")


def format_day(dt_obj: datetime) -> str:
    """Format day name (e.g., Monday)."""
    return dt_obj.strftime("%A")


def format_current_time(dt_obj: datetime) -> str:
    """Format current time using the same format as sunrise/sunset times."""
    if display_24_hour:
        return dt_obj.strftime("%H:%M")
    formatted = dt_obj.strftime("%I:%M%p")
    return formatted.lstrip("0")


def _font_height(font: ImageFont.ImageFont) -> int:
    bbox = font.getbbox("Ay")
    return bbox[3] - bbox[1]


def measure_text(text: str, font: ImageFont.ImageFont) -> int:
    if not text:
        return 0
    bbox = font.getbbox(text)
    return bbox[2] - bbox[0]


def draw_center_text(text: str, y: int, font: ImageFont.ImageFont) -> None:
    if not text:
        return
    width = measure_text(text, font)
    x = max(0, (CANVAS_SIZE[0] - width) // 2)
    draw.text((x, y), text, font=font, fill=(255, 255, 255))


def draw_time_row(y: int, icon: Image.Image, text: str) -> None:
    icon_y = y
    current_image.paste(icon, (PADDING, icon_y), icon)
    # Right-align the time text
    text_width = measure_text(text, body_font)
    text_x = CANVAS_SIZE[0] - PADDING - text_width
    text_y = icon_y + max(0, (icon.height - _font_height(body_font)) // 2)
    draw.text((text_x, text_y), text, font=body_font, fill=(255, 255, 255))


def draw_text_row(y: int, text: str, font: ImageFont.ImageFont) -> None:
    """Draw a right-aligned text row without an icon."""
    text_width = measure_text(text, font)
    text_x = CANVAS_SIZE[0] - PADDING - text_width
    draw.text((text_x, y), text, font=font, fill=(255, 255, 255))


def render_frame() -> None:
    print("[DEBUG] render_frame called")
    draw.rectangle((0, 0, CANVAS_SIZE[0] - 1, CANVAS_SIZE[1] - 1), fill=(0, 0, 0))
    now_local = datetime.now(tz)
    sunrise_local, sunset_local = compute_sun_times(now_local)
    sunrise_text = format_time(sunrise_local)
    sunset_text = format_time(sunset_local)

    if items_to_display == "both":
        # Layout for both sunrise and sunset
        # Top section: Sunrise
        sunrise_y = PADDING
        draw_time_row(sunrise_y, sunrise_icon, sunrise_text)

        # Bottom section: Sunset (below sunrise)
        sunset_y = sunrise_y + sunrise_icon.height + SECTION_SPACING
        draw_time_row(sunset_y, sunset_icon, sunset_text)

        # Current date row (below sunset)
        date_y = sunset_y + sunset_icon.height + SECTION_SPACING
        date_text = format_date(now_local)
        draw_text_row(date_y, date_text, body_font)

        # Current day row (below date)
        day_y = date_y + _font_height(body_font) + SECTION_SPACING
        day_text = format_day(now_local)
        draw_text_row(day_y, day_text, body_font)

        # Current time row (below day)
        time_y = day_y + _font_height(body_font) + SECTION_SPACING
        current_time_text = format_current_time(now_local)
        draw_text_row(time_y, current_time_text, body_font)
    else:
        # Single item display - center everything
        if items_to_display == "sunrise":
            title = "Sunrise"
            icon = sunrise_icon
            text = sunrise_text
        else:
            title = "Sunset"
            icon = sunset_icon
            text = sunset_text

        # Center title at top
        title_y = PADDING
        draw_center_text(title, title_y, title_font)

        # Place icon on left, time on right
        icon_x = PADDING

        # Calculate vertical center position
        content_height = max(icon.height, _font_height(body_font))
        content_y = (CANVAS_SIZE[1] - content_height) // 2

        # Place icon
        icon_y = content_y + max(0, (content_height - icon.height) // 2)
        current_image.paste(icon, (icon_x, icon_y), icon)

        # Right-align the time text
        text_width = measure_text(text, body_font)
        text_x = CANVAS_SIZE[0] - PADDING - text_width
        text_y = content_y + max(0, (content_height - _font_height(body_font)) // 2)
        draw.text((text_x, text_y), text, font=body_font, fill=(255, 255, 255))

    dartsnut.update_frame_buffer(current_image)


async def render_loop():
    while dartsnut.running:
        try:
            render_frame()
        except Exception as exc:
            print(f"Render error: {exc}")
        await asyncio.sleep(30)


async def main():
    await render_loop()


if __name__ == "__main__":
    asyncio.run(main())
