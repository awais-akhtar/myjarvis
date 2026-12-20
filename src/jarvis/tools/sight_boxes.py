"""Finding things that look pressable in a picture of a window that exposes no controls (games, canvases).

Neither the accessibility tree nor OCR helps when a program draws its own buttons. What is left is geometry: a button
is, almost always, a patch of flat colour with a visible edge all round it, of a size a hand can aim at. This module
finds such patches with numpy alone (no OpenCV, no model, nothing leaves the computer):

1. The picture is shrunk by averaging 2x2 blocks, which removes noise and quarters the work.
2. A gradient map (differences of neighbouring pixels, both directions) marks edges. Pixels with almost no gradient are
   "flat". Flat regions of different colours are separated by edge pixels, so connected flat regions are the fills.
3. Connected regions are labelled with a union-find over horizontal runs of pixels (cheap, and pure numpy for the runs).
4. A flat region becomes a box if its bounding box has a control-like size and the region fills most of it. Text inside
   a button leaves holes, which is why the fill test is lenient. Small, roughly square clusters of edges that are not
   inside any box become icons.
5. Near duplicates are merged, words from OCR (optional) name the boxes, and boxes are sorted in reading order.

Results use the coordinates of the picture given; the caller adds the window's screen offset.
"""
import numpy as np

SHRINK = 2  # averaging factor; icons of 16 px stay 8 px wide, enough to see
FLAT_LIMIT = 10.0  # gradient (0..255 grey levels over one pixel step) below which a pixel counts as flat
EDGE_LIMIT = 40.0  # gradient above which a pixel counts as a strong edge (icon strokes)
BUTTON_WIDTH, BUTTON_HEIGHT = (16, 400), (14, 120)
ICON_SIDE = (16, 64)
MIN_FILL = 0.55  # share of the bounding box a flat region must cover to be called a rectangle
SAME_BOX = 0.6  # intersection over union above which two boxes are one
ROW_BAND = 24  # pixels; boxes within a band are read left to right
MAX_RUNS = 60000  # a picture busier than this (noise, photographs) has no clean controls worth numbering
MAX_BOXES = 60


class Box:
    """One candidate control: top-left corner, size, a kind ('button', 'icon', 'box') and the words inside."""

    __slots__ = ("x", "y", "w", "h", "kind", "label")

    def __init__(self, x: int, y: int, w: int, h: int, kind: str = "box", label: str = ""):
        self.x, self.y, self.w, self.h, self.kind, self.label = int(x), int(y), int(w), int(h), kind, label

    @property
    def centre(self) -> tuple[int, int]:
        return self.x + self.w // 2, self.y + self.h // 2

    def __repr__(self) -> str:
        return f"Box({self.x}, {self.y}, {self.w}, {self.h}, {self.kind!r}, {self.label!r})"

    def __eq__(self, other) -> bool:
        return isinstance(other, Box) and all(getattr(self, k) == getattr(other, k) for k in self.__slots__)


