from __future__ import annotations

import asyncio
import json
import math
import re
from datetime import datetime
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from PIL import Image, ImageDraw, ImageFont
from pydartsnut import Dartsnut

# Initialize Dartsnut
dartsnut = Dartsnut()
widget_params = dartsnut.widget_params

# Constants
DEFAULT_TIMEZONE = "Asia/Hong_Kong"
CANVAS_SIZE = (128, 128)
FRAME_WIDTH = 128

P_COLOR_YEAR = "#0ff"  # Cyan
P_COLOR_MONTH = "#0f0"  # Green
P_COLOR_DAY = "#f00"  # Red
P_COLOR_HOUR = "#ff0"  # Yellow
P_COLOR_MINUTE = "#0ff"  # Cyan
P_COLOR_SECOND = "#f0f"  # Magenta

# Animation state
animation_frame = 0
ANIMATION_DURATION = 300  # frames (10 seconds at 30fps)


def hex_to_rgb(color: str) -> tuple[int, int, int]:
    """Convert hex color to RGB tuple."""
    if not color or not isinstance(color, str):
        return (0, 0, 0)

    # Remove leading # if present
    color = color.lstrip("#")

    # Expand 3 digit hex to 6 digit hex
    if len(color) == 3:
        color = "".join([c * 2 for c in color])

    # Split hex into RGB (should be 6 characters now)
    if len(color) == 6:
        try:
            r = int(color[0:2], 16)
            g = int(color[2:4], 16)
            b = int(color[4:6], 16)
            return (r, g, b)
        except (ValueError, IndexError):
            pass

    return (0, 0, 0)


def rgb_to_hex(r: int, g: int, b: int) -> str:
    """Convert RGB tuple to hex."""
    return f"#{((1 << 24) + (r << 16) + (g << 8) + b):06x}"


def rgb_to_hsl(r: int, g: int, b: int) -> tuple[int, float, float]:
    """Convert RGB to HSL."""
    r = float(r / 255)
    g = float(g / 255)
    b = float(b / 255)
    high = max(r, g, b)
    low = min(r, g, b)
    l = (high + low) / 2

    if high == low:
        h = 0.0
        s = 0.0
    else:
        d = high - low
        s = d / (2 - high - low) if l > 0.5 else d / (high + low)
        if high == r:
            h = (g - b) / d + (6 if g < b else 0)
        elif high == g:
            h = (b - r) / d + 2
        elif high == b:
            h = (r - g) / d + 4
        h /= 6

    return int(round(h * 360)), s, l


def hue_to_rgb(p: float, q: float, t: float) -> float:
    """Helper function for HSL to RGB conversion."""
    if t < 0:
        t += 1
    if t > 1:
        t -= 1
    if t < 1 / 6:
        return p + (q - p) * 6 * t
    if t < 1 / 2:
        return q
    if t < 2 / 3:
        return p + (q - p) * (2 / 3 - t) * 6
    return p


def hsl_to_rgb(h: int, s: float, l: float) -> tuple[int, int, int]:
    """Convert HSL to RGB."""
    h = h / 360
    if s == 0:
        r, g, b = (l,) * 3  # achromatic
    else:
        q = l * (1 + s) if l < 0.5 else l + s - l * s
        p = 2 * l - q
        r = hue_to_rgb(p, q, h + 1 / 3)
        g = hue_to_rgb(p, q, h)
        b = hue_to_rgb(p, q, h - 1 / 3)

    return int(round(r * 255)), int(round(g * 255)), int(round(b * 255))


def lightness(color: str, amount: float) -> str:
    """Adjust lightness of a color."""
    if not color or not isinstance(color, str):
        color = "#000000"
    rgb = hex_to_rgb(color)
    hsl_color = rgb_to_hsl(*rgb)
    h, s, l = hsl_color
    l = l * amount
    return rgb_to_hex(*hsl_to_rgb(h, s, l))


def calc_second_progress(now: datetime) -> float:
    """Calculate second progress as percentage (0-100)."""
    return 100 * now.second / 60


def calc_minute_progress(now: datetime) -> float:
    """Calculate minute progress as percentage (0-100)."""
    return 100 * now.minute / 60


def calc_hour_progress(now: datetime) -> float:
    """Calculate hour progress as percentage (0-100)."""
    return 100 * now.hour / 24


