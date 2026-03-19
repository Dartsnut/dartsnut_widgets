import random
import os
import time
from PIL import Image, ImageDraw, ImageOps
from pydartsnut import Dartsnut

dartsnut = Dartsnut()
widget_params = dartsnut.widget_params

# Set up display
WIDTH, HEIGHT = 128, 128

DIRNAME = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(DIRNAME, "assets")


class Plant:
    def __init__(self):
        self.plant_num = random.randint(1, 15)
        self.image = Image.open(
            f"{ASSETS_DIR}/plants/plant_{self.plant_num}o.png"
        ).convert("RGBA")
        self.x = random.randint(0, WIDTH - self.image.width)
        min_y_pos = HEIGHT - self.image.height - 36
        self.y = random.randint(min_y_pos, HEIGHT - self.image.height - 4)
        self.z = self.y + self.image.height - 93

    def draw(self, img):
        img.paste(self.image, (self.x, self.y), self.image)


class Fish:
    def __init__(self, x, y, z, fish_type):
        self.x = x
        self.y = y
        self.z = z
        self.fish_type = fish_type
        self.current_frame = 0
        self.animation_speed = 0.1
        self.animation_timer = 0
        self.frames = []

        # Load all animation frames for this fish type
        for i in range(5):  # 0-4 frames
            frame = Image.open(
                f"{ASSETS_DIR}/fish/fish{fish_type}_{i}.png"
            ).convert("RGBA")
            self.frames.append(frame)

        # Set initial image
        self.image = self.frames[0]

        # Direction (1 = right, -1 = left)
        self.direction = random.choice([-1, 1])
        self.speed = random.uniform(5, 50)

    def update(self, dt):
        # Update animation frame
        self.animation_timer += dt
        if self.animation_timer >= self.animation_speed:
            self.animation_timer = 0
            self.current_frame = (self.current_frame + 1) % len(self.frames)
            self.image = self.frames[self.current_frame]

        # Move fish
        self.x += self.speed * self.direction * dt

        # If fish goes off screen, reverse direction and change speed
        if self.x > WIDTH + 20:
            self.x = WIDTH  # Set position to the right edge
            self.direction = -1  # Change direction to left
            self.y = random.randint(10, HEIGHT - 60)
            self.speed = random.uniform(5, 50)
        elif self.x < -20:
            self.x = 0  # Set position to the left edge
            self.direction = 1  # Change direction to right
            self.y = random.randint(10, HEIGHT - 60)
            self.speed = random.uniform(5, 50)

    def draw(self, img):
        # Flip image if going left
        if self.direction < 0:
            flipped_image = ImageOps.mirror(self.image)
            img.paste(flipped_image, (int(self.x), int(self.y)), flipped_image)
        else:
            img.paste(self.image, (int(self.x), int(self.y)), self.image)


# Function to create plants
def create_plants():
    new_plants = []
    for _ in range(3):
        new_plants.append(Plant())
    return new_plants


class Bubble:
    def __init__(self):
        self.x = random.randint(0, WIDTH)
        self.y = HEIGHT  # Start from bottom of the tank
        self.z = 0  # Bubbles should appear behind fish/plants
        self.size = random.randint(2, 5)
        self.speed = random.uniform(20, 40)
        self.alpha = random.randint(100, 200)  # Transparency

    def update(self, dt):
        # Move bubble upward
        self.y -= self.speed * dt

    def draw(self, img):
        # Draw a semi-transparent circle for the bubble
        bubble_size = self.size * 2
        bubble_img = Image.new("RGBA", (bubble_size, bubble_size), (0, 0, 0, 0))
        bubble_draw = ImageDraw.Draw(bubble_img)
        
        # Draw circle with white color
        bubble_draw.ellipse(
            [(0, 0), (bubble_size - 1, bubble_size - 1)],
            fill=(255, 255, 255),
            outline=None
        )
        
        # Apply alpha transparency by modifying the alpha channel
        alpha_channel = bubble_img.split()[3]
        alpha_channel = alpha_channel.point(lambda p: int(p * (self.alpha / 255)))
        bubble_img.putalpha(alpha_channel)
        
        img.paste(bubble_img, (int(self.x), int(self.y)), bubble_img)

    def is_off_screen(self):
        # Check if bubble has floated off the top
        return self.y + self.size * 2 < 0


