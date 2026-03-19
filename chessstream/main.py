import asyncio
import json
import os
from typing import Optional

import aiohttp
from PIL import Image, ImageDraw, ImageFont
from pydartsnut import Dartsnut

dartsnut = Dartsnut()
widget_params = dartsnut.widget_params

# Global sizing for board and pieces (board is 96x96 with 12px squares)
SQUARE_SIZE = 12
PIECE_SIZE = 10
BOARD_PIXELS = 8 * SQUARE_SIZE  # 96px
BOARD_OFFSET_Y = 16  # move board down by 16px
CANVAS_SIZE = (128, 128)

# Global state
rating_diff = 0
fen_str: Optional[str] = None  # Latest FEN
last_move: Optional[str] = None
white_name: Optional[str] = None
black_name: Optional[str] = None

# Load chess piece images
piece_images: dict[str, Image.Image] = {}
piece_types = ["p", "n", "b", "r", "q", "k", "P", "N", "B", "R", "Q", "K"]


# Load fonts
def load_font(size: int) -> ImageFont.FreeTypeFont:
    """Load PICO-8.ttf font at specified size."""
    try:
        return ImageFont.truetype("PICO-8.ttf", size)
    except OSError:
        return ImageFont.load_default()


font = load_font(16)
name_font = load_font(14)
name_lower_font = load_font(10)
move_font = load_font(12)

# Load piece images
for piece in piece_types:
    color = "" if piece.isupper() else "1"
    piece_name = {
        "p": "pawn",
        "n": "knight",
        "b": "bishop",
        "r": "rook",
        "q": "queen",
        "k": "king",
    }[piece.lower()]

    image_path = os.path.join("assets", f"{piece_name}{color}.png")
    try:
        img = Image.open(image_path).convert("RGBA")
        # Use nearest-neighbor scaling to keep sprites crisp at small sizes
        piece_images[piece] = img.resize(
            (PIECE_SIZE, PIECE_SIZE), Image.Resampling.NEAREST
        )
    except Exception:
        print(f"Warning: Could not load piece image {image_path}")
        # Fall back to letter if image not found
        text_color = (255, 255, 0) if piece.isupper() else (255, 0, 0)
        # Create a small image for the piece letter
        temp_img = Image.new("RGBA", (PIECE_SIZE, PIECE_SIZE), (0, 0, 0, 0))
        temp_draw = ImageDraw.Draw(temp_img)
        bbox = font.getbbox(piece)
        text_width = bbox[2] - bbox[0]
        text_height = bbox[3] - bbox[1]
        text_x = (PIECE_SIZE - text_width) // 2 - bbox[0]
        text_y = (PIECE_SIZE - text_height) // 2 - bbox[1]
        temp_draw.text((text_x, text_y), piece, font=font, fill=text_color)
        piece_images[piece] = temp_img


def parse_fen(fen: str):
    """Extract just the board part from FEN string."""
    ranks = fen.split(" ")[0].split("/")
    board = []
    for rank in ranks:
        row = []
        for char in rank:
            if char.isdigit():
                row.extend(["."] * int(char))
            else:
                row.append(char)
        board.append(row)
    return board


def coords_from_notation(square: str):
    """
    Converts something like 'e2' to row, col.
    """
    file = square[0]  # 'e'
    rank = square[1]  # '2'
    col = ord(file) - ord("a")  # e -> 4
    row = 8 - int(rank)  # 2 -> 6
    return row, col


def render_mixed_case_text(
    draw: ImageDraw.Draw,
    text: str,
    x: int,
    y: int,
    upper_font: ImageFont.FreeTypeFont,
    lower_font: ImageFont.FreeTypeFont,
    color: tuple[int, int, int],
):
    """
    Render text character by character, using upper_font for uppercase and lower_font for lowercase.
    All characters are aligned to the bottom baseline.
    """
    upper_bbox = upper_font.getbbox("A")
    max_height = upper_bbox[3] - upper_bbox[1]
    current_x = x

    for char in text:
        if char.isupper():
            char_font = upper_font
            char_text = char.lower()
        else:
            char_font = lower_font
            char_text = char

        bbox = char_font.getbbox(char_text)
        char_height = bbox[3] - bbox[1]
        char_width = bbox[2] - bbox[0]
        # Align to bottom by offsetting y position
        char_y = y + max_height - char_height
        # Adjust for bbox offset
        char_x = current_x - bbox[0]
        char_y = char_y - bbox[1]
        draw.text((char_x, char_y), char_text, font=char_font, fill=color)
        current_x += char_width


