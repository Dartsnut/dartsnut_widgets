from __future__ import annotations

import base64
import io
import json
import math
import time
from datetime import datetime
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from PIL import Image, ImageDraw, ImageFont
from pydartsnut import Dartsnut

CANVAS_SIZE = (64, 32)
DEFAULT_TIMEZONE = "UTC"

PRESENT_ICON_B64 = "R0lGODlhEgAOAPeWAP8AAPYVGP8AAQF1Ef8lMv8mM4swD0FYCgCLEwBUCAttBP85QQBRB+AZDv8UHACEE/8DBP8DB/oNDfwiJRVxBdgCAv8aM/8gLgCfF/8VHuUAABB8D/AAAQ5tBACMDgCPDP8qLQCeGPwpKzplDgyRHQCTFj5oD/9FS/8KFDVyEwKjGP85TQCADkVWCgCCC/81OO4XF/AMDPQ5OgBwCApoDf8iK/8wM/IsLo9IIwCICu4AAD9LAACsEv9RXf9QVBpjCxh1ChxlABRhC9IPCGNlIRBzCgmHEAB5EACDEQtxCixPAACQC/QxPABtDkBaCv8ACgSRFAN1EP8tNgCNEwBmDP8tNNkAAOMjHf8RFw96EP9ITOYDAyZ0CxN4DPwUF+8CAuwAAP8PGB96CvEoKBSADwB2D0hxFgCPCxN2EACZFTRNCWw/Bu81NQCZFlY+BwCAEeBANwtsBP88PgCcF+8BAf+LlAB5BwCGEgBhC/8VK/UiI/8WGpM2ByRxD/8eJqhOPhpoBv9AQ+8AAACFCf8MJQCaF/8JF/8iLACGBP8XM/QAAP82QTJMAvAgIuElHQBuDv8lLf8+Tf9ETgCCEQFwDQCYEgAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACH/C1hNUCBEYXRhWE1QPD94cGFja2V0IGJlZ2luPSLvu78iIGlkPSJXNU0wTXBDZWhpSHpyZVN6TlRjemtjOWQiPz4gPHg6eG1wbWV0YSB4bWxuczp4PSJhZG9iZTpuczptZXRhLyIgeDp4bXB0az0iQWRvYmUgWE1QIENvcmUgNy4xLWMwMDAgNzkuOWNjYzRkZTkzLCAyMDIyLzAzLzE0LTE0OjA3OjIyICAgICAgICAiPiA8cmRmOlJERiB4bWxuczpyZGY9Imh0dHA6Ly93d3cudzMub3JnLzE5OTkvMDIvMjItcmRmLXN5bnRheC1ucyMiPiA8cmRmOkRlc2NyaXB0aW9uIHJkZjphYm91dD0iIiB4bWxuczp4bXBNTT0iaHR0cDovL25zLmFkb2JlLmNvbS94YXAvMS4wL21tLyIgeG1sbnM6c3RSZWY9Imh0dHA6Ly9ucy5hZG9iZS5jb20veGFwLzEuMC9zVHlwZS9SZXNvdXJjZVJlZiMiIHhtbG5zOnhtcD0iaHR0cDovL25zLmFkb2JlLmNvbS94YXAvMS4wLyIgeG1wTU06T3JpZ2luYWxEb2N1bWVudElEPSJ4bXAuZGlkOjJhOGJlNzFjLTdhOGEtNzU0MC04Mjg2LWQzNDg5ZWUxMGUxOCIgeG1wTU06RG9jdW1lbnRJRD0ieG1wLmRpZDpFNzA3RTA5QzY0M0QxMUVEOTNEQ0QwNjUwRTJDNUEwOCIgeG1wTU06SW5zdGFuY2VJRD0ieG1wLmlpZDpFNzA3RTA5QjY0M0QxMUVEOTNEQ0QwNjUwRTJDNUEwOCIgeG1wOkNyZWF0b3JUb29sPSJBZG9iZSBQaG90b3Nob3AgMjMuMyAoV2luZG93cykiPiA8eG1wTU06RGVyaXZlZEZyb20gc3RSZWY6aW5zdGFuY2VJRD0ieG1wLmlpZDoxOWIzNTdlNi1mM2ZjLTQxNDktOTYyOC1mMWRjYzFhNDAyMTUiIHN0UmVmOmRvY3VtZW50SUQ9InhtcC5kaWQ6MmE4YmU3MWMtN2E4YS03NTQwLTgyODYtZDM0ODllZTEwZTE4Ii8+IDwvcmRmOkRlc2NyaXB0aW9uPiA8L3JkZjpSREY+IDwveDp4bXBtZXRhPiA8P3hwYWNrZXQgZW5kPSJyIj8+Af/+/fz7+vn49/b19PPy8fDv7u3s6+rp6Ofm5eTj4uHg397d3Nva2djX1tXU09LR0M/OzczLysnIx8bFxMPCwcC/vr28u7q5uLe2tbSzsrGwr66trKuqqainpqWko6KhoJ+enZybmpmYl5aVlJOSkZCPjo2Mi4qJiIeGhYSDgoGAf359fHt6eXh3dnV0c3JxcG9ubWxramloZ2ZlZGNiYWBfXl1cW1pZWFdWVVRTUlFQT05NTEtKSUhHRkVEQ0JBQD8+PTw7Ojk4NzY1NDMyMTAvLi0sKyopKCcmJSQjIiEgHx4dHBsaGRgXFhUUExIREA8ODQwLCgkIBwYFBAMCAQAAIfkEAQAAlgAsAAAAABIADgAACM0ALQkU+CjEwDJHBipsMrAQJSSWqGBo80ChJQYIpnhwMceSGid9LNFQoTDBQD5EhKRhYWfGGyhZ3Fi6UwKPQBSJDKBRsuYPjh0DoojhMknhDQJBPjCxYCgPoSIKFl2wyCFDikFsqoABsaDDhgJYLDaKNKKSBj8wIAAg0cWBCIsxnpg4c2WPoECSklA4NMHiGCkHljjSQsfHiThAwnixKGNFC0Rw6nwBEMEIoB42LFpSZIZHAwE6XkDKQSaA5oE/htSQIEcPo9OaK2yxAjsgADs="


