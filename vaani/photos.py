"""Slip photos: checked, turned the right way up, made smaller, and freed of location data."""
from __future__ import annotations

import io
import secrets
from pathlib import Path

from PIL import Image, ImageFilter, ImageOps, ImageStat, UnidentifiedImageError

from . import config, vault

SHARP = 11          # below this, handwriting is hard to read
Image.MAX_IMAGE_PIXELS = 60_000_000


def pages(raw: bytes) -> list[bytes]:
    """A scanned PDF becomes one picture for each page. A photo stays as it is."""
    if not raw.startswith(b"%PDF"):
        return [raw]
    if len(raw) > 4 * config.MAX_UPLOAD_MB * 1024 * 1024:
        raise ValueError(f"The PDF is bigger than {4 * config.MAX_UPLOAD_MB} MB")
    import pypdfium2 as pdfium
    try:
        pdf = pdfium.PdfDocument(raw)
        if len(pdf) > 80:
            raise ValueError("This PDF has more than 80 pages. Please send it in two parts")
        out = []
        for page in pdf:
            scale = min(2.4, 2000 / max(page.get_size()))
            b = io.BytesIO()
            page.render(scale=scale).to_pil().convert("RGB").save(b, "JPEG", quality=88)
            out.append(b.getvalue())
        return out
    except pdfium.PdfiumError as e:
        raise ValueError("This PDF cannot be opened") from e


def save(raw: bytes, clinic_id: int, name: str | None = None) -> tuple[str, bool]:
    """Returns (file name, looks blurred)."""
    if len(raw) > config.MAX_UPLOAD_MB * 1024 * 1024:
        raise ValueError(f"The photo is bigger than {config.MAX_UPLOAD_MB} MB")
    try:
        im = Image.open(io.BytesIO(raw))
        if im.format not in ("JPEG", "PNG", "WEBP", "MPO"):
            raise ValueError("Please use a JPG or PNG photo")
        im = ImageOps.exif_transpose(im).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise ValueError("This file is not a photo") from e
    im.thumbnail((2000, 2000), Image.LANCZOS)
    small = im.convert("L")
    small.thumbnail((900, 900))
    small = small.filter(ImageFilter.GaussianBlur(1))                  # so camera noise does not look like sharp pen lines
    edges = small.filter(ImageFilter.Kernel((3, 3), (0, 1, 0, 1, -4, 1, 0, 1, 0), 1, 128))
    edges = edges.crop((2, 2, edges.width - 2, edges.height - 2))     # the filter leaves the border as it was
    blurred = ImageStat.Stat(edges).var[0] < SHARP
    folder = config.FILES / str(clinic_id)
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{clinic_id}/{name or secrets.token_hex(16)}.jpg"
    out = io.BytesIO()
    im.save(out, "JPEG", quality=84, optimize=True)
    (config.FILES / name).write_bytes(vault.seal(out.getvalue()))
    return name, blurred


def path_of(name: str) -> Path | None:
    path = (config.FILES / name).resolve()
    return path if path.is_relative_to(config.FILES.resolve()) and path.is_file() else None


def read(name: str) -> bytes | None:
    path = path_of(name)
    return vault.unseal(path.read_bytes()) if path else None


def remove(names: list[str]) -> None:
    """Also from the second backup place, so deleted means deleted."""
    for name in names:
        path = path_of(name)
        if path:
            path.unlink()
        if config.BACKUP_DIR:
            (config.BACKUP_DIR / "files" / name).unlink(missing_ok=True)
