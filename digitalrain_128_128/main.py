from __future__ import annotations

import asyncio
import base64
import io
from datetime import datetime
from typing import Optional

from PIL import Image
from pydartsnut import Dartsnut

# Constants
WIDTH = 128
HEIGHT = 128
FRAMES = 72
SEED_GRANULARITY = 60 * 30  # 30 minutes

# Column styles
FAST_COLUMN = {
    "speed": 1,
    "drop_min": 9,
    "drop_variance": 9,
}
NORMAL_COLUMN = {
    "speed": 2,
    "drop_min": 9,
    "drop_variance": 9,
}
SLOW_COLUMN = {
    "speed": 3,
    "drop_min": 7,
    "drop_variance": 5,
}

COLUMN_STYLES = [
    FAST_COLUMN,
    FAST_COLUMN,
    FAST_COLUMN,
    NORMAL_COLUMN,
    NORMAL_COLUMN,
    NORMAL_COLUMN,
    NORMAL_COLUMN,
    NORMAL_COLUMN,
    SLOW_COLUMN,
    SLOW_COLUMN,
]
COLUMN_STYLE_COUNT = len(COLUMN_STYLES)
SECOND_DROP_VARIANCE = 8

# Colors
COLORS = [
    [p.replace("X", v) for v in ("2", "5", "8", "b", "d", "f")]
    for p in ("#00X", "#0X0", "#0XX", "#X00", "#X0X", "#XX0")
]
COLOR_COUNT = len(COLORS)
COLOR_NAMES = {
    "random": 6,
    "random-mono": 7,
    "blue": 0,
    "green": 1,
    "cyan": 2,
    "red": 3,
    "magenta": 4,
    "yellow": 5,
    "multicolor": -1,
}

# Load extracted CHAR_SIZES data
from char_sizes_data import CHAR_SIZES_RAW_DATA


def _decode_images(base64_list: list[str]) -> list[Image.Image]:
    """Decode base64 strings to PIL Images."""
    images = []
    for b64_str in base64_list:
        img_data = base64.b64decode(b64_str)
        img = Image.open(io.BytesIO(img_data)).convert("RGBA")
        images.append(img)
    return images


