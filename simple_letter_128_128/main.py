from PIL import Image, ImageDraw, ImageFont
import re
import time
from pydartsnut import Dartsnut

dartsnut = Dartsnut()
main_text = dartsnut.widget_params.get("main_text", "")

# --- Constants and one-time setup ---
DISPLAY_WIDTH = 128
DISPLAY_HEIGHT = 128
FONT_SIZE = 16
MAX_WIDTH = 120
LINE_HEIGHT = 16
SCROLL_SPEED = 10  # pixels per second
BOTTOM_PAUSE_SECONDS = 1.0
SHADOW_COLOR = (40, 40, 40)
TEXT_COLOR = (255, 255, 255)
LINE_COLOR = (160, 0, 0)
TEXT_X = 4
SHADOW_X = 6
TOP_MARGIN = 5
EXTRA_SCROLL_PADDING = 10

# Load font once
font = ImageFont.load_default(size=FONT_SIZE)


def measure_text(text, font):
    """Return width in pixels; use getlength when available, else getbbox."""
    if hasattr(font, "getlength"):
        return font.getlength(text)
    bbox = font.getbbox(text)
    return bbox[2] - bbox[0]


# Text wrapping
def wrap_text(text, font, max_width):
    lines = []
    paragraphs = text.split("\n")
    for para in paragraphs:
        if not para.strip():
            lines.append("")  # Preserve empty lines
            continue
        # Split on whitespace and after punctuation when no space follows (e.g. "Hello,world" -> "Hello,", "world")
        words = [w for w in re.split(r"\s+|(?<=[.,;:!?])(?=[^\s])", para) if w]
        line = ""
        while words:
            if not line:
                test_line = words[0] + " "
            else:
                test_line = line + words[0] + " "
            if measure_text(test_line, font) <= max_width:
                line = test_line
                words.pop(0)
            else:
                if line:
                    lines.append(line.strip())
                    line = ""
                else:
                    # If the word itself is longer than max_width, put it on its own line
                    lines.append(words[0])
                    words.pop(0)
        if line:
            lines.append(line.strip())
    return lines


main_lines = wrap_text(main_text, font, MAX_WIDTH)

# Calculate total text height (baseline-to-baseline) and content height including margins
total_height = LINE_HEIGHT * len(main_lines)
content_height = total_height + TOP_MARGIN

# Scrolling setup
start_time = time.time()


def get_scroll_offset():
    # If all content (including top margin) fits within the display, do not scroll
    if content_height <= DISPLAY_HEIGHT:
        return 0
    elapsed = time.time() - start_time
    # The scrollable range: how far we can move the content while keeping
    # at least one full "page" visible, plus a bit of extra padding at the end.
    scroll_range = content_height + EXTRA_SCROLL_PADDING - DISPLAY_HEIGHT
    if scroll_range <= 0:
        return 0
    # Time needed to scroll from top to bottom once
    scroll_duration = scroll_range / SCROLL_SPEED
    cycle_duration = scroll_duration + BOTTOM_PAUSE_SECONDS
    t = elapsed % cycle_duration
    if t >= scroll_duration:
        # Stay at bottom during the pause interval
        return scroll_range
    return t * SCROLL_SPEED


def render():
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT), (0, 0, 0))
    draw = ImageDraw.Draw(img)

    y_start = TOP_MARGIN - get_scroll_offset()
    for i, line in enumerate(main_lines):
        y = y_start + (i * LINE_HEIGHT)
        # Shadow
        draw.text((SHADOW_X, int(y) + 1), line, font=font, fill=SHADOW_COLOR)
        # Main text
        draw.text((TEXT_X, int(y)), line, font=font, fill=TEXT_COLOR)
        # Red line under text
        line_y = int(y) + LINE_HEIGHT
        draw.line(
            [(TEXT_X, line_y), (DISPLAY_WIDTH - 4, line_y)], fill=LINE_COLOR, width=1
        )

    return img


# Main loop to update and display the widget image
try:
    while dartsnut.running:
        dartsnut.update_frame_buffer(render())
        time.sleep(0.1)  # Can potentially use a shorter sleep time now
except KeyboardInterrupt:
    pass
print("simple_letter_128_128 existing...")