def decode_icon(data: str) -> Image.Image:
    return Image.open(io.BytesIO(base64.b64decode(data))).convert("RGBA")


FONT_CANDIDATES_10x20 = [
    "10x20.pil",
]

FONT_CANDIDATES_3x5 = [
    "CG-pixel-3x5-mono.pil",
]

FONT_CANDIDATES_4x5 = [
    "CG-pixel-4x5-mono.pil",
]


def load_font(font_candidates: list[str]) -> ImageFont.ImageFont:
    for path in font_candidates:
        try:
            if path.endswith(".pil"):
                return ImageFont.load(path)
            return ImageFont.truetype(path, 10)
        except OSError:
            continue
    return ImageFont.load_default()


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

present_icon = decode_icon(PRESENT_ICON_B64)
font_10x20 = load_font(FONT_CANDIDATES_10x20)
font_3x5 = load_font(FONT_CANDIDATES_3x5)
font_4x5 = load_font(FONT_CANDIDATES_4x5)

# Image and draw will be recreated each frame


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    """Convert hex color to RGB tuple."""
    if not hex_color or hex_color == "#000":
        return (0, 0, 0)
    hex_color = hex_color.lstrip("#")
    if not hex_color:
        return (0, 0, 0)
    # Handle 3-character hex codes (e.g., "002" -> "000022")
    if len(hex_color) == 3:
        hex_color = "".join(c * 2 for c in hex_color)
    elif len(hex_color) != 6:
        return (0, 0, 0)
    try:
        return tuple(int(hex_color[i : i + 2], 16) for i in (0, 2, 4))
    except (ValueError, IndexError):
        return (0, 0, 0)