def calc_day_progress(now: datetime) -> float:
    """Calculate day progress as percentage."""
    total_seconds = (now.hour * 60 * 60) + (now.minute * 60) + now.second
    return 100 * total_seconds / (24 * 60 * 60)


def calc_day_progress_custom(
    now: datetime,
    timezone: str,
    start_hour: int,
    start_minute: int,
    end_hour: int,
    end_minute: int,
) -> float:
    """Calculate day progress with custom start/end times."""
    from datetime import timedelta

    try:
        tz = ZoneInfo(timezone)
    except ZoneInfoNotFoundError:
        tz = ZoneInfo(DEFAULT_TIMEZONE)

    today = now.date()

    start_time = datetime(
        today.year, today.month, today.day, start_hour, start_minute, 0, tzinfo=tz
    )
    end_time = datetime(
        today.year, today.month, today.day, end_hour, end_minute, 0, tzinfo=tz
    )

    if now < start_time:
        # If current time is less than start time, still technically in previous day
        now = now + timedelta(days=1)

    if end_time <= start_time or end_time.hour == 0:
        # Move date to next day for end time if duration is negative
        end_time = end_time + timedelta(days=1)

    total_duration = (end_time - start_time).total_seconds()
    elapsed = (now - start_time).total_seconds()

    if total_duration == 0:
        return 0.0

    day_progress = 100 * elapsed / total_duration
    return day_progress


def calc_month_progress(now: datetime, timezone: str) -> float:
    """Calculate month progress as percentage."""
    from calendar import monthrange

    try:
        tz = ZoneInfo(timezone)
    except ZoneInfoNotFoundError:
        tz = ZoneInfo(DEFAULT_TIMEZONE)

    first_day = datetime(now.year, now.month, 1, 0, 0, 0, tzinfo=tz)

    # Get last day of month
    _, last_day_num = monthrange(now.year, now.month)
    last_day = datetime(now.year, now.month, last_day_num, 23, 59, 59, tzinfo=tz)

    total_seconds = (last_day - first_day).total_seconds()
    elapsed_seconds = (now - first_day).total_seconds()

    if total_seconds == 0:
        return 0.0

    return 100 * elapsed_seconds / total_seconds


def calc_year_progress(now: datetime, timezone: str) -> float:
    """Calculate year progress as percentage."""
    from calendar import monthrange

    try:
        tz = ZoneInfo(timezone)
    except ZoneInfoNotFoundError:
        tz = ZoneInfo(DEFAULT_TIMEZONE)

    first_day = datetime(now.year, 1, 1, 0, 0, 0, tzinfo=tz)

    # Get last day of year (Dec 31)
    _, last_day_num = monthrange(now.year, 12)
    last_day = datetime(now.year, 12, last_day_num, 23, 59, 59, tzinfo=tz)

    total_seconds = (last_day - first_day).total_seconds()
    elapsed_seconds = (now - first_day).total_seconds()

    if total_seconds == 0:
        return 0.0

    return 100 * elapsed_seconds / total_seconds


def ease_out(t: float) -> float:
    """Easing function for animation."""
    sqt = t * t
    return sqt / (2.0 * (sqt - t) + 1.0)


def cap_anim(input_val: float) -> float:
    """Cap animation value between 0 and 100."""
    return max(0, min(100, input_val))


def load_font() -> ImageFont.ImageFont:
    """Load larger bitmap font for big widget labels."""
    try:
        # 6x10 is roughly double the height of tom-thumb
        return ImageFont.load("6x10.pil")
    except OSError:
        return ImageFont.load_default()


def get_timezone() -> str:
    """Get timezone from widget params."""
    location_param = widget_params.get("location")
    if location_param:
        # Handle both dict (from conf.json) and string formats
        if isinstance(location_param, dict):
            location = location_param
        elif isinstance(location_param, str):
            try:
                location = json.loads(location_param)
            except (json.JSONDecodeError, TypeError):
                location = None
        else:
            location = None

        if location:
            return location.get("timezone", widget_params.get("$tz", DEFAULT_TIMEZONE))
    return widget_params.get("$tz", DEFAULT_TIMEZONE)


