from __future__ import annotations

import asyncio
import json
import random
import time
from datetime import datetime
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from PIL import Image, ImageDraw, ImageFont
from pydartsnut import Dartsnut

# Display dimensions
CANVAS_WIDTH = 128
CANVAS_HEIGHT = 128
TIME_AREA_HEIGHT = 16  # Reserve bottom 16 pixels for time

# Game board dimensions
CELL_SIZE = 8  # Each cell is 8x8 pixels (doubled from 4x4)
BOARD_COLS = CANVAS_WIDTH // CELL_SIZE  # Fill entire width (16 columns)
BOARD_ROWS = (
    CANVAS_HEIGHT - TIME_AREA_HEIGHT
) // CELL_SIZE  # Fill height minus time area
BOARD_X_OFFSET = 0  # Start at left edge
BOARD_Y_OFFSET = 0  # Start at top

# Game timing
SPAWN_DELAY = 0.3  # Delay before next piece spawns after landing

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
time_format = widget_params.get("timeFormat", "HH:MM")
# Get drop speed from config (total time to fall from top to bottom), default to 1.0 second
drop_speed_str = widget_params.get("dropSpeed", "1.0")
try:
    drop_speed_total = float(drop_speed_str)
except (ValueError, TypeError):
    drop_speed_total = 1.0  # Default to 1 second

# Calculate interval between moves based on total drop time and number of rows
# FALL_INTERVAL is the time between each row movement
FALL_INTERVAL = drop_speed_total / BOARD_ROWS


# Load font
def load_font(font_name: str) -> ImageFont.ImageFont:
    """Load font from local directory, fallback to default."""
    font_path = f"./{font_name}.pil"
    try:
        return ImageFont.load(font_path)
    except OSError:
        return ImageFont.load_default()


time_font = load_font("6x13")

# Tetromino shapes (I, O, T, S, Z, J, L)
# Each shape is defined as a list of (x, y) offsets from the center
TETROMINOES = {
    "I": [(-1, 0), (0, 0), (1, 0), (2, 0)],
    "O": [(0, 0), (1, 0), (0, 1), (1, 1)],
    "T": [(0, 0), (-1, 0), (1, 0), (0, 1)],
    "S": [(0, 0), (1, 0), (0, 1), (-1, 1)],
    "Z": [(0, 0), (-1, 0), (0, 1), (1, 1)],
    "J": [(0, 0), (-1, 0), (1, 0), (-1, 1)],
    "L": [(0, 0), (-1, 0), (1, 0), (1, 1)],
}

# Colors for each tetromino type
TETROMINO_COLORS = {
    "I": (0, 255, 255),  # Cyan
    "O": (255, 255, 0),  # Yellow
    "T": (128, 0, 128),  # Purple
    "S": (0, 255, 0),  # Green
    "Z": (255, 0, 0),  # Red
    "J": (0, 0, 255),  # Blue
    "L": (255, 165, 0),  # Orange
}


class Tetromino:
    """Represents a falling tetromino piece."""

    def __init__(self, shape_type: str, x: int, y: int):
        self.shape_type = shape_type
        self.x = x
        self.y = y
        self.shape = TETROMINOES[
            shape_type
        ].copy()  # Make a copy to avoid modifying original
        self.color = TETROMINO_COLORS[shape_type]

    def rotate_clockwise(self) -> None:
        """Rotate the piece 90 degrees clockwise around (0, 0)."""
        # Rotation formula: (x, y) -> (y, -x)
        self.shape = [(y, -x) for x, y in self.shape]

    def rotate(self, rotations: int) -> None:
        """Rotate the piece by the specified number of 90-degree clockwise rotations."""
        for _ in range(rotations % 4):
            self.rotate_clockwise()

    def get_cells(self) -> list[tuple[int, int]]:
        """Get absolute board coordinates of all cells in this piece."""
        return [(self.x + dx, self.y + dy) for dx, dy in self.shape]

    def can_move(self, dx: int, dy: int, board: list[list[Optional[str]]]) -> bool:
        """Check if piece can move by (dx, dy) without collision."""
        for cell_x, cell_y in self.get_cells():
            new_x, new_y = cell_x + dx, cell_y + dy
            # Check boundaries
            if new_x < 0 or new_x >= BOARD_COLS or new_y >= BOARD_ROWS:
                return False
            if new_y < 0:
                continue  # Allow moving above board temporarily
            # Check collision with placed pieces
            if board[new_y][new_x] is not None:
                return False
        return True

    def move(self, dx: int, dy: int, board: list[list[Optional[str]]]) -> bool:
        """Try to move piece by (dx, dy). Returns True if successful."""
        if self.can_move(dx, dy, board):
            self.x += dx
            self.y += dy
            return True
        return False


