from __future__ import annotations

import asyncio
import base64
import io
import math
import time

from PIL import Image, ImageDraw
from pydartsnut import Dartsnut

FRAME_WIDTH = 64
FRAME_HEIGHT = 32

# Base64 encoded DVD logo image
IMAGE_B64 = """iVBORw0KGgoAAAANSUhEUgAAAA8AAAAJCAYAAADtj3ZXAAAAQUlEQVQokWNgwA3+I2Fc8hgK/iPR//HwMWxhYMBuEDZDcSpCNwiX4VhdgK4AlxiKBnRMUB5fiBJyIUHnE6WQZJsBSnw7xZmNBscAAAAASUVORK5CYII="""

COLORS = [
    "#0ef",  # light blue
    "#f70",  # orange
    "#02f",  # dark blue
    "#fe0",  # yellow
    "#f20",  # red
    "#f08",  # pink
    "#b0f",  # purple
]

dartsnut = Dartsnut()

# Decode the base64 image
dvd_logo_image = Image.open(io.BytesIO(base64.b64decode(IMAGE_B64))).convert("RGBA")
logo_width, logo_height = dvd_logo_image.size


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    """Convert hex color to RGB tuple."""
    hex_color = hex_color.lstrip("#")
    if len(hex_color) == 3:
        hex_color = "".join(c * 2 for c in hex_color)
    try:
        return tuple(int(hex_color[i : i + 2], 16) for i in (0, 2, 4))
    except (ValueError, IndexError):
        return (0, 238, 255)  # default to light blue


def get_state(index: int) -> dict:
    """Calculate the state (position, velocity, color) for a given frame index."""
    num_x_positions = FRAME_WIDTH - logo_width
    num_y_positions = FRAME_HEIGHT - logo_height

    num_x_hits = index // num_x_positions if num_x_positions > 0 else 0
    vel_x = 1 if num_x_hits % 2 == 0 else -1

    num_y_hits = index // num_y_positions if num_y_positions > 0 else 0
    vel_y = 1 if num_y_hits % 2 == 0 else -1

    num_x_states = num_x_positions * 2 if num_x_positions > 0 else 1
    pos_x = (index % num_x_states) + 1 if num_x_states > 0 else 1
    if vel_x != 1:
        pos_x = num_x_states - pos_x

    num_y_states = num_y_positions * 2 if num_y_positions > 0 else 1
    pos_y = (index % num_y_states) + 1 if num_y_states > 0 else 1
    if vel_y != 1:
        pos_y = num_y_states - pos_y

    num_corner_hits = (
        index // (num_x_positions * num_y_positions)
        if (num_x_positions > 0 and num_y_positions > 0)
        else 0
    )
    num_hits = num_x_hits + num_y_hits - num_corner_hits
    color = COLORS[num_hits % len(COLORS)]

    return {
        "pos_x": pos_x,
        "pos_y": pos_y,
        "vel_x": vel_x,
        "vel_y": vel_y,
        "color": color,
    }


def render_frame() -> None:
    """Render a single frame of the DVD logo animation."""
    current_image = Image.new("RGB", (FRAME_WIDTH, FRAME_HEIGHT), (0, 0, 0))
    draw = ImageDraw.Draw(current_image)

    # Calculate current frame index based on time
    delay_ms = 100
    frames_per_second = 1000.0 / delay_ms
    now_seconds = time.time()
    frames_since_epoch = int(now_seconds * frames_per_second)

    num_states = logo_width * logo_height * len(COLORS) * 2
    if num_states == 0:
        num_states = 1
    index = frames_since_epoch % num_states

    state = get_state(index)

    # Get color as RGB
    bg_color = hex_to_rgb(state["color"])

    # Draw colored background box
    draw.rectangle(
        (
            state["pos_x"],
            state["pos_y"],
            state["pos_x"] + logo_width - 1,
            state["pos_y"] + logo_height - 1,
        ),
        fill=bg_color,
    )

    # Paste the DVD logo image on top
    current_image.paste(
        dvd_logo_image, (state["pos_x"], state["pos_y"]), dvd_logo_image
    )

    dartsnut.update_frame_buffer(current_image)


async def render_loop():
    """Main rendering loop."""
    while dartsnut.running:
        try:
            render_frame()
        except Exception as exc:
            print(f"Render error: {exc}")
        await asyncio.sleep(0.1)  # 100ms delay


async def main():
    if not dartsnut.running:
        return
    await render_loop()


if __name__ == "__main__":
    asyncio.run(main())
