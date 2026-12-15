import io
import random

from PIL import Image, ImageDraw, ImageFont

CODE_DIGITS = 4
IMAGE_WIDTH = 320
IMAGE_HEIGHT = 120
FONT_SIZE = 72


def pick_code() -> str:
    return str(random.randrange(10**CODE_DIGITS)).zfill(CODE_DIGITS)


def draw_code(code: str) -> bytes:
    image = Image.new("RGB", (IMAGE_WIDTH, IMAGE_HEIGHT), "white")
    font = ImageFont.load_default(size=FONT_SIZE)
    centre = (IMAGE_WIDTH / 2, IMAGE_HEIGHT / 2)
    ImageDraw.Draw(image).text(centre, code, fill="black", font=font, anchor="mm")
    jpeg = io.BytesIO()
    image.save(jpeg, format="JPEG")
    return jpeg.getvalue()