class TetrisGame:
    """Main game state and logic."""

    def __init__(self):
        self.board: list[list[Optional[str]]] = [
            [None for _ in range(BOARD_COLS)] for _ in range(BOARD_ROWS)
        ]
        self.current_piece: Optional[Tetromino] = None
        self.last_fall_time = time.time()
        self.spawn_timer = 0.0
        self.game_over = False

    def spawn_piece(self) -> None:
        """Spawn a new random tetromino at a random x position at the top with random rotation."""
        shape_type = random.choice(list(TETROMINOES.keys()))
        spawn_y = 0
        self.current_piece = Tetromino(shape_type, 0, spawn_y)

        # Apply random rotation (0, 1, 2, or 3 rotations = 0°, 90°, 180°, 270°)
        random_rotations = random.randint(0, 3)
        self.current_piece.rotate(random_rotations)

        # Find the min and max x positions for the rotated shape to fit
        shape_offsets = self.current_piece.shape
        min_x_offset = min(dx for dx, dy in shape_offsets)
        max_x_offset = max(dx for dx, dy in shape_offsets)
        shape_width = max_x_offset - min_x_offset + 1

        # Random x position ensuring the entire piece fits within board
        max_spawn_x = BOARD_COLS - shape_width
        spawn_x = random.randint(0, max(0, max_spawn_x))
        self.current_piece.x = spawn_x

        # Check if spawn position is blocked (game over condition)
        if not self.current_piece.can_move(0, 0, self.board):
            self.game_over = True

    def place_piece(self) -> None:
        """Place the current piece on the board."""
        if self.current_piece is None:
            return

        for cell_x, cell_y in self.current_piece.get_cells():
            if 0 <= cell_y < BOARD_ROWS and 0 <= cell_x < BOARD_COLS:
                self.board[cell_y][cell_x] = self.current_piece.shape_type

        self.current_piece = None
        self.spawn_timer = time.time()

    def clear_rows(self) -> None:
        """Clear any filled rows and drop pieces above."""
        rows_to_clear = []
        for y in range(BOARD_ROWS):
            if all(self.board[y][x] is not None for x in range(BOARD_COLS)):
                rows_to_clear.append(y)

        # Remove filled rows from bottom to top
        for y in reversed(rows_to_clear):
            del self.board[y]
            # Add empty row at top
            self.board.insert(0, [None for _ in range(BOARD_COLS)])

    def check_top_reached(self) -> bool:
        """Check if any piece has reached the top row."""
        return any(self.board[0][x] is not None for x in range(BOARD_COLS))

    def reset_game(self) -> None:
        """Reset the game board."""
        self.board = [[None for _ in range(BOARD_COLS)] for _ in range(BOARD_ROWS)]
        self.current_piece = None
        self.last_fall_time = time.time()
        self.spawn_timer = 0.0
        self.game_over = False

    def update(self, dt: float) -> None:
        """Update game state."""
        current_time = time.time()

        # Check if top is reached - reset game
        if self.check_top_reached():
            self.reset_game()
            return

        # Spawn new piece if needed
        if self.current_piece is None:
            if (
                current_time - self.spawn_timer >= SPAWN_DELAY
                or self.spawn_timer == 0.0
            ):
                self.spawn_piece()
                self.last_fall_time = current_time
            return

        # Make piece fall
        if current_time - self.last_fall_time >= FALL_INTERVAL:
            if not self.current_piece.move(0, 1, self.board):
                # Piece can't fall further - place it
                self.place_piece()
                self.clear_rows()
            else:
                self.last_fall_time = current_time


def format_time(time_format: str) -> str:
    """Format current time according to the specified format (location timezone)."""
    now = datetime.now(tz)
    if time_format == "HH:MM":
        return now.strftime("%H:%M")
    elif time_format == "HH:MM AM/PM":
        return now.strftime("%I:%M %p")
    elif time_format == "HH:MM:SS":
        return now.strftime("%H:%M:%S")
    else:
        return now.strftime("%H:%M")  # Default


