"""Draws the voice orb as a lit, turning sphere with two orbiting rings.

The sphere is computed per pixel from its surface normals, so light, highlight and rim behave as they would
on a solid body, and the rings are projected from three dimensions so that they pass behind it. Every motion
is a whole number of cycles over ``FRAMES``, which lets the sequence loop without a visible seam.
"""
import io
from functools import lru_cache

import numpy as np
from PIL import Image, ImageFilter

FRAMES = 60
RADIUS = 0.68  # sphere radius as a fraction of half the picture; the rest is room for rings and halo
SUPERSAMPLE = 1  # edges are smoothed from their coverage, so drawing larger only costs time at start

# Each palette is (deep body colour, first flow colour, second flow colour, rim and ring accent).
PALETTES = {
    "idle": ((18, 20, 66), (58, 118, 255), (176, 72, 255), (112, 226, 255)),
    "listening": ((5, 42, 52), (20, 214, 190), (70, 130, 255), (130, 255, 205)),
    "busy": ((42, 10, 62), (255, 66, 150), (64, 170, 255), (255, 176, 240)),
    "paused": ((48, 24, 12), (255, 150, 50), (214, 70, 96), (255, 214, 150)),
}
LIGHT = np.array((-0.45, -0.55, 0.70), dtype=np.float32)
LIGHT /= np.linalg.norm(LIGHT)


@lru_cache(maxsize=4)
def _grid(pixels):
    axis = ((np.arange(pixels, dtype=np.float32) + 0.5) / pixels) * 2 - 1
    x, y = np.meshgrid(axis, axis)
    return x, y, np.sqrt(x * x + y * y)


def _sphere(pixels, phase, radius, palette):
    """Colour and coverage of the lit sphere."""
    deep, first, second, accent = (np.array(c, dtype=np.float32) for c in palette)
    x, y, distance = _grid(pixels)
    nx, ny = x / radius, y / radius
    nz = np.sqrt(np.clip(1 - nx * nx - ny * ny, 0, 1))
    tilt = 0.42
    ty, tz = ny * np.cos(tilt) - nz * np.sin(tilt), ny * np.sin(tilt) + nz * np.cos(tilt)
    u = nx * np.cos(phase) + tz * np.sin(phase)  # the surface pattern turns about the tilted axis
    w = tz * np.cos(phase) - nx * np.sin(phase)
    warp = np.sin(2.6 * ty + 1.7 * np.sin(2.2 * w + phase)) + 0.8 * np.sin(3.1 * u + 1.4 * np.sin(2.4 * ty))
    flow = 0.5 + 0.5 * np.sin(2.2 * w + 1.9 * warp + phase)
    veil = np.clip(0.5 + 0.5 * np.sin(1.8 * u - 1.3 * warp + 2 * phase), 0, 1) ** 2
    filament = np.exp(-(np.sin(2.4 * u + 2.1 * warp + 2.0 * ty) ** 2) * 14)
    colour = deep + (first - deep) * (flow ** 2)[..., None]
    colour += second * (veil * 0.75)[..., None]  # the second flow adds its light rather than replacing the first
    colour += accent * (filament * 0.55)[..., None]
    diffuse = np.clip(nx * LIGHT[0] + ny * LIGHT[1] + nz * LIGHT[2], 0, 1)
    colour *= (0.42 + 0.75 * diffuse)[..., None]
    colour += accent * (((1 - nz) ** 2.6) * 0.95)[..., None]  # rim light seen at grazing angles
    half = LIGHT + np.array((0, 0, 1), dtype=np.float32)
    half /= np.linalg.norm(half)
    facing = np.clip(nx * half[0] + ny * half[1] + nz * half[2], 0, 1)
    colour += (255 * facing ** 70 * 0.95 + 90 * facing ** 12 * 0.22)[..., None]  # sharp and soft highlight
    core = np.exp(-((distance / radius) ** 2) * 7) * (0.34 + 0.10 * np.sin(2 * phase))
    colour += np.array((225, 238, 255), dtype=np.float32) * core[..., None]
    coverage = np.clip((radius - distance) * pixels / 2 + 0.5, 0, 1)
    return np.clip(colour, 0, 255), coverage