def measure_text(text: str, font: ImageFont.ImageFont) -> tuple[int, int]:
    if not text:
        return (0, 0)
    bbox = font.getbbox(text)
    return (bbox[2] - bbox[0], bbox[3] - bbox[1])


def _font_height(font: ImageFont.ImageFont) -> int:
    bbox = font.getbbox("Ay")
    return bbox[3] - bbox[1]


def render_frame() -> None:
    current_image = Image.new("RGB", CANVAS_SIZE, (0, 0, 0))
    draw = ImageDraw.Draw(current_image)

    now = datetime.now(tz)
    today = datetime(now.year, now.month, now.day, tzinfo=tz)
    current_xmas = datetime(now.year, 12, 25, tzinfo=tz)

    if today > current_xmas:
        current_xmas = datetime(now.year + 1, 12, 25, tzinfo=tz)

    # Format date as "Jan 02, 2006" (zero-padded day)
    month_abbr = current_xmas.strftime("%b")
    day = current_xmas.strftime("%d")
    year = current_xmas.strftime("%Y")
    xmas_datestring = f"{month_abbr} {day}, {year}"

    date_diff = current_xmas - now
    days = math.ceil(date_diff.total_seconds() / (24 * 3600))

    description = "{} left".format("Day" if days == 1 else "Days")

    # Render present icon at (0, 0) in a 32x16 box
    icon_x = 0
    icon_y = 0
    icon_box_w = 32
    icon_box_h = 16
    # Center icon in box
    icon_paste_x = icon_x + (icon_box_w - present_icon.width) // 2
    icon_paste_y = icon_y + (icon_box_h - present_icon.height) // 2
    current_image.paste(present_icon, (icon_paste_x, icon_paste_y), present_icon)

    # Render days count at (32, 0) in a 32x16 box
    days_text = str(days)
    days_bbox = font_10x20.getbbox(days_text)
    days_width = days_bbox[2] - days_bbox[0]
    days_height = days_bbox[3] - days_bbox[1]
    days_x = 32
    days_y = 0
    days_box_w = 32
    days_box_h = 16
    # Center text in box, accounting for bbox offsets
    days_text_x = days_x + (days_box_w - days_width) // 2 - days_bbox[0]
    days_text_y = days_y + (days_box_h - days_height) // 2 - days_bbox[1]
    draw.text(
        (days_text_x, days_text_y), days_text, font=font_10x20, fill=(255, 255, 255)
    )

    # Render description at (0, 16) in a 64x8 box
    desc_bbox = font_3x5.getbbox(description)
    desc_width = desc_bbox[2] - desc_bbox[0]
    desc_height = desc_bbox[3] - desc_bbox[1]
    desc_x = 0
    desc_y = 16
    desc_box_w = 64
    desc_box_h = 8
    # Center text in box, accounting for bbox offsets
    desc_text_x = desc_x + (desc_box_w - desc_width) // 2 - desc_bbox[0]
    desc_text_y = desc_y + (desc_box_h - desc_height) // 2 - desc_bbox[1]
    draw.text(
        (desc_text_x, desc_text_y), description, font=font_3x5, fill=(255, 255, 255)
    )

    # Render date string at (0, 24) in a 64x8 box
    date_bbox = font_4x5.getbbox(xmas_datestring)
    date_width = date_bbox[2] - date_bbox[0]
    date_height = date_bbox[3] - date_bbox[1]
    date_x = 0
    date_y = 24
    date_box_w = 64
    date_box_h = 8
    # Center text in box, accounting for bbox offsets
    date_text_x = date_x + (date_box_w - date_width) // 2 - date_bbox[0]
    date_text_y = date_y + (date_box_h - date_height) // 2 - date_bbox[1]
    draw.text(
        (date_text_x, date_text_y), xmas_datestring, font=font_4x5, fill=(255, 255, 255)
    )

    dartsnut.update_frame_buffer(current_image)


def main():
    while dartsnut.running:
        render_frame()
        # 1 frame per second
        time.sleep(1)


if __name__ == "__main__":
    main()