async def fetch_data(session: aiohttp.ClientSession):
    """Fetch chess game data from lichess.org API."""
    global rating_diff, fen_str, last_move, black_name, white_name

    # Get channel from widget params, default to "best"
    channel = widget_params.get("channel", "best")

    while dartsnut.running:
        try:
            game_id = None

            # First, get the current game info from the channel to extract player names
            # This endpoint returns game information including player names
            async with session.get(
                f"https://lichess.org/api/tv/{channel}",
                headers={"Accept": "application/x-ndjson"},
            ) as info_response:
                if info_response.status == 200:
                    text = await info_response.text()
                    lines = text.strip().splitlines()
                    if lines:
                        try:
                            game_info = json.loads(lines[0])
                            # Extract player names from game info
                            if "players" in game_info:
                                players = game_info["players"]
                                white_player = players.get("white", {})
                                black_player = players.get("black", {})

                                if isinstance(white_player, dict):
                                    white_user = white_player.get("user", {})
                                    if isinstance(white_user, dict):
                                        white_name = white_user.get("name", white_name)

                                if isinstance(black_player, dict):
                                    black_user = black_player.get("user", {})
                                    if isinstance(black_user, dict):
                                        black_name = black_user.get("name", black_name)

                            # Get game ID to stream
                            game_id = game_info.get("id")
                        except (json.JSONDecodeError, KeyError) as e:
                            print(f"Error parsing game info: {e}")
                            game_id = None

            # Stream the specific game if we have a game ID
            if game_id:
                async with session.get(
                    f"https://lichess.org/api/stream/game/{game_id}",
                    headers={"Accept": "application/x-ndjson"},
                ) as stream_response:
                    if stream_response.status == 200:
                        buffer = ""
                        async for chunk in stream_response.content.iter_chunked(1024):
                            if not dartsnut.running:
                                break
                            try:
                                buffer += chunk.decode("utf-8")
                                while "\n" in buffer:
                                    line, buffer = buffer.split("\n", 1)
                                    line = line.strip()
                                    if not line:
                                        continue
                                    try:
                                        chunk_object = json.loads(line)
                                        if "fen" in chunk_object:
                                            fen_str = chunk_object["fen"]
                                        if "lm" in chunk_object:
                                            last_move = chunk_object["lm"]
                                    except json.JSONDecodeError:
                                        continue
                                    except Exception:
                                        pass
                            except Exception:
                                pass
            else:
                # No game ID available, wait and retry
                print(f"No game available on channel '{channel}', retrying...")
                await asyncio.sleep(5)
        except Exception as e:
            print(f"Error processing stream data: {e}")

        # Small delay before retrying
        await asyncio.sleep(1)


async def stream_from_feed(session: aiohttp.ClientSession, channel: str):
    """Fallback: stream directly from TV feed endpoint."""
    global rating_diff, fen_str, last_move, black_name, white_name

    while dartsnut.running:
        try:
            async with session.get(
                f"https://lichess.org/api/tv/{channel}/feed",
                headers={"Accept": "application/x-ndjson"},
            ) as stream_response:
                if stream_response.status == 200:
                    buffer = ""
                    async for chunk in stream_response.content.iter_chunked(1024):
                        if not dartsnut.running:
                            break
                        try:
                            buffer += chunk.decode("utf-8")
                            # Process complete lines
                            while "\n" in buffer:
                                line, buffer = buffer.split("\n", 1)
                                line = line.strip()
                                if not line:
                                    continue
                                try:
                                    chunk_object = json.loads(line)

                                    # Helper function to extract player names from data structure
                                    def extract_players(data):
                                        """Extract player names from data structure."""
                                        w_name = None
                                        b_name = None
                                        if "players" in data and isinstance(
                                            data["players"], dict
                                        ):
                                            players = data["players"]
                                            white_player = players.get("white", {})
                                            black_player = players.get("black", {})

                                            if isinstance(white_player, dict):
                                                w_name = white_player.get(
                                                    "name"
                                                ) or white_player.get("user", {}).get(
                                                    "name"
                                                )

                                            if isinstance(black_player, dict):
                                                b_name = black_player.get(
                                                    "name"
                                                ) or black_player.get("user", {}).get(
                                                    "name"
                                                )
                                        return w_name, b_name

                                    # Extract player names from various possible structures
                                    # Check top level
                                    w_name, b_name = extract_players(chunk_object)
                                    if w_name:
                                        white_name = w_name
                                    if b_name:
                                        black_name = b_name

                                    # Check in "d" field
                                    if "d" in chunk_object and isinstance(
                                        chunk_object["d"], dict
                                    ):
                                        w_name, b_name = extract_players(
                                            chunk_object["d"]
                                        )
                                        if w_name:
                                            white_name = w_name
                                        if b_name:
                                            black_name = b_name

                                    # Handle different event types in the feed
                                    event_type = chunk_object.get("t")

                                    if event_type == "featured":
                                        # Featured game info - extract all data
                                        game_data = chunk_object.get("d", {})
                                        if game_data:
                                            w_name, b_name = extract_players(game_data)
                                            if w_name:
                                                white_name = w_name
                                            if b_name:
                                                black_name = b_name

                                    # Extract FEN from various locations
                                    if event_type == "fen":
                                        # FEN update event
                                        fen_data = chunk_object.get("d", {})
                                        if isinstance(fen_data, dict):
                                            if "fen" in fen_data:
                                                fen_str = fen_data["fen"]
                                            if "lm" in fen_data:
                                                last_move = fen_data["lm"]
                                    else:
                                        # Check for direct FEN in response
                                        if "fen" in chunk_object:
                                            fen_str = chunk_object["fen"]
                                        if "lm" in chunk_object:
                                            last_move = chunk_object["lm"]

                                        # Also check in "d" field
                                        if "d" in chunk_object and isinstance(
                                            chunk_object["d"], dict
                                        ):
                                            if "fen" in chunk_object["d"]:
                                                fen_str = chunk_object["d"]["fen"]
                                            if "lm" in chunk_object["d"]:
                                                last_move = chunk_object["d"]["lm"]
                                except json.JSONDecodeError:
                                    continue
                                except Exception:
                                    pass
                        except Exception:
                            pass
                elif stream_response.status == 404:
                    # Channel not found, fall back to "best"
                    print(f"Channel '{channel}' not found, falling back to 'best'")
                    channel = "best"
        except Exception as e:
            print(f"Error processing feed stream: {e}")

        # Small delay before retrying
        await asyncio.sleep(1)


