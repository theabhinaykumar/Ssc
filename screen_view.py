"""Display geometry shared by the remote screen viewer and its tests."""
ZOOM_LEVELS = ("Fit", "50%", "75%", "100%", "125%", "150%", "200%")
MAX_FRAME_EDGE = 1920
MAX_FRAME_PIXELS = 1920 * 1080
MAX_DISPLAY_EDGE = 3840


def view_geometry(frame_size, viewport_size, zoom="Fit"):
    """Return image size, centered origin and scroll extent, without distortion."""
    fw, fh = frame_size
    vw, vh = (max(1, int(n)) for n in viewport_size)
    if fw <= 0 or fh <= 0 or zoom not in ZOOM_LEVELS:
        raise ValueError("Invalid screen size or zoom")
    scale = min(vw / fw, vh / fh) if zoom == "Fit" else int(zoom[:-1]) / 100
    scale = min(scale, MAX_DISPLAY_EDGE / max(fw, fh))
    width, height = max(1, round(fw * scale)), max(1, round(fh * scale))
    extent = max(vw, width), max(vh, height)
    origin = (extent[0] - width) // 2, (extent[1] - height) // 2
    return (width, height), origin, extent


def normalized_pointer(x, y, image_size, origin):
    """Map canvas (including scroll offset) to remote coordinates; ignore margins."""
    width, height = image_size
    px, py = x - origin[0], y - origin[1]
    if not (0 <= px < width and 0 <= py < height):
        return None
    return min(1.0, px / max(1, width - 1)), min(1.0, py / max(1, height - 1))


def valid_frame_size(size):
    width, height = size
    return (0 < width <= MAX_FRAME_EDGE and 0 < height <= MAX_FRAME_EDGE
            and width * height <= MAX_FRAME_PIXELS)


def capture_bounds(size, hd=False):
    """Keep landscape or portrait aspect ratio within the selected stream budget."""
    width, height = size
    limits = (1920, 1080) if hd else (1280, 800)
    if height > width:
        limits = limits[::-1]
    return limits if hd else (1280, 800)


def encode_screen(picture, hd=False, max_bytes=1_000_000):
    """Encode within the existing wire limit, falling back on quality and size."""
    from io import BytesIO

    picture.thumbnail(capture_bounds(picture.size, hd))
    for _ in range(4):
        for quality in ((75, 60, 45) if hd else (65, 50, 35)):
            output = BytesIO()
            picture.save(output, "JPEG", quality=quality)
            data = output.getvalue()
            if len(data) <= max_bytes:
                return data
        width, height = picture.size
        picture.thumbnail((max(1, int(width * 0.75)), max(1, int(height * 0.75))))
    return None
