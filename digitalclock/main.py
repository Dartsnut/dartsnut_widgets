from __future__ import annotations

import asyncio
import json
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from PIL import Image, ImageDraw, ImageFont

from pydartsnut import Dartsnut

CANVAS_SIZE = (128, 128)
DEFAULT_TIMEZONE = "UTC"

# Initialize Dartsnut
dartsnut = Dartsnut()
widget_params = dartsnut.widget_params


def get_timezone() -> str:
    """Get timezone from widget params location."""
    location_param = widget_params.get("location")
    if location_param:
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


try:
    tz = ZoneInfo(get_timezone())
except ZoneInfoNotFoundError:
    tz = ZoneInfo(DEFAULT_TIMEZONE)

# Default colors
DEFAULT_HOUR_COLOR = "#FF1493"  # Hot Pink
DEFAULT_COLON_COLOR = "#00FFFF"  # Electric Cyan
DEFAULT_MINUTE_COLOR = "#FF1493"  # Hot Pink
DEFAULT_DATE_COLOR = "#00FFFF"  # Electric Cyan

# Display type modes
DISPLAY_TYPE_STANDARD = "Standard"
DISPLAY_TYPE_MILITARY = "Military"


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    """Convert hex color string to RGB tuple."""
    hex_color = hex_color.lstrip("#")
    if len(hex_color) == 3:
        hex_color = "".join([c * 2 for c in hex_color])
    try:
        return tuple(int(hex_color[i : i + 2], 16) for i in (0, 2, 4))
    except (ValueError, IndexError):
        return (0, 255, 255)  # Default to cyan on error


# Get colors from widget params
hour_color_hex = widget_params.get("hourColor", DEFAULT_HOUR_COLOR)
colon_color_hex = widget_params.get("colonColor", DEFAULT_COLON_COLOR)
minute_color_hex = widget_params.get("minuteColor", DEFAULT_MINUTE_COLOR)
date_color_hex = widget_params.get("dateColor", DEFAULT_DATE_COLOR)

hour_color = hex_to_rgb(hour_color_hex)
colon_color = hex_to_rgb(colon_color_hex)
minute_color = hex_to_rgb(minute_color_hex)
date_color = hex_to_rgb(date_color_hex)

# Get display type from widget params
_display_type_raw = widget_params.get("displayType", DISPLAY_TYPE_STANDARD)
if isinstance(_display_type_raw, str):
    _display_type_value = _display_type_raw.strip()
else:
    _display_type_value = str(_display_type_raw)

if _display_type_value == DISPLAY_TYPE_MILITARY:
    display_type = DISPLAY_TYPE_MILITARY
else:
    display_type = DISPLAY_TYPE_STANDARD