def get_bool_param(key: str, default: bool) -> bool:
    """Get boolean parameter from widget params."""
    value = widget_params.get(key)
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.lower() in ("true", "1", "yes", "on")
    return default


def render_progress_bar(
    draw: ImageDraw.ImageDraw,
    font: ImageFont.ImageFont,
    y: int,
    label: str,
    percent: float,
    col1: tuple[int, int, int],
    col2: tuple[int, int, int],
    col3: tuple[int, int, int],
    anim_progress: float,
    show_labels: bool,
    show_values: bool,
) -> int:
    """Render a progress bar and return the y position for next bar."""
    anim_percent = ease_out(anim_progress / 100) * percent

    # Keep labels in bright white for readability
    label1_color = (255, 255, 255)

    label2_color = col3

    width_max = FRAME_WIDTH - 1
    label_width = 0

    # Draw label if enabled (shifted right by 2px and down by 2px; bars stay in place)
    if show_labels:
        draw.text((2, y + 2), label, font=font, fill=label1_color)
        bbox = font.getbbox(label)
        label_width = bbox[2] - bbox[0] + 4
        width_max -= label_width

    # Draw background bar (fixed dark gray so it's always visible)
    bar_x = label_width
    bar_y = y
    bar_height = 14  # doubled height for big widget rows
    track_color = (32, 32, 32)
    draw.rectangle(
        (bar_x, bar_y, bar_x + width_max - 1, bar_y + bar_height - 1), fill=track_color
    )

    # Draw progress fill
    if anim_percent > 0:
        progress_width = max(1, int(width_max * anim_percent / 100))
        draw.rectangle(
            (bar_x, bar_y, bar_x + progress_width - 1, bar_y + bar_height - 1),
            fill=col2,
        )
        # Draw accent pixel
        if progress_width < width_max:
            draw.rectangle(
                (
                    bar_x + progress_width,
                    bar_y,
                    bar_x + progress_width,
                    bar_y + bar_height - 1,
                ),
                fill=col3,
            )

    # Draw percentage if enabled, aligned to the left edge of the bar and 2px lower
    if show_values:
        percent_text = f"{int(percent * anim_progress / 100)}%"
        text_x = bar_x
        draw.text((text_x, y + 2), percent_text, font=font, fill=label2_color)

    # Increase vertical spacing proportional to bar height
    return y + 20  # doubled row height (bar + spacing)