def render_frame() -> Image.Image:
    """Render a single frame of the chess board."""
    # Create canvas as RGBA to support transparency
    img = Image.new("RGBA", CANVAS_SIZE, (0, 0, 0, 255))
    draw = ImageDraw.Draw(img)

    square_size = SQUARE_SIZE
    board = parse_fen(fen_str) if fen_str else None

    # First draw all squares
    for row in range(8):
        for col in range(8):
            # Use rating_diff to change colors
            if rating_diff > 200:
                color = (255, 0, 0, 255) if (row + col) % 2 else (0, 0, 0, 255)
            else:
                color = (160, 125, 95, 255) if (row + col) % 2 else (227, 207, 170, 255)

            x1 = col * square_size
            y1 = BOARD_OFFSET_Y + row * square_size
            x2 = x1 + square_size - 1
            y2 = y1 + square_size - 1
            draw.rectangle([x1, y1, x2, y2], fill=color)

    # Next highlight the last move (BEFORE drawing pieces)
    if last_move and len(last_move) == 4:
        from_square = last_move[:2]  # e.g. 'e2'
        to_square = last_move[2:]  # e.g. 'e4'
        from_row, from_col = coords_from_notation(from_square)
        to_row, to_col = coords_from_notation(to_square)

        # Create a semi-transparent overlay for the highlight
        highlight = Image.new(
            "RGBA", (square_size, square_size), (0, 255, 0, 128)
        )  # Green with 50% alpha

        # Apply the highlight to both squares
        img.paste(
            highlight,
            (from_col * square_size, BOARD_OFFSET_Y + from_row * square_size),
            highlight,
        )
        img.paste(
            highlight,
            (to_col * square_size, BOARD_OFFSET_Y + to_row * square_size),
            highlight,
        )

    # Finally, draw all pieces on top
    if board:
        for row in range(8):
            for col in range(8):
                if board[row][col] != ".":
                    piece = board[row][col]
                    if piece in piece_images:
                        piece_img = piece_images[piece]
                        # Center the piece in the square
                        img_x = col * square_size + (square_size - piece_img.width) // 2
                        img_y = (
                            BOARD_OFFSET_Y
                            + row * square_size
                            + (square_size - piece_img.height) // 2
                        )

                        # Paste with alpha if RGBA
                        if piece_img.mode == "RGBA":
                            img.paste(piece_img, (img_x, img_y), piece_img)
                        else:
                            img.paste(piece_img, (img_x, img_y))
                    else:
                        # Fallback to letter rendering if image not found
                        text_color = (255, 255, 0) if piece.isupper() else (255, 0, 0)
                        bbox = font.getbbox(piece)
                        text_x = col * square_size + 3 - bbox[0]
                        text_y = BOARD_OFFSET_Y + row * square_size + 1 - bbox[1]
                        draw.text((text_x, text_y), piece, font=font, fill=text_color)

    # Display player names: black at top of board, white at bottom of board
    if white_name and black_name:
        # Black player name (above the board)
        upper_bbox = name_font.getbbox("A")
        black_y = max(0, BOARD_OFFSET_Y - (upper_bbox[3] - upper_bbox[1]) - 2)
        render_mixed_case_text(
            draw,
            black_name,
            0,
            black_y,
            name_font,
            name_lower_font,
            (200, 200, 200),
        )

        # White player name (below the board)
        white_y = BOARD_OFFSET_Y + BOARD_PIXELS + 2
        render_mixed_case_text(
            draw,
            white_name,
            0,
            white_y,
            name_font,
            name_lower_font,
            (255, 255, 255),
        )

    # Display last move to the right of the board with color-based ordering
    if last_move and len(last_move) == 4:
        lm_from = last_move[:2]
        lm_to = last_move[2:]
        from_row, from_col = coords_from_notation(lm_from)
        to_row, to_col = coords_from_notation(lm_to)

        # Determine moved piece letter (prefer destination square, fallback to source)
        piece_label = "?"
        if board and 0 <= to_row < 8 and 0 <= to_col < 8:
            dest_piece = board[to_row][to_col]
            if dest_piece != ".":
                piece_label = dest_piece
            elif 0 <= from_row < 8 and 0 <= from_col < 8:
                src_piece = board[from_row][from_col]
                if src_piece != ".":
                    piece_label = src_piece

        # Determine who just moved using FEN: if it's 'w' to move now, black moved last
        last_was_black = False
        if fen_str:
            try:
                side_to_move = fen_str.split()[1]
                last_was_black = side_to_move != "w"
            except Exception:
                last_was_black = False

        # Order lines based on who moved; piece letter always prefixes the to-square
        if last_was_black:
            top_line = lm_from
            bottom_line = f"{piece_label}{lm_to}"
        else:
            top_line = f"{piece_label}{lm_to}"
            bottom_line = lm_from

        x_text = BOARD_PIXELS + 2
        y_text = BOARD_OFFSET_Y + 26

        # Render top line
        top_bbox = move_font.getbbox(top_line.lower())
        top_x = x_text - top_bbox[0]
        top_y = y_text - top_bbox[1]
        draw.text(
            (top_x, top_y), top_line.lower(), font=move_font, fill=(255, 255, 255)
        )

        # Draw triangle between top and bottom lines
        top_height = top_bbox[3] - top_bbox[1]
        tri_y = y_text + top_height + 4
        tri_width = 8
        tri_height = 6
        # center triangle roughly under the text start; adjust if needed
        tri_cx = x_text + 6
        if last_was_black:
            # Downward pointing triangle
            points = [
                (tri_cx - tri_width // 2, tri_y),
                (tri_cx + tri_width // 2, tri_y),
                (tri_cx, tri_y + tri_height),
            ]
        else:
            # Upward pointing triangle
            points = [
                (tri_cx, tri_y),
                (tri_cx - tri_width // 2, tri_y + tri_height),
                (tri_cx + tri_width // 2, tri_y + tri_height),
            ]
        draw.polygon(points, fill=(255, 255, 255))

        # Place bottom line a bit below the triangle
        bottom_y = tri_y + tri_height + 4
        bottom_bbox = move_font.getbbox(bottom_line.lower())
        bottom_x = x_text - bottom_bbox[0]
        bottom_y = bottom_y - bottom_bbox[1]
        draw.text(
            (bottom_x, bottom_y),
            bottom_line.lower(),
            font=move_font,
            fill=(255, 255, 255, 255),
        )

    # Convert to RGB for final output (dartsnut expects RGB)
    if img.mode == "RGBA":
        rgb_img = Image.new("RGB", img.size, (0, 0, 0))
        rgb_img.paste(img, (0, 0), img)
        img = rgb_img

    return img


async def render_loop(session: aiohttp.ClientSession):
    """Main rendering loop."""
    while dartsnut.running:
        try:
            frame_img = render_frame()
            dartsnut.update_frame_buffer(frame_img)
        except Exception as exc:
            print(f"Render error: {exc}")
        await asyncio.sleep(1.0 / 60.0)  # ~60 FPS


async def main():
    """Main entry point."""
    if not dartsnut.running:
        return

    timeout = aiohttp.ClientTimeout(total=30)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        # Start data fetching and rendering concurrently
        await asyncio.gather(
            fetch_data(session),
            render_loop(session),
        )


if __name__ == "__main__":
    asyncio.run(main())