# Create initial plants
plants = create_plants()

# Create some fish
fish = []
for _ in range(5):
    fish_type = random.randint(1, 5)
    x = random.randint(0, WIDTH)
    y = random.randint(10, HEIGHT - 60)
    z = y  # z-order is based on y position
    fish.append(Fish(x, y, z, fish_type))

# Create bubbles list and timer
bubbles = []
bubble_timer = 0
bubble_spawn_interval = 1.0  # Generate bubbles every 1 second on average

# Global state for assets that can be regenerated
floor_tile = None
background = None


def load_floor_tile():
    """Load floor tile from widget params."""
    global floor_tile
    tile_num = int(widget_params.get("floor_tile", 1))
    floor_tile = Image.open(
        f"{ASSETS_DIR}/floor_tiles/tile_{tile_num}.png"
    ).convert("RGBA")


def load_background():
    """Load background from widget params."""
    global background
    bg_num = int(widget_params.get("background", 1))
    background = Image.open(
        f"{ASSETS_DIR}/backgrounds/background_{bg_num}.png"
    ).convert("RGBA")


# Initialize assets
load_floor_tile()
load_background()


def render_frame():
    """Render a single frame and return as PIL Image."""
    global plants, fish, bubbles, floor_tile, background, bubble_timer
    
    # Create base image
    img = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 255))
    
    # Draw background (repeat twice to cover the screen)
    bg_width = background.width
    for i in range(2):
        img.paste(background, (i * bg_width, 0), background)
    
    # Draw floor tiles at the bottom of the screen
    for i in range(8):
        img.paste(floor_tile, (i * 16, HEIGHT - floor_tile.height + 5), floor_tile)
    
    # Draw fish, plants, and bubbles in correct z-order
    all_objects = fish + plants + bubbles
    
    # Sort by z value (back to front)
    all_objects.sort(key=lambda obj: obj.z)
    
    # Draw all objects in the correct order
    for obj in all_objects:
        obj.draw(img)
    
    # Convert to RGB for final output (dartsnut expects RGB)
    if img.mode == "RGBA":
        rgb_img = Image.new("RGB", img.size, (0, 0, 0))
        rgb_img.paste(img, (0, 0), img)
        img = rgb_img
    
    return img


# Main rendering loop
last_frame_time = time.time()
target_fps = 60.0
frame_duration = 1.0 / target_fps
bubble_timer = 0

try:
    while dartsnut.running:
        current_time = time.time()
        
        # Calculate delta time for smooth animation
        dt = current_time - last_frame_time
        last_frame_time = current_time
        
        # Clamp dt to prevent large jumps
        dt = min(dt, 0.1)  # Max 100ms delta
        
        # Update fish
        for f in fish:
            f.update(dt)
        
        # Update bubble timer and spawn new bubbles
        bubble_timer += dt
        if bubble_timer > random.uniform(0.2, bubble_spawn_interval):
            bubble_timer = 0
            bubbles.append(Bubble())
        
        # Update bubbles and remove those that have gone off screen
        for bubble in bubbles:
            bubble.update(dt)
        bubbles = [b for b in bubbles if not b.is_off_screen()]
        
        # Render frame
        frame = render_frame()
        
        # Update frame buffer
        dartsnut.update_frame_buffer(frame)
        
        # Frame rate limiting
        elapsed = time.time() - current_time
        sleep_time = max(0, frame_duration - elapsed)
        if sleep_time > 0:
            time.sleep(sleep_time)
            
except KeyboardInterrupt:
    pass