def render_frame() -> None:
    """Render a single frame."""
    global animation_frame

    # Get timezone
    timezone_str = get_timezone()
    try:
        tz = ZoneInfo(timezone_str)
    except ZoneInfoNotFoundError:
        tz = ZoneInfo(DEFAULT_TIMEZONE)
    now = datetime.now(tz)

    # Get configuration
    show_labels = get_bool_param("show_labels", True)
    show_values = get_bool_param("show_values", True)
    show_second = get_bool_param("show_second", True)
    show_minute = get_bool_param("show_minute", True)
    show_hour = get_bool_param("show_hour", True)
    show_day = get_bool_param("show_day", True)
    show_month = get_bool_param("show_month", True)
    show_year = get_bool_param("show_year", True)
    custom_day = get_bool_param("custom_day", False)

    # Calculate progress
    second_progress = calc_second_progress(now)
    minute_progress = calc_minute_progress(now)
    hour_progress = calc_hour_progress(now)

    if custom_day:
        start_hour = int(widget_params.get("start_hour", "0"))
        start_minute = int(widget_params.get("start_minute", "0"))
        end_hour = int(widget_params.get("end_hour", "0"))
        end_minute = int(widget_params.get("end_minute", "0"))
        day_progress = calc_day_progress_custom(
            now, timezone_str, start_hour, start_minute, end_hour, end_minute
        )
    else:
        day_progress = calc_day_progress(now)

    month_progress = calc_month_progress(now, timezone_str)
    year_progress = calc_year_progress(now, timezone_str)

    # Get colors
    color_second_hex = str(
        widget_params.get("color_second", P_COLOR_SECOND) or P_COLOR_SECOND
    )
    color_minute_hex = str(
        widget_params.get("color_minute", P_COLOR_MINUTE) or P_COLOR_MINUTE
    )
    color_hour_hex = str(widget_params.get("color_hour", P_COLOR_HOUR) or P_COLOR_HOUR)
    color_day_hex = str(widget_params.get("color_day", P_COLOR_DAY) or P_COLOR_DAY)
    color_month_hex = str(
        widget_params.get("color_month", P_COLOR_MONTH) or P_COLOR_MONTH
    )
    color_year_hex = str(widget_params.get("color_year", P_COLOR_YEAR) or P_COLOR_YEAR)

    # Create image
    img = Image.new("RGB", CANVAS_SIZE, (0, 0, 0))
    draw = ImageDraw.Draw(img)
    font = load_font()

    # Calculate animation progress for each bar
    delay = 0
    # Start rows 5px lower to move all rows down visually
    y = 7

    if show_second:
        color = color_second_hex
        col1 = (0, 0, 0)
        base = hex_to_rgb(color)
        col2 = (base[0] // 3, base[1] // 3, base[2] // 3)
        col3 = base
        anim_progress = cap_anim((animation_frame - delay) * 4)
        y = render_progress_bar(
            draw,
            font,
            y,
            "S",
            second_progress,
            col1,
            col2,
            col3,
            anim_progress,
            show_labels,
            show_values,
        )
        delay += 30

    if show_minute:
        color = color_minute_hex
        col1 = (0, 0, 0)
        base = hex_to_rgb(color)
        col2 = (base[0] // 3, base[1] // 3, base[2] // 3)
        col3 = base
        anim_progress = cap_anim((animation_frame - delay) * 4)
        y = render_progress_bar(
            draw,
            font,
            y,
            "M",
            minute_progress,
            col1,
            col2,
            col3,
            anim_progress,
            show_labels,
            show_values,
        )
        delay += 30

    if show_hour:
        color = color_hour_hex
        col1 = (0, 0, 0)
        base = hex_to_rgb(color)
        col2 = (base[0] // 3, base[1] // 3, base[2] // 3)
        col3 = base
        anim_progress = cap_anim((animation_frame - delay) * 4)
        y = render_progress_bar(
            draw,
            font,
            y,
            "H",
            hour_progress,
            col1,
            col2,
            col3,
            anim_progress,
            show_labels,
            show_values,
        )
        delay += 30

    if show_day:
        color = color_day_hex
        col1 = (0, 0, 0)
        base = hex_to_rgb(color)
        col2 = (base[0] // 3, base[1] // 3, base[2] // 3)
        col3 = base
        anim_progress = cap_anim((animation_frame - delay) * 4)
        y = render_progress_bar(
            draw,
            font,
            y,
            "D",
            day_progress,
            col1,
            col2,
            col3,
            anim_progress,
            show_labels,
            show_values,
        )
        delay += 30

    if show_month:
        color = color_month_hex
        col1 = (0, 0, 0)
        base = hex_to_rgb(color)
        col2 = (base[0] // 3, base[1] // 3, base[2] // 3)
        col3 = base
        anim_progress = cap_anim((animation_frame - delay) * 4)
        y = render_progress_bar(
            draw,
            font,
            y,
            "M",
            month_progress,
            col1,
            col2,
            col3,
            anim_progress,
            show_labels,
            show_values,
        )
        delay += 30

    if show_year:
        color = color_year_hex
        col1 = (0, 0, 0)
        base = hex_to_rgb(color)
        col2 = (base[0] // 3, base[1] // 3, base[2] // 3)
        col3 = base
        anim_progress = cap_anim((animation_frame - delay) * 4)
        y = render_progress_bar(
            draw,
            font,
            y,
            "Y",
            year_progress,
            col1,
            col2,
            col3,
            anim_progress,
            show_labels,
            show_values,
        )

    # Update animation frame (one-time intro animation; no looping)
    if animation_frame < ANIMATION_DURATION:
        animation_frame += 1

    # Update frame buffer
    dartsnut.update_frame_buffer(img)


async def render_loop():
    """Main render loop at 30 FPS."""
    while dartsnut.running:
        render_frame()
        await asyncio.sleep(1.0 / 30.0)  # 30 FPS


async def main():
    """Main entry point."""
    # Wait for dartsnut.running to become True
    while not dartsnut.running:
        await asyncio.sleep(0.1)

    # Initial render
    render_frame()

    # Enter render loop
    await render_loop()


if __name__ == "__main__":
    asyncio.run(main())