def render_frame(game: TetrisGame) -> None:
    """Render a single frame."""
    # Create new image
    img = Image.new("RGB", (CANVAS_WIDTH, CANVAS_HEIGHT), (0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Draw placed pieces on board
    for y in range(BOARD_ROWS):
        for x in range(BOARD_COLS):
            shape_type = game.board[y][x]
            if shape_type is not None:
                pixel_x = BOARD_X_OFFSET + (x * CELL_SIZE)
                pixel_y = BOARD_Y_OFFSET + (y * CELL_SIZE)
                color = TETROMINO_COLORS[shape_type]
                # Draw filled cell with slight border
                draw.rectangle(
                    (
                        pixel_x,
                        pixel_y,
                        pixel_x + CELL_SIZE - 1,
                        pixel_y + CELL_SIZE - 1,
                    ),
                    fill=color,
                )
                # Draw inner highlight
                draw.rectangle(
                    (
                        pixel_x + 1,
                        pixel_y + 1,
                        pixel_x + CELL_SIZE - 2,
                        pixel_y + CELL_SIZE - 2,
                    ),
                    fill=tuple(min(255, c + 30) for c in color),
                )

    # Draw current falling piece
    if game.current_piece is not None:
        for cell_x, cell_y in game.current_piece.get_cells():
            if 0 <= cell_y < BOARD_ROWS and 0 <= cell_x < BOARD_COLS:
                pixel_x = BOARD_X_OFFSET + (cell_x * CELL_SIZE)
                pixel_y = BOARD_Y_OFFSET + (cell_y * CELL_SIZE)
                color = game.current_piece.color
                # Draw filled cell
                draw.rectangle(
                    (
                        pixel_x,
                        pixel_y,
                        pixel_x + CELL_SIZE - 1,
                        pixel_y + CELL_SIZE - 1,
                    ),
                    fill=color,
                )
                # Draw inner highlight
                draw.rectangle(
                    (
                        pixel_x + 1,
                        pixel_y + 1,
                        pixel_x + CELL_SIZE - 2,
                        pixel_y + CELL_SIZE - 2,
                    ),
                    fill=tuple(min(255, c + 30) for c in color),
                )

    # Draw time at bottom
    time_str = format_time(time_format)
    time_bbox = time_font.getbbox(time_str)
    time_width = time_bbox[2] - time_bbox[0]
    time_height = time_bbox[3] - time_bbox[1]
    time_x = (CANVAS_WIDTH - time_width) // 2
    time_y = CANVAS_HEIGHT - TIME_AREA_HEIGHT + (TIME_AREA_HEIGHT - time_height) // 2

    draw.text((time_x, time_y), time_str, font=time_font, fill=(255, 255, 255))

    # Update frame buffer
    dartsnut.update_frame_buffer(img)


async def render_loop(game: TetrisGame) -> None:
    """Main rendering loop."""
    last_frame_time = time.time()
    target_fps = 15.0
    frame_duration = 1.0 / target_fps

    while dartsnut.running:
        current_time = time.time()
        dt = current_time - last_frame_time
        last_frame_time = current_time

        # Clamp dt to prevent large jumps
        dt = min(dt, 0.1)

        # Update game
        game.update(dt)

        # Render frame
        try:
            render_frame(game)
        except Exception as exc:
            print(f"Render error: {exc}")

        # Frame rate limiting
        elapsed = time.time() - current_time
        sleep_time = max(0, frame_duration - elapsed)
        if sleep_time > 0:
            await asyncio.sleep(sleep_time)


async def main() -> None:
    """Main entry point."""
    # Wait for dartsnut.running to become True
    wait_count = 0
    while not dartsnut.running:
        wait_count += 1
        if wait_count % 10 == 0:
            print(
                f"Waiting for dartsnut.running to become True... (waited {wait_count * 0.1:.1f}s)"
            )
        await asyncio.sleep(0.1)

    print("Tetris widget starting...")

    # Initialize game
    game = TetrisGame()

    # Initial render
    try:
        render_frame(game)
    except Exception as exc:
        print(f"Initial render error: {exc}")

    # Enter render loop
    await render_loop(game)


if __name__ == "__main__":
    asyncio.run(main())
