from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from PIL import Image, ImageDraw, ImageFont
from pydartsnut import Dartsnut

CANVAS_SIZE = (128, 128)

TIME_FORMATS: dict[str, Optional[Tuple[str, str]]] = {
    "No clock": None,
    "12 hour": ("%I:%M", "%I %M"),
    "24 hour": ("%H:%M", "%H %M"),
}

LUNARDAYS = 29.53058770576
LUNARSECONDS = LUNARDAYS * (24 * 60 * 60)
FIRSTMOON = 947182440  # Saturday, 6 January 2000 18:14:00 UTC

NUM_PHASES = 8
PHASE_CHANGES = [
    0,
    1,
    6.38264692644,
    8.38264692644,
    13.76529385288,
    15.76529385288,
    21.14794077932,
    23.14794077932,
    28.53058770576,
    29.53058770576,
]

MOON_PHASES = {
    "en": [
        "New Moon",
        "Waxing Crescent",
        "First Quarter",
        "Waxing Gibbous",
        "Full Moon",
        "Waning Gibbous",
        "Last Quarter",
        "Waning Crescent",
        "New Moon",
    ],
}

ASSETS_DIR = Path(__file__).parent / "assets"

# Layout constants for 128x128
TOP_SECTION_HEIGHT = 85  # Top 2/3 of screen
BOTTOM_SECTION_HEIGHT = 43  # Bottom 1/3 of screen
BOTTOM_SECTION_START = TOP_SECTION_HEIGHT


def _load_phase_images() -> list[Image.Image]:
    """Load phase images from PNG files."""
    images: list[Image.Image] = []
    for idx in range(9):  # 9 phase images (00-08)
        image_path = ASSETS_DIR / f"phase_{idx:02d}.png"
        if image_path.exists():
            images.append(Image.open(image_path).convert("RGBA"))
        else:
            raise FileNotFoundError(f"Missing phase image: {image_path}")
    return images


def _load_zh_label_images() -> list[Image.Image]:
    """Load Chinese label images from PNG files."""
    images: list[Image.Image] = []
    for idx in range(8):  # 8 Chinese label images (00-07)
        image_path = ASSETS_DIR / f"phase_label_zh_{idx:02d}.png"
        if image_path.exists():
            images.append(Image.open(image_path).convert("RGBA"))
        else:
            raise FileNotFoundError(f"Missing Chinese label image: {image_path}")
    return images


PHASE_IMAGES = _load_phase_images()
PHASE_LABEL_IMAGES_ZH = _load_zh_label_images()

dartsnut = Dartsnut()
widget_params = dartsnut.widget_params

DEFAULT_TIMEZONE = "UTC"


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

# Default to equator (northern hemisphere)
latitude = 0.0
hemisphere_north = True

display_text = widget_params.get("display_text", "en").lower()
if display_text not in {"en", "zh", "none"}:
    display_text = "en"

time_format_key = widget_params.get("time_format", "No clock")
time_format = TIME_FORMATS.get(time_format_key)