def _ring(pixels, phase, radius, tilt, roll, size, turns, accent):
    """An orbit drawn as light: (colour, strength in front of the sphere, strength anywhere outside it)."""
    around = np.linspace(0, 2 * np.pi, pixels * 4, endpoint=False, dtype=np.float32)
    px, py = np.cos(around) * size, np.sin(around) * size * np.cos(tilt)
    pz = np.sin(around) * size * np.sin(tilt)
    sx, sy = px * np.cos(roll) - py * np.sin(roll), px * np.sin(roll) + py * np.cos(roll)
    ahead = np.mod(around - turns * phase, 2 * np.pi)
    bright = 0.42 + 1.8 * np.exp(-((2 * np.pi - ahead) * 1.1))  # a comet head with a fading tail
    visible = (pz > 0) | (sx * sx + sy * sy > radius * radius)
    column, row = (sx[visible] + 1) * pixels / 2 - 0.5, (sy[visible] + 1) * pixels / 2 - 0.5
    left, top = np.floor(column).astype(int), np.floor(row).astype(int)
    inside = (left >= 0) & (left < pixels - 1) & (top >= 0) & (top < pixels - 1)
    weight = bright[visible] * (0.75 + 0.35 * pz[visible])
    layer = np.zeros((pixels, pixels), dtype=np.float32)
    for dx in (0, 1):  # each point is shared between the four pixels around it, which keeps the line smooth
        for dy in (0, 1):
            share = (1 - np.abs(column - left - dx)) * (1 - np.abs(row - top - dy))
            np.maximum.at(layer, (top[inside] + dy, left[inside] + dx), (weight * np.sqrt(share))[inside])
    glow = Image.fromarray(np.clip(layer * 160, 0, 255).astype(np.uint8)).filter(
        ImageFilter.GaussianBlur(pixels / 110))
    strength = np.clip(layer + np.asarray(glow, dtype=np.float32) / 110, 0, 1.4)
    return np.array(accent, dtype=np.float32) * strength[..., None], np.clip(strength, 0, 1)


def render_frame(frame: int, size: int, state: str = "idle", keyed: bool = False, background=(16, 24, 39)) -> bytes:
    """One picture as PNG bytes.

    ``keyed`` is for the floating orb, whose window makes exactly one colour see-through: it cannot show a
    soft halo, so every pixel is then either fully the orb or exactly that key colour.
    """
    palette = PALETTES[state]
    pixels = size * SUPERSAMPLE
    phase = 2 * np.pi * (frame % FRAMES) / FRAMES
    radius = RADIUS * (1 + (0.045 * np.sin(3 * phase) if state == "listening" else 0.012 * np.sin(phase)))
    colour, coverage = _sphere(pixels, phase, radius, palette)
    _, _, distance = _grid(pixels)
    halo = np.where(distance > radius, np.exp(-np.clip(distance - radius, 0, None) * 9), 0) * 0.55
    halo *= np.clip((1 - distance) * 6, 0, 1)
    accent = np.array(palette[3], dtype=np.float32)
    glow_colour = (np.array(palette[1], dtype=np.float32) + accent) / 2
    alpha = coverage + (1 - coverage) * halo * (0 if keyed else 1)
    total = colour * coverage[..., None] + glow_colour * ((1 - coverage) * halo * (0 if keyed else 1))[..., None]
    for tilt, roll, reach, turns in ((1.28, -0.42, 0.92, 1), (1.12, 0.62, 0.84, -2)):
        light, strength = _ring(pixels, phase, radius, tilt, roll, reach, turns, accent)
        total = total * (1 - strength[..., None] * 0.65) + light * 0.85
        alpha = np.maximum(alpha, strength)
    base = np.array(background, dtype=np.float32)
    picture = np.clip(total + base * (1 - alpha)[..., None], 0, 255).astype(np.uint8)
    image = Image.fromarray(picture, "RGB").resize((size, size), Image.Resampling.LANCZOS)
    if keyed:
        solid = Image.fromarray((np.clip(alpha, 0, 1) * 255).astype(np.uint8)).resize(
            (size, size), Image.Resampling.LANCZOS)
        out = np.array(image)
        out[np.asarray(solid) < 115] = background
        image = Image.fromarray(out, "RGB")
    stream = io.BytesIO()
    image.save(stream, "PNG", compress_level=1)
    return stream.getvalue()


def render_frames(size: int = 220, state: str = "idle", keyed: bool = False, background=(16, 24, 39)):
    """The whole looping sequence for one state."""
    for frame in range(FRAMES):
        yield render_frame(frame, size, state, keyed, background)
