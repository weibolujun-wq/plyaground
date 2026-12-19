"""Compare the prepared Matplotlib canvas with a freshly decoded final file."""
import base64
import hashlib
import numpy as np
from PIL import Image, ImageFilter, ImageChops
from matplotlib.text import Text
from matplotlib.lines import Line2D


def overlaps(texts, renderer):
    # A sorted sweep keeps comparisons local. Measure annotation text, not arrows.
    boxes = []
    for t in texts:
        if t.get_alpha() == 0:
            continue
        b = Text.get_window_extent(t, renderer)
        if b.width > 0 and b.height > 0:
            boxes.append((b, t.get_text()))
    active, hits = [], []
    for b, name in sorted(boxes, key=lambda item: item[0].x0):
        active = [(a, n) for a, n in active if a.x1 > b.x0]
        for a, n in active:
            w = min(a.x1, b.x1) - b.x0
            h = min(a.y1, b.y1) - max(a.y0, b.y0)
            if h <= 0:
                continue
            fraction = w*h/min(a.width*a.height, b.width*b.height)
            if fraction >= .25:
                hits.append([n, name, round(float(fraction), 3)])
                if len(hits) == 20:
                    return hits
        active.append((b, name))
    return hits


def empty_panels(fig):
    """Flag an axes whose entire data layer is switched off. Keep hidden helpers."""
    def visible(a):
        if not a.get_visible() or not np.any(np.asarray(a.get_alpha() if a.get_alpha() is not None else 1) > 0):
            return False
        if isinstance(a, Line2D):
            xy = a.get_xydata()
            dots = a.get_marker() not in (None, '', ' ', 'None') and a.get_markersize() > 0
            stroke = a.get_linestyle() not in (None, '', ' ', 'None') and a.get_linewidth() > 0
            good = np.isfinite(xy).all(axis=1)
            return (dots and good.any()) or (stroke and (good[1:] & good[:-1]).any())
        return True
    missing = []
    for i, ax in enumerate(fig.axes):
        if not ax.get_visible():
            continue
        data = [*ax.lines, *ax.collections, *ax.images, *ax.patches]
        if data and not any(visible(a) for a in data):
            missing.append(i)
    return missing


def pixel_hash(image):
    return hashlib.sha256(image.tobytes()).hexdigest()


def ink_map(image, size):
    scaled = image.resize(size, Image.Resampling.LANCZOS)
    background = Image.new('RGB', size, scaled.getpixel((0, 0)))
    return np.max(np.asarray(ImageChops.difference(scaled, background)), axis=2)


def reference(fig, config):
    # Do not use the exported file to construct the baseline.
    from contextlib import ExitStack
    with ExitStack() as stack:
        def paint(patch, color):
            stack.callback(patch.set_facecolor, patch.get_facecolor())
            patch.set_facecolor(color)
        transparent = config.get('transparent', False)
        paint(fig.patch, 'none' if transparent else config.get('background', 'white'))
        if transparent:
            for ax in fig.axes:
                paint(ax.patch, 'none')
        fig.canvas.draw()
        rgba = Image.fromarray(np.asarray(fig.canvas.buffer_rgba()))
        flat = Image.new('RGB', rgba.size, 'white')
        flat.paste(rgba, mask=rgba.getchannel('A'))
        scale = min(1, 512/max(flat.size))
        size = [max(1, round(n*scale)) for n in flat.size]
        bits = np.packbits(ink_map(flat, size) >= 55)
        return dict(size=size, mask=base64.b64encode(bits.tobytes()).decode('ascii'))


def compare(flat, ref):
    w, h = ref['size']
    if not (1 <= w <= 512 and 1 <= h <= 512):
        raise ValueError('invalid reference grid')
    packed = np.frombuffer(base64.b64decode(ref['mask'], validate=True), dtype=np.uint8)
    expected = np.unpackbits(packed, count=w*h).reshape(h, w).astype(bool)
    observed = ink_map(flat, (w, h))
    # Allow small renderer-dependent shifts and weaker antialiased strokes.
    near = np.asarray(Image.fromarray(observed).filter(ImageFilter.MaxFilter(7))) >= 20
    missing = expected & ~near
    count = int(expected.sum())
    lost = int(missing.sum())
    return dict(reference_pixels=count, missing_pixels=lost,
                missing_fraction=round(lost/max(1, count), 6), grid=[w, h],
                tolerance_px=3, ok=bool(count and lost <= max(8, count*.04)))