def parse_bool(value, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return value != 0
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


blink_time = parse_bool(widget_params.get("blink_time", False))
clock_has_shadow = parse_bool(widget_params.get("has_shadow", False))

FONT_CANDIDATES_LABEL = [
    "6x13.pil",
    "tom-thumb.pil",
]

FONT_CANDIDATES_CLOCK = [
    "10x20.pil",
    "6x13.pil",
    "tom-thumb.pil",
]


def load_font(font_candidates: list[str]) -> ImageFont.ImageFont:
    for path in font_candidates:
        try:
            if path.endswith(".pil"):
                return ImageFont.load(path)
            return ImageFont.truetype(path, 12)
        except OSError:
            continue
    return ImageFont.load_default()


# Use larger fonts for 128x128 canvas
label_font = load_font(FONT_CANDIDATES_LABEL)
clock_font = load_font(FONT_CANDIDATES_CLOCK)
_clock_bbox = clock_font.getbbox("Ay")
CLOCK_TEXT_HEIGHT = _clock_bbox[3] - _clock_bbox[1]
PHASE_CLOCK_SPACING = 4

current_image = Image.new("RGB", CANVAS_SIZE, (0, 0, 0))
draw = ImageDraw.Draw(current_image)


def measure_text(text: str, font: ImageFont.ImageFont) -> int:
    if not text:
        return 0
    bbox = font.getbbox(text)
    return bbox[2] - bbox[0]


def trim_leading_zero(value: str) -> str:
    if value.startswith("0") and len(value) > 1:
        return value[1:]
    return value


def compute_phase(now_utc: datetime) -> tuple[int, int]:
    seconds_since = (now_utc.timestamp() - FIRSTMOON) % LUNARSECONDS
    current_day = (seconds_since / LUNARSECONDS) * LUNARDAYS
    phase_idx = 0
    image_idx = NUM_PHASES if not hemisphere_north else 0
    for idx in range(NUM_PHASES):
        if PHASE_CHANGES[idx] < current_day <= PHASE_CHANGES[idx + 1]:
            phase_idx = idx
            image_idx = idx if hemisphere_north else NUM_PHASES - idx
            break
    image_idx = max(0, min(image_idx, len(PHASE_IMAGES) - 1))
    return phase_idx, image_idx


def resolve_phase_label(idx: int) -> tuple[Optional[str], Optional[Image.Image]]:
    if display_text == "none":
        return None, None
    if display_text == "zh":
        clamped = max(0, min(idx, len(PHASE_LABEL_IMAGES_ZH) - 1))
        return None, PHASE_LABEL_IMAGES_ZH[clamped]
    labels = MOON_PHASES.get(display_text, MOON_PHASES["en"])
    clamped = max(0, min(idx, len(labels) - 1))
    return labels[clamped], None


def format_time_strings(now_local: datetime) -> tuple[Optional[str], Optional[str]]:
    if not time_format:
        return None, None
    primary_fmt, blink_fmt = time_format
    primary = now_local.strftime(primary_fmt)
    blink_value = now_local.strftime(blink_fmt)
    if "%I" in primary_fmt:
        primary = trim_leading_zero(primary)
        blink_value = trim_leading_zero(blink_value)
    return primary, blink_value


def draw_clock_text(text: str, x: int, y: int) -> None:
    if not text:
        return
    if clock_has_shadow:
        shadow_layers = [
            ((3, 0), (0, 0, 0)),
            ((1, 0), (34, 34, 34)),
            ((0, 1), (34, 34, 34)),
            ((1, 1), (68, 68, 68)),
        ]
        for (dx, dy), color in shadow_layers:
            draw.text((x + dx, y + dy), text, font=clock_font, fill=color)
        draw.text((x, y), text, font=clock_font, fill=(170, 170, 170))
    else:
        draw.text((x, y), text, font=clock_font, fill=(255, 255, 255))


def _phase_text_height() -> int:
    bbox = label_font.getbbox("Ay")
    return bbox[3] - bbox[1]


def wrap_phase_text(text: str, available_width: int) -> list[str]:
    if not text:
        return []
    available_width = max(1, available_width)
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    current_line = ""
    for word in words:
        candidate = word if not current_line else f"{current_line} {word}"
        if current_line and measure_text(candidate, label_font) > available_width:
            lines.append(current_line)
            current_line = word
        else:
            current_line = candidate
    if current_line:
        lines.append(current_line)
    return lines


def draw_phase_lines(lines: list[str], x: int, y: int) -> None:
    if not lines:
        return
    widest_line = max((measure_text(line, label_font) for line in lines), default=0)
    if widest_line == 0:
        return
    max_x = max(0, CANVAS_SIZE[0] - widest_line)
    x = max(0, min(x, max_x))
    line_height = _phase_text_height() + 1
    for idx, line in enumerate(lines):
        draw.text(
            (x, y + idx * line_height), line, font=label_font, fill=(255, 255, 255)
        )


def render_frame() -> None:
    draw.rectangle((0, 0, CANVAS_SIZE[0] - 1, CANVAS_SIZE[1] - 1), fill=(0, 0, 0))
    now_utc = datetime.now(timezone.utc)
    now_local = datetime.now(tz)

    phase_idx, image_idx = compute_phase(now_utc)
    phase_image = PHASE_IMAGES[image_idx]
    # Double the size of the phase image
    original_w, original_h = phase_image.size
    moon_w, moon_h = original_w * 2, original_h * 2
    phase_image = phase_image.resize((moon_w, moon_h), Image.Resampling.LANCZOS)

    # Place moon image in top 2/3, centered horizontally and vertically
    moon_x = max(0, (CANVAS_SIZE[0] - moon_w) // 2)
    moon_y = max(0, (TOP_SECTION_HEIGHT - moon_h) // 2)
    current_image.paste(phase_image, (moon_x, moon_y), phase_image)

    # Prepare text/clock for bottom 1/3 section
    phase_text, zh_image = resolve_phase_label(phase_idx)

    phase_lines: list[str] = []
    phase_height = 0
    if zh_image:
        phase_height = zh_image.height
    elif phase_text:
        # Use full width of canvas for text wrapping
        available_width = CANVAS_SIZE[0] - 8  # Leave some padding
        phase_lines = wrap_phase_text(phase_text, available_width)
        line_height = _phase_text_height() + 1
        phase_height = len(phase_lines) * line_height

    clock_main, clock_blink = format_time_strings(now_local)
    clock_text = clock_main
    if blink_time and clock_blink:
        blink_state = int(now_local.timestamp()) % 2 == 0
        clock_text = clock_main if blink_state else clock_blink

    clock_height = CLOCK_TEXT_HEIGHT if clock_text else 0
    spacing = PHASE_CLOCK_SPACING if phase_height and clock_height else 0
    total_height = phase_height + clock_height + spacing

    # Center content vertically in bottom section
    bottom_section_center = BOTTOM_SECTION_START + (BOTTOM_SECTION_HEIGHT // 2)
    start_y = bottom_section_center - (total_height // 2)

    # Draw phase label (centered horizontally)
    label_y = start_y
    if zh_image:
        label_x = max(0, (CANVAS_SIZE[0] - zh_image.width) // 2)
        current_image.paste(zh_image, (label_x, label_y), zh_image)
    elif phase_lines:
        # Center the widest line
        widest_line = max(
            (measure_text(line, label_font) for line in phase_lines), default=0
        )
        label_x = max(0, (CANVAS_SIZE[0] - widest_line) // 2)
        draw_phase_lines(phase_lines, label_x, label_y)

    # Draw clock (centered horizontally)
    if clock_text:
        clock_width = measure_text(clock_text, clock_font)
        clock_x = max(0, (CANVAS_SIZE[0] - clock_width) // 2)
        clock_y = start_y if not phase_height else label_y + phase_height + spacing
        draw_clock_text(clock_text, clock_x, clock_y)

    dartsnut.update_frame_buffer(current_image)


async def render_loop():
    while dartsnut.running:
        try:
            render_frame()
        except Exception as exc:
            print(f"Render error: {exc}")
        await asyncio.sleep(0.5)


async def main():
    if not dartsnut.running:
        return
    await render_loop()


if __name__ == "__main__":
    asyncio.run(main())
