"""Build the pkSay icons.

If assets/pksay_source.png exists (generated artwork on a transparent background), it is cropped,
centred and used, the same way pkcap builds its icon. Otherwise a placeholder is drawn in the pk
tool family style: thick near-black outline, dark charcoal body with soft vertical gradients,
bright accents. The placeholder is a blue microphone on a charcoal speech bubble, with red-orange
sound waves.

Writes:
- assets/pksay.ico  multi-size Windows icon for the exe and the shortcut (16-256 px)
- assets/pksay.png  512 px square, also loaded at runtime for the tray icon
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
SOURCE = ASSETS / "pksay_source.png"
TRAY_SOURCE = ASSETS / "pksay_tray_source.png"  # optional: dedicated tray artwork
PAD = 0.03

SIZE = 1024  # drawn at 1024 px in a 64-unit box, then scaled down
U = SIZE / 64
INK = (10, 13, 24, 255)  # #0A0D18, the outline colour shared by the pk icons
OUTLINE = 3.6


def _u(*vals):
    return [v * U for v in vals]


def _gradient(top, bot, c0, c1):
    """Full-size image with a vertical gradient from c0 at y=top to c1 at y=bot (units)."""
    grad = Image.new("RGBA", (1, SIZE))
    t0, t1 = top * U, bot * U
    for y in range(SIZE):
        t = min(1.0, max(0.0, (y - t0) / max(1.0, t1 - t0)))
        grad.putpixel((0, y), tuple(int(a + (b - a) * t) for a, b in zip(c0, c1)) + (255,))
    return grad.resize((SIZE, SIZE))


def _hex(h):
    h = h.lstrip("#")
    return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))


def _shape(img, draw_fn, top, bot, c0, c1):
    """Draw a shape twice: grown by the outline in ink, then filled with a gradient."""
    ink = Image.new("L", (SIZE, SIZE))
    draw_fn(ImageDraw.Draw(ink), OUTLINE / 2)
    img.paste(Image.new("RGBA", (SIZE, SIZE), INK), mask=ink)
    fill = Image.new("L", (SIZE, SIZE))
    draw_fn(ImageDraw.Draw(fill), -OUTLINE / 2)
    img.paste(_gradient(top, bot, _hex(c0), _hex(c1)), mask=fill)


def draw_placeholder():
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))

    def bubble(d, grow):
        g = grow
        d.rounded_rectangle(_u(5 - g, 5 - g, 59 + g, 47 + g), radius=11 * U + g * U, fill=255)
        d.polygon(_u(13 - g, 40, 27 + g, 44, 10 - g * 1.4, 59 + g * 1.4), fill=255)

    _shape(img, bubble, 5, 47, "#2C303B", "#14161D")

    d = ImageDraw.Draw(img)
    # Sound waves either side of the microphone: ink underlay, then red-orange.
    for r in (14.5, 19.5):
        box = _u(32 - r, 23 - r, 32 + r, 23 + r)
        for start, end in ((-38, 38), (142, 218)):
            d.arc(box, start, end, fill=INK, width=int((2.4 + OUTLINE) * U))
            d.arc(box, start + 2, end - 2, fill=(255, 74, 47, 255), width=int(2.4 * U))

    # Holder (U shape), stem and base: light grey on ink.
    holder = _u(20.5, 14, 43.5, 37)
    d.arc(holder, 0, 180, fill=INK, width=int((2.0 + OUTLINE) * U))
    d.line(_u(32, 37, 32, 42), fill=INK, width=int((2.0 + OUTLINE) * U))
    d.line(_u(26, 42, 38, 42), fill=INK, width=int((2.0 + OUTLINE) * U))
    d.arc(holder, 0, 180, fill=(217, 219, 225, 255), width=int(2.0 * U))
    d.line(_u(32, 37.5, 32, 42), fill=(217, 219, 225, 255), width=int(2.0 * U))
    d.line(_u(26.5, 42, 37.5, 42), fill=(217, 219, 225, 255), width=int(2.0 * U))

    # Microphone capsule: blue gradient with ink outline and a soft highlight.
    def capsule(dd, grow):
        g = grow
        dd.rounded_rectangle(_u(25 - g, 9 - g, 39 + g, 33 + g), radius=(7 + g) * U, fill=255)

    _shape(img, capsule, 9, 33, "#4A90FF", "#1F5FD6")
    d = ImageDraw.Draw(img)
    for y in (16, 20, 24):  # grille lines
        d.line(_u(28.5, y, 35.5, y), fill=(20, 50, 130, 200), width=int(1.2 * U))
    d.rounded_rectangle(_u(27.2, 11.5, 29.4, 22), radius=1.1 * U, fill=(255, 255, 255, 90))
    return img


def square_art():
    if not SOURCE.exists():
        return draw_placeholder()
    return _square(Image.open(SOURCE).convert("RGBA"))


def _square(im):
    bbox = im.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    art = im.crop(bbox)
    side = int(max(art.size) * (1 + 2 * PAD))
    sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    sq.paste(art, ((side - art.width) // 2, (side - art.height) // 2))
    return sq


def _dilate(mask, radius):
    """Round dilation of a bool array (numpy shifts over a disc)."""
    out = mask.copy()
    h, w = mask.shape
    r = int(radius)
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if dx * dx + dy * dy > radius * radius:
                continue
            ys, yd = (
                (slice(0, h - dy), slice(dy, h)) if dy >= 0 else (slice(-dy, h), slice(0, h + dy))
            )
            xs, xd = (
                (slice(0, w - dx), slice(dx, w)) if dx >= 0 else (slice(-dx, w), slice(0, w + dx))
            )
            out[yd, xd] |= mask[ys, xs]
    return out


def microphone_only(art, outline_frac=0.022):
    """Cut the microphone (blue capsule, grey holder/stem/base) out of the artwork for the tray,
    where the dark speech bubble makes the icon unreadable. Everything inside a thick outline
    around the mic is kept; any bubble pixel left inside that outline is painted ink."""
    import numpy as np

    rgba = np.asarray(art.convert("RGBA")).astype(np.int16)
    r, g, b, a = rgba[..., 0], rgba[..., 1], rgba[..., 2], rgba[..., 3]
    blue = (b > 140) & (b > r + 50) & (a > 128)
    light = (r > 140) & (g > 140) & (b > 140) & (abs(r - b) < 70) & (a > 128)
    core = Image.fromarray(((blue | light) * 255).astype(np.uint8))
    # Fill holes (the grille lines inside the capsule) by flood-filling the outside.
    filled = core.copy()
    ImageDraw.floodfill(filled, (0, 0), 128)
    core_arr = np.asarray(filled) != 128

    # Dilate at quarter scale for speed, then scale back up with a soft edge.
    small = Image.fromarray((core_arr * 255).astype(np.uint8)).resize(
        (art.width // 4, art.height // 4), Image.BILINEAR
    )
    grown = _dilate(np.asarray(small) > 127, outline_frac * art.width / 4)
    grown_big = Image.fromarray((grown * 255).astype(np.uint8)).resize(art.size, Image.BILINEAR)
    alpha = np.asarray(grown_big.filter(ImageFilter.GaussianBlur(1.5)))

    out = rgba.copy()
    out[..., 3] = alpha
    outline = ~core_arr  # inside the cut but not the mic itself: make it the shared ink colour
    out[outline, 0], out[outline, 1], out[outline, 2] = INK[0], INK[1], INK[2]
    return _square(Image.fromarray(out.astype(np.uint8), "RGBA"))


def main():
    ASSETS.mkdir(exist_ok=True)
    art = square_art()
    art.resize((512, 512), Image.LANCZOS).save(ASSETS / "pksay.png")
    # Tray icon: just the microphone, so it reads at 16-24 px. A dedicated tray artwork wins;
    # otherwise the microphone is cut out of the main artwork.
    if TRAY_SOURCE.exists():
        tray = _square(Image.open(TRAY_SOURCE).convert("RGBA"))
    elif SOURCE.exists():
        tray = microphone_only(art)
    else:
        tray = art
    tray.resize((256, 256), Image.LANCZOS).save(ASSETS / "pksay_tray.png")
    sizes = (16, 20, 24, 32, 40, 48, 64, 128, 256)
    images = [art.resize((s, s), Image.LANCZOS) for s in sizes]
    images[-1].save(
        ASSETS / "pksay.ico", sizes=[im.size for im in images], append_images=images[:-1]
    )
    print("wrote", ASSETS / "pksay.ico", "from", SOURCE if SOURCE.exists() else "placeholder")


if __name__ == "__main__":
    main()