def _grey(image) -> np.ndarray:
    """Greyscale float picture shrunk by SHRINK, from a PIL image."""
    array = np.asarray(image.convert("L"), dtype=np.float32)
    h, w = array.shape[0] // SHRINK * SHRINK, array.shape[1] // SHRINK * SHRINK
    return array[:h, :w].reshape(h // SHRINK, SHRINK, w // SHRINK, SHRINK).mean(axis=(1, 3))


def _gradient(grey: np.ndarray) -> np.ndarray:
    """Largest absolute step to a neighbour, both directions, per pixel (borders copy their neighbour)."""
    out = np.zeros_like(grey)
    horizontal = np.abs(np.diff(grey, axis=1))
    vertical = np.abs(np.diff(grey, axis=0))
    out[:, :-1] = horizontal
    out[:, 1:] = np.maximum(out[:, 1:], horizontal)
    out[:-1, :] = np.maximum(out[:-1, :], vertical)
    out[1:, :] = np.maximum(out[1:, :], vertical)
    return out


def _components(mask: np.ndarray):
    """Bounding boxes and pixel counts of 4-connected regions of True: (x0, y0, x1, y1, count) per region.

    Horizontal runs are found with one vectorised diff; runs on neighbouring rows that overlap are joined by union-find.
    """
    padded = np.zeros((mask.shape[0], mask.shape[1] + 2), dtype=np.int8)
    padded[:, 1:-1] = mask
    change = np.diff(padded, axis=1)
    starts_y, starts_x = np.nonzero(change == 1)
    ends_y, ends_x = np.nonzero(change == -1)  # ends are exclusive; both lists are in the same row-major order
    count = len(starts_x)
    if count == 0 or count > MAX_RUNS:
        return []
    parent = list(range(count))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    rows = np.searchsorted(starts_y, np.arange(mask.shape[0] + 1))  # first run of each row
    sx, ex = starts_x.tolist(), ends_x.tolist()
    for row in range(1, mask.shape[0]):
        a, b = rows[row - 1], rows[row]
        c = rows[row + 1]
        i, j = a, b
        while i < b and j < c:  # two-pointer sweep over the runs of the previous and the current row
            if sx[i] < ex[j] and sx[j] < ex[i]:
                ri, rj = find(i), find(j)
                if ri != rj:
                    parent[rj] = ri
            if ex[i] < ex[j]:
                i += 1
            else:
                j += 1
    roots = np.fromiter((find(i) for i in range(count)), dtype=np.int64, count=count)
    found = {}
    for k in range(count):
        y, x0, x1 = int(starts_y[k]), sx[k], ex[k]
        r = int(roots[k])
        if r in found:
            box = found[r]
            box[0], box[1], box[2], box[3] = min(box[0], x0), min(box[1], y), max(box[2], x1), max(box[3], y + 1)
            box[4] += x1 - x0
        else:
            found[r] = [x0, y, x1, y + 1, x1 - x0]
    return list(found.values())


def _within(value: int, limits: tuple[int, int]) -> bool:
    return limits[0] <= value <= limits[1]


def _iou(a: Box, b: Box) -> float:
    width = min(a.x + a.w, b.x + b.w) - max(a.x, b.x)
    height = min(a.y + a.h, b.y + b.h) - max(a.y, b.y)
    if width <= 0 or height <= 0:
        return 0.0
    inside = width * height
    return inside / (a.w * a.h + b.w * b.h - inside)


def _dilate(mask: np.ndarray, reach: int) -> np.ndarray:
    """Grow True pixels by ``reach`` in the four directions, so strokes of one icon join into one region."""
    out = mask.copy()
    for _ in range(reach):
        grown = out.copy()
        grown[1:] |= out[:-1]
        grown[:-1] |= out[1:]
        grown[:, 1:] |= out[:, :-1]
        grown[:, :-1] |= out[:, 1:]
        out = grown
    return out


def _merge(boxes: list[Box]) -> list[Box]:
    """Drop near duplicates, keeping the first (flat boxes are listed before icons, larger before smaller)."""
    kept: list[Box] = []
    for box in boxes:
        if all(_iou(box, other) <= SAME_BOX for other in kept):
            kept.append(box)
    return kept


def _words(lines) -> list[tuple[str, float, float]]:
    """(text, centre x, centre y) of every OCR word; lines are as reading.recognise returns them."""
    return [(w["text"], w["x"] + w["w"] / 2, w["y"] + w["h"] / 2) for line in lines or [] for w in line]


def _order(boxes: list[Box]) -> list[Box]:
    return sorted(boxes, key=lambda b: (b.y // ROW_BAND, b.x, b.y))


def find_boxes(image, lines=None) -> list[Box]:
    """Control-like rectangles and icons in a PIL image, in reading order, optionally named by OCR ``lines``."""
    grey = _grey(image)
    if grey.shape[0] < 4 or grey.shape[1] < 4:
        return []
    gradient = _gradient(grey)
    boxes: list[Box] = []
    for x0, y0, x1, y1, area in sorted(_components(gradient < FLAT_LIMIT), key=lambda r: -r[4]):
        # The flat fill stops one pixel short of its outline on every side; grow back to the outline.
        x, y = (x0 - 1) * SHRINK, (y0 - 1) * SHRINK
        w, h = (x1 - x0 + 2) * SHRINK, (y1 - y0 + 2) * SHRINK
        if _within(w, BUTTON_WIDTH) and _within(h, BUTTON_HEIGHT) and area / ((x1 - x0) * (y1 - y0)) >= MIN_FILL:
            boxes.append(Box(max(x, 0), max(y, 0), w, h, "box"))
    boxes = _merge(boxes)
    icons = []
    for x0, y0, x1, y1, _ in _components(_dilate(gradient > EDGE_LIMIT, 2)):
        side_w, side_h = (x1 - x0 - 4) * SHRINK, (y1 - y0 - 4) * SHRINK  # undo the dilation
        if (_within(side_w, ICON_SIDE) and _within(side_h, ICON_SIDE) and 0.7 <= side_w / side_h <= 1.43):
            icons.append(Box((x0 + 2) * SHRINK, (y0 + 2) * SHRINK, side_w, side_h, "icon"))
    boxes += [icon for icon in icons if all(_iou(icon, b) <= SAME_BOX and not _inside(icon, b) for b in boxes)]
    words = _words(lines)
    for box in boxes:
        named = [t for t, cx, cy in words if box.x <= cx <= box.x + box.w and box.y <= cy <= box.y + box.h]
        box.label = " ".join(named)
        if box.kind == "box" and box.label and box.w >= box.h:
            box.kind = "button"
    return _order(boxes)[:MAX_BOXES]


def _inside(inner: Box, outer: Box) -> bool:
    return (inner.x >= outer.x and inner.y >= outer.y and inner.x + inner.w <= outer.x + outer.w
            and inner.y + inner.h <= outer.y + outer.h)


def locate(image, label: str, lines=None) -> list[Box]:
    """Boxes whose OCR label contains the words asked for, ignoring case."""
    wanted = label.lower().strip()
    return [b for b in find_boxes(image, lines) if wanted and wanted in b.label.lower()]


def describe_boxes(boxes: list[Box]) -> str:
    """A spoken summary: how many of each kind, and the names of the labelled ones."""
    if not boxes:
        return "I do not see anything that looks like a button."
    icons = sum(b.kind == "icon" for b in boxes)
    rest = len(boxes) - icons
    named = [b.label for b in boxes if b.label][:6]
    text = f"I see {rest} button-like boxes and {icons} icons"
    return text + (f"; the labelled ones are {', '.join(named)}." if named else ".")


def controls(boxes: list[Box], left: int = 0, top: int = 0) -> list[tuple[int, int, str]]:
    """Boxes as (screen x, screen y, name), the shape pointing._numbered and click_number already use."""
    return [(left + b.centre[0], top + b.centre[1], b.label or b.kind) for b in boxes]


def _seen(handle: int):
    """Capture the window and read its words; imported here so that importing this module never touches the screen."""
    from . import reading
    handle = reading._target(handle)
    image, origin = reading._capture(handle)
    try:
        lines = reading.recognise(reading._png(image))
    except Exception:  # noqa: BLE001  OCR is a bonus here; shapes alone still give unnamed boxes
        lines = []
    return image, origin, lines


def screen_controls(handle: int = 0) -> list[tuple[int, int, str]]:
    """Third fallback for pointing._controls: shape-found boxes as screen coordinates."""
    image, (left, top), lines = _seen(handle)
    return controls(find_boxes(image, lines), left, top)


def screen_places(text: str, handle: int = 0) -> list[tuple[int, int]]:
    """Third fallback for pointing._places: centres of boxes labelled with the text."""
    image, (left, top), lines = _seen(handle)
    return [(x, y) for x, y, _ in controls(locate(image, text, lines), left, top)]


def find_boxes_on_screen(handle: int = 0):
    """Numbered boxes found by sight in the window, with screen coordinates; nothing is clicked."""
    image, (left, top), lines = _seen(handle)
    boxes = find_boxes(image, lines)
    items = [{"number": n, "x": left + b.x, "y": top + b.y, "w": b.w, "h": b.h, "kind": b.kind, "label": b.label}
             for n, b in enumerate(boxes, 1)]
    return {"boxes": items, "count": len(items), "say": describe_boxes(boxes), "verified": True}
