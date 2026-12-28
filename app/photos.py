"""Product photos on disk: checked, turned upright, shrunk, and saved as a full picture plus a thumbnail."""
import io
import uuid
from pathlib import Path

from PIL import Image, ImageOps

FULL, THUMB = 1600, 360
MAX_BYTES = 40 * 1024 * 1024
MAX_PIXELS = {"JPEG": 210_000_000, "PNG": 50_000_000, "WEBP": 50_000_000}  # JPEGs are shrunk while decoding, so big ones are fine
SIZES = {"full": ".jpg", "thumb": "-thumb.jpg"}


class BadPhoto(ValueError):
    """The message is shown to Bruce."""


def shrink(data: bytes, smallest: int = 1) -> tuple:
    """(full, thumb) as JPEG bytes. Everything else in the file, such as where it was taken, is dropped."""
    if not data:
        raise BadPhoto("That picture is empty.")
    if len(data) > MAX_BYTES:
        raise BadPhoto("That picture is too big (over 40 MB).")
    try:
        im = Image.open(io.BytesIO(data), formats=tuple(MAX_PIXELS))
        if im.width * im.height > MAX_PIXELS[im.format]:
            raise BadPhoto("That picture is too big.")
        if min(im.size) < smallest:
            raise BadPhoto("That picture is too small.")
        im.draft("RGB", (FULL, FULL))
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA", "P", "PA"):  # see-through parts become white, not black
            im = im.convert("RGBA")
            im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im)
        im = im.convert("RGB")
        im.thumbnail((FULL, FULL), Image.LANCZOS)
    except BadPhoto:
        raise
    except Exception as e:  # Pillow raises many kinds for a broken or unknown file
        raise BadPhoto("Couldn't read that picture. Use a JPEG, PNG or WebP.") from e
    return _jpeg(im, 85), _jpeg(ImageOps.fit(im, (THUMB, THUMB), Image.LANCZOS), 80)


def _jpeg(im, quality) -> bytes:
    out = io.BytesIO()
    im.save(out, "JPEG", quality=quality)
    return out.getvalue()


class PhotoStore:
    def __init__(self, folder):
        self.folder = Path(folder)

    def path(self, file: str, size: str) -> Path:
        return self.folder / (file + SIZES[size])

    def save(self, data: bytes) -> str:
        full, thumb = shrink(data)
        self.folder.mkdir(parents=True, exist_ok=True)
        file = uuid.uuid4().hex
        self.path(file, "full").write_bytes(full)
        self.path(file, "thumb").write_bytes(thumb)
        return file

    def delete(self, file: str) -> None:
        for size in SIZES:
            self.path(file, size).unlink(missing_ok=True)