def _to_bool(value: object) -> bool:
    """Best-effort conversion of widget param values to bool."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return False


# Blink flag to control whether the separator blinks
blink_enabled = _to_bool(widget_params.get("blink", True))


# Load fonts
def load_font(font_name: str) -> ImageFont.ImageFont:
    """Load font from local directory, fallback to default."""
    font_path = f"./{font_name}.pil"
    try:
        return ImageFont.load(font_path)
    except OSError:
        return ImageFont.load_default()


big_digits_font = load_font("big_digits")
colon_font = load_font("colon")
date_digits_font = load_font("date_digits")

# Create canvas
current_image = Image.new("RGB", CANVAS_SIZE, (0, 0, 0))
draw = ImageDraw.Draw(current_image)


def measure_text(text: str, font: ImageFont.ImageFont) -> int:
    """Measure the width of text in pixels."""
    if not text:
        return 0
    bbox = font.getbbox(text)
    return bbox[2] - bbox[0]


def measure_char(char: str, font: ImageFont.ImageFont) -> int:
    """Measure the width of a single character."""
    return measure_text(char, font)


def render_time(
    time_str: str,
    y: int,
    hour_color: tuple[int, int, int],
    colon_color: tuple[int, int, int],
    minute_color: tuple[int, int, int],
    show_colon: bool = True,
) -> None:
    """
    Render time string (hh:mm) at the specified y position, centered.
    """
    # Gap between characters (in pixels)
    char_gap = 2

    # Parse time string: "HH:MM"
    hour_tens = time_str[0]
    hour_ones = time_str[1]
    colon = ":"
    minute_tens = time_str[3]
    minute_ones = time_str[4]

    # Determine if we should hide the leading hour digit (Standard 12h mode with leading zero)
    hide_hour_tens = display_type == DISPLAY_TYPE_STANDARD and hour_tens == "0"

    # Measure each character (always include leading digit width for centering, even if hidden)
    hour_tens_width = measure_char(hour_tens, big_digits_font)
    hour_ones_width = measure_char(hour_ones, big_digits_font)
    colon_width = measure_char(colon, colon_font)
    minute_tens_width = measure_char(minute_tens, big_digits_font)
    minute_ones_width = measure_char(minute_ones, big_digits_font)

    # Calculate total width including gaps (4 gaps between 5 characters)
    total_width = (
        hour_tens_width
        + hour_ones_width
        + colon_width
        + minute_tens_width
        + minute_ones_width
        + (
            char_gap * 4
        )  # 4 gaps: after hour_tens, after hour_ones, after colon, after minute_tens
    )

    # Center the time label
    x = (CANVAS_SIZE[0] - total_width) // 2

    # If we are hiding the leading hour digit (e.g., 05:23 rendered as 5:23),
    # shift the starting position left by roughly half of that hidden cell
    # so the visible label appears visually centered.
    if hide_hour_tens:
        x -= (hour_tens_width + char_gap) // 2

    # Render each character with gaps and appropriate colors
    if not hide_hour_tens:
        draw.text((x, y), hour_tens, font=big_digits_font, fill=hour_color)
    x += hour_tens_width + char_gap

    draw.text((x, y), hour_ones, font=big_digits_font, fill=hour_color)
    x += hour_ones_width + char_gap

    # Render colon only if show_colon is True (for blinking effect)
    if show_colon:
        draw.text((x, y), colon, font=colon_font, fill=colon_color)
    x += colon_width + char_gap

    draw.text((x, y), minute_tens, font=big_digits_font, fill=minute_color)
    x += minute_tens_width + char_gap

    draw.text((x, y), minute_ones, font=big_digits_font, fill=minute_color)


def render_date(
    date_str: str, y: int, color: tuple[int, int, int] = (255, 255, 255)
) -> None:
    """
    Render date string (dd/mm/yy) at the specified y position, center-aligned.
    """
    # Gap between characters (in pixels)
    char_gap = 1

    # Measure each character
    char_widths = [measure_char(c, date_digits_font) for c in date_str]

    # Calculate total width including gaps
    total_width = sum(char_widths) + (char_gap * (len(date_str) - 1))

    # Center the date label
    x = (CANVAS_SIZE[0] - total_width) // 2

    # Render each character with gaps
    for i, char in enumerate(date_str):
        draw.text((x, y), char, font=date_digits_font, fill=color)
        x += char_widths[i]
        if i < len(date_str) - 1:  # Add gap after each character except the last
            x += char_gap


def render_frame() -> None:
    """Render a single frame with current time and date."""
    # Clear canvas
    draw.rectangle((0, 0, CANVAS_SIZE[0] - 1, CANVAS_SIZE[1] - 1), fill=(0, 0, 0))

    # Get current time and date (location timezone)
    now = datetime.now(tz)
    date_str = now.strftime("%d/%m/%y")

    # Determine time rendering behavior based on display type
    if display_type == DISPLAY_TYPE_MILITARY:
        # Military: 24-hour format, keep leading zero
        time_str = now.strftime("%H:%M")
    else:
        # Standard (default / fallback): 12-hour format, hide leading zero via layout
        time_str = now.strftime("%I:%M")

    # Separator visibility and blink behavior (shared across display types):
    # - blink_enabled = True: colon blinks on even seconds
    # - blink_enabled = False: colon always on (no blink)
    if blink_enabled:
        show_colon = now.second % 2 == 0
    else:
        show_colon = True

    # Calculate vertical positions
    # Time at top
    time_y = 0

    # Date at bottom - measure font height
    date_bbox = date_digits_font.getbbox("0")
    date_height = date_bbox[3] - date_bbox[1]
    date_y = CANVAS_SIZE[1] - date_height - 5  # Bottom padding

    # Render time and date
    render_time(time_str, time_y, hour_color, colon_color, minute_color, show_colon)
    render_date(date_str, date_y, date_color)

    # Update frame buffer
    dartsnut.update_frame_buffer(current_image)


async def render_loop():
    """Main render loop that updates at 2 FPS."""
    # Update at 2 FPS (every 0.5 seconds)
    while dartsnut.running:
        await asyncio.sleep(0.5)  # Update every 0.5 seconds (2 FPS)
        try:
            render_frame()
        except Exception as exc:
            pass


async def main():
    """Main entry point."""
    # Wait for dartsnut.running to become True
    # There may be a gap between our code running and dartsnut turning into running state
    while not dartsnut.running:
        await asyncio.sleep(0.1)  # Check every 100ms

    # Now that dartsnut.running is True, do the first render
    try:
        render_frame()
    except Exception as exc:
        pass

    # Then enter the update loop that updates every minute
    await render_loop()


if __name__ == "__main__":
    asyncio.run(main())