# Build CHAR_SIZES dictionary with decoded images
CHAR_SIZES = {
    name: {
        "w": w,
        "h": h,
        "columns": (WIDTH // (w + 1)) + 1,
        "rows": (HEIGHT // (h + 1)) + 1,
        "chars": _decode_images(base64_list),
    }
    for name, w, h, base64_list in CHAR_SIZES_RAW_DATA
}

CHAR_COUNT = len(CHAR_SIZES["normal"]["chars"])

dartsnut = Dartsnut()
widget_params = dartsnut.widget_params


def rand(seed: list[int], max_val: int) -> int:
    """Gets a pseudo-random number whose value is between 0 and max_val - 1."""
    seed[0] = (seed[0] * 1103515245 + 12345) & 0xFFFFFFFF
    return (seed[0] >> 16) % max_val


def colors_of(seed: list[int], color_number: int) -> list[str]:
    """Returns the colors structure to use for the given the color_number."""
    # always call rand to try to preserve the seed sequence
    color = rand(seed, COLOR_COUNT)
    if color_number >= 0:
        color = color_number
    return COLORS[color]


def generate_column(
    seed: list[int], char_size: dict, color_number: int
) -> Optional[dict]:
    """Generates the initial state of a column."""
    style = COLUMN_STYLES[rand(seed, COLUMN_STYLE_COUNT)]
    speed = style["speed"]
    drop_size = style["drop_min"] + rand(seed, style["drop_variance"])
    size = FRAMES // speed
    offset = rand(seed, size)
    colors = colors_of(seed, color_number)

    second_drop = None
    if speed == 1 and rand(seed, 7) < 2:
        second_drop = {
            "chars": [rand(seed, CHAR_COUNT) for i in range(char_size["rows"])],
            "mutations": [0 for i in range(char_size["rows"])],
            "offset": offset
            + ((size - SECOND_DROP_VARIANCE) // 2)
            + rand(seed, SECOND_DROP_VARIANCE),
            "drop_size": style["drop_min"] + rand(seed, style["drop_variance"]),
            "colors": colors_of(seed, color_number),
        }

    return {
        "speed": speed,
        "frame_offset": rand(seed, speed),
        "size": size,
        "chars": [rand(seed, CHAR_COUNT) for i in range(char_size["rows"])],
        "mutations": [0 for i in range(char_size["rows"])],
        "offset": offset,
        "drop_size": drop_size,
        "colors": colors,
        "second_drop": second_drop,
    }


def mutate_char(
    seed: list[int],
    char_size: dict,
    chars: list[int],
    mutations: list[int],
    pos: int,
    size: int,
    n: int,
    numerator: int,
    denominator: int,
) -> None:
    """Mutates a single character."""
    index = (pos + n) % size
    if index < char_size["rows"] and rand(seed, denominator) < (
        numerator - mutations[index]
    ):
        chars[index] = rand(seed, CHAR_COUNT)
        mutations[index] += 1


def mutate_chars(
    seed: list[int],
    char_size: dict,
    chars: list[int],
    mutations: list[int],
    pos: int,
    size: int,
    drop_size: int,
) -> None:
    """Mutates the visible characters randomly."""
    for i in range(1, 6):
        mutate_char(
            seed,
            char_size,
            chars,
            mutations,
            -pos,
            size,
            drop_size - i,
            6 - i,
            30,
        )
    for n in range(1, drop_size - 5):
        mutate_char(seed, char_size, chars, mutations, -pos, size, n, 1, 50)


def chars_of(
    char_size: dict, chars: list[int], pos: int, size: int, drop_size: int
) -> list[Optional[tuple[int, int]]]:
    """Returns the on-screen characters."""
    result = [None for i in range(char_size["rows"])]
    for i in range(drop_size):
        index = (-pos + i) % size
        if index < char_size["rows"]:
            result[index] = (chars[index], i)
    return result


def compute_drop(
    seed: list[int],
    char_size: dict,
    speed: int,
    size: int,
    drop: dict,
    f: int,
    do_mutate: bool,
) -> dict:
    """Computes a particular 'drop' of a given column."""
    drop_size = drop["drop_size"]
    chars = drop["chars"]
    mutations = drop["mutations"]
    offset = drop["offset"]
    pos = (f // speed) + offset

    # prevent mutate when offset <= drop_size to prevent
    # flip-flops of visible characters when the animation loops
    if do_mutate and offset > drop_size:
        mutate_chars(seed, char_size, chars, mutations, pos, size, drop_size)

    return {
        "chars": chars_of(char_size, chars, pos, size, drop_size),
        "size": size,
        "drop_size": drop_size,
        "colors": drop["colors"],
    }


def compute_column(
    seed: list[int], char_size: dict, column: Optional[dict], f: int
) -> list[dict]:
    """Computes a particular column (some columns have two drops)."""
    if not column:
        return []

    speed = column["speed"]
    f += column["frame_offset"]
    size = column["size"]
    do_mutate = (f % speed) == 0

    first_drop_column = compute_drop(
        seed,
        char_size,
        speed,
        size,
        column,
        f,
        do_mutate,
    )

    second_drop = column["second_drop"]
    if second_drop:
        second_drop_column = compute_drop(
            seed,
            char_size,
            speed,
            size,
            second_drop,
            f,
            do_mutate,
        )
        return [first_drop_column, second_drop_column]
    else:
        return [first_drop_column]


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


def render_frame(
    seed: list[int], char_size: dict, columns: list[Optional[dict]], f: int, xoffset: int = 0, yoffset: int = 0
) -> Image.Image:
    """Generates a given frame of the animation."""
    frame = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))

    frame_chars = [
        [None for c in range(char_size["columns"])]
        for r in range(char_size["rows"])
    ]
    frame_colors = [
        ["#000" for c in range(char_size["columns"])]
        for r in range(char_size["rows"])
    ]

    for c in range(char_size["columns"]):
        for column in compute_column(seed, char_size, columns[c], f):
            chars = column["chars"]
            drop_size = column["drop_size"]
            colors = column["colors"]
            for i in range(char_size["rows"]):
                if chars[i]:
                    r = char_size["rows"] - i - 1
                    frame_chars[r][c] = chars[i][0]
                    loc = chars[i][1]
                    if loc == 0:
                        frame_colors[r][c] = "#fff"
                    else:
                        color_idx = min(drop_size - loc, 5)
                        if color_idx >= 0 and color_idx < len(colors):
                            frame_colors[r][c] = colors[color_idx]
                        else:
                            frame_colors[r][c] = "#000"

    # Render characters
    # Apply offsets to shift content so last row fits
    for r in range(char_size["rows"]):
        for c in range(char_size["columns"]):
            char_idx = frame_chars[r][c]
            color_hex = frame_colors[r][c]
            x = c * (char_size["w"] + 1) + xoffset
            y = r * (char_size["h"] + 1) + yoffset

            # Skip if completely outside canvas
            if y + char_size["h"] <= 0 or y >= HEIGHT:
                continue

            if char_idx is not None:
                char_img = char_size["chars"][char_idx]
                # Apply color - use character as alpha mask over solid color
                if color_hex and color_hex != "#000":
                    rgb = hex_to_rgb(color_hex)
                    # Get alpha channel from character
                    if char_img.mode == "RGBA":
                        alpha = char_img.split()[3]
                    else:
                        alpha = char_img.convert("L")
                    # Create solid color image with character alpha
                    colored = Image.new("RGBA", char_img.size, (*rgb, 255))
                    colored.putalpha(alpha)
                    char_img = colored

                # Clip character if it extends outside canvas
                if y < 0:
                    # Character starts above canvas, crop from top
                    crop_top = -y
                    if crop_top < char_img.height:
                        char_img = char_img.crop((0, crop_top, char_img.width, char_img.height))
                        y = 0
                    else:
                        continue
                
                if y + char_img.height > HEIGHT:
                    # Character extends below canvas, crop from bottom
                    crop_height = HEIGHT - y
                    if crop_height > 0:
                        char_img = char_img.crop((0, 0, char_img.width, crop_height))
                    else:
                        continue

                frame.paste(char_img, (x, y), char_img if char_img.mode == "RGBA" else None)

    return frame.convert("RGB")


# Initialize animation state
current_seed: Optional[int] = None
current_columns: Optional[list[Optional[dict]]] = None
current_char_size: Optional[dict] = None
current_color_number: Optional[int] = None
current_xoffset: int = 0
current_yoffset: int = 0
frame_index: int = 0


def initialize_animation() -> None:
    """Initialize or reinitialize the animation based on current time."""
    global current_seed, current_columns, current_char_size, current_color_number
    global current_xoffset, current_yoffset, frame_index

    # Get seed from config or time
    seed_param = widget_params.get("seed")
    if seed_param:
        seed_val = int(seed_param)
    else:
        seed_val = int(datetime.now().timestamp()) // SEED_GRANULARITY

    # rand can't assign seed directly, so need to make this a mutable thing
    seed = [seed_val]

    # Get color
    color_options = (
        [i for i in range(COLOR_COUNT)]
        + [rand(seed, COLOR_COUNT + 1) - 1, rand(seed, COLOR_COUNT)]
    )
    color_name = widget_params.get("color", "green")
    color_number = COLOR_NAMES.get(color_name, COLOR_NAMES["random"])
    if color_number >= 0:
        color_number = color_options[color_number]

    char_size_name = widget_params.get("char_size", "normal")
    char_size = CHAR_SIZES.get(char_size_name) or CHAR_SIZES["normal"]

    # Initialize the columns
    columns = [
        generate_column(seed, char_size, color_number)
        for i in range(char_size["columns"])
    ]

    # occasionally blow a column away
    if rand(seed, 25) == 0 and char_size["columns"] > 2:
        columns[rand(seed, char_size["columns"] - 2) + 1] = None

    # vary the x-offset and y-offset for more interesting variety
    xoffset = -rand(seed, max(char_size["w"], 2))
    yoffset = -rand(seed, max(char_size["h"], 2))

    # Store state
    current_seed = seed_val
    current_columns = columns
    current_char_size = char_size
    current_color_number = color_number
    current_xoffset = xoffset
    current_yoffset = yoffset
    frame_index = 0


def render_current_frame() -> None:
    """Render the current frame and update the buffer."""
    global frame_index

    # Check if we need to reinitialize (new 30-minute period)
    seed_val = int(datetime.now().timestamp()) // SEED_GRANULARITY
    if current_seed is None or seed_val != current_seed:
        initialize_animation()

    # Create seed list for this frame
    seed = [current_seed]

    # Generate frame with offsets applied during rendering
    frame = render_frame(seed, current_char_size, current_columns, frame_index, current_xoffset, current_yoffset)

    dartsnut.update_frame_buffer(frame)

    # Advance to next frame
    frame_index = (frame_index + 1) % FRAMES


async def render_loop() -> None:
    """Main animation loop."""
    initialize_animation()
    while dartsnut.running:
        try:
            render_current_frame()
        except Exception as exc:
            print(f"Render error: {exc}")
        await asyncio.sleep(0.03)  # 30ms delay


async def main() -> None:
    """Main entry point."""
    if not dartsnut.running:
        return
    await render_loop()


if __name__ == "__main__":
    asyncio.run(main())

