from __future__ import annotations

import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Any

from nekora_core.sdk import NekoraModule, NekoraTool, ToolContext

try:
    from PIL import Image, ImageOps
except Exception as exc:  # pragma: no cover
    Image = None
    ImageOps = None
    PIL_IMPORT_ERROR = exc
else:
    PIL_IMPORT_ERROR = None


def _require_pillow() -> None:
    if Image is None:
        raise ValueError(f"Pillow is required for NekoraImage: {PIL_IMPORT_ERROR}")


def _input_files(input_data: dict[str, Any], min_files: int, max_files: int) -> list[dict[str, Any]]:
    files = input_data.get("files")
    if not isinstance(files, list):
        files = []
    normalized: list[dict[str, Any]] = []
    for item in files:
        if not isinstance(item, dict):
            continue
        temp_path = item.get("temp_path")
        if not isinstance(temp_path, str):
            continue
        path = Path(temp_path)
        if not path.exists():
            continue
        normalized.append(
            {
                "file_id": str(item.get("file_id") or uuid.uuid4()),
                "name": str(item.get("name") or path.name),
                "mime_type": str(item.get("mime_type") or "application/octet-stream"),
                "size_bytes": int(item.get("size_bytes") or path.stat().st_size),
                "temp_path": str(path),
            }
        )
    if len(normalized) < min_files:
        raise ValueError(f"At least {min_files} file(s) are required")
    if max_files > 0 and len(normalized) > max_files:
        raise ValueError(f"At most {max_files} file(s) are allowed")
    return normalized


def _format_to_ext(target_format: str) -> str:
    mapping = {"jpeg": ".jpg", "jpg": ".jpg", "png": ".png", "webp": ".webp", "bmp": ".bmp", "tiff": ".tiff"}
    ext = mapping.get(target_format.lower())
    if not ext:
        raise ValueError(f"Unsupported target_format: {target_format}")
    return ext


def _save_image(img: Any, suffix: str, fmt: str, quality: int | None = None) -> str:
    with tempfile.NamedTemporaryFile(prefix="nekora_out_", suffix=suffix, delete=False) as tmp:
        options: dict[str, Any] = {}
        if quality is not None:
            options["quality"] = max(1, min(100, quality))
        img.save(tmp.name, format=fmt.upper(), **options)
        return tmp.name


def convert_image(input_data: dict[str, Any], _context: ToolContext) -> dict[str, Any]:
    _require_pillow()
    target_format = str(input_data.get("target_format") or "png").lower()
    ext = _format_to_ext(target_format)
    files = _input_files(input_data, min_files=1, max_files=200)
    batch = len(files) > 1
    quality = input_data.get("quality")
    quality_value = int(quality) if isinstance(quality, (int, float)) else None
    if not batch:
        src = files[0]
        with Image.open(src["temp_path"]) as img:
            out_path = _save_image(img, suffix=ext, fmt=target_format, quality=quality_value)
            width, height = img.size
        return {
            "kind": "file",
            "file_id": str(uuid.uuid4()),
            "file_name": f"{Path(src['name']).stem}{ext}",
            "mime_type": f"image/{'jpeg' if target_format in {'jpg', 'jpeg'} else target_format}",
            "size_bytes": Path(out_path).stat().st_size,
            "width": width,
            "height": height,
            "temp_path": out_path,
        }
    temp_dir = Path(tempfile.mkdtemp(prefix="nekora_convert_batch_"))
    for src in files:
        with Image.open(src["temp_path"]) as img:
            out_file = temp_dir / f"{Path(src['name']).stem}{ext}"
            options: dict[str, Any] = {}
            if quality_value is not None:
                options["quality"] = max(1, min(100, quality_value))
            img.save(out_file, format=target_format.upper(), **options)
    archive_base = tempfile.NamedTemporaryFile(prefix="nekora_convert_", delete=True)
    archive_path = shutil.make_archive(base_name=archive_base.name, format="zip", root_dir=str(temp_dir))
    return {
        "kind": "archive",
        "file_id": str(uuid.uuid4()),
        "file_name": "converted_images.zip",
        "mime_type": "application/zip",
        "size_bytes": Path(archive_path).stat().st_size,
        "temp_path": archive_path,
    }


def resize_image(input_data: dict[str, Any], _context: ToolContext) -> dict[str, Any]:
    _require_pillow()
    files = _input_files(input_data, min_files=1, max_files=1)
    width = int(input_data.get("width") or 0)
    height = int(input_data.get("height") or 0)
    if width <= 0 or height <= 0:
        raise ValueError("width and height must be positive integers")
    src = files[0]
    with Image.open(src["temp_path"]) as img:
        resized = img.resize((width, height))
        suffix = Path(src["name"]).suffix or ".png"
        out_path = _save_image(resized, suffix=suffix, fmt=suffix.replace(".", "") or "png")
    return {
        "kind": "file",
        "file_id": str(uuid.uuid4()),
        "file_name": f"{Path(src['name']).stem}_resized{Path(out_path).suffix}",
        "mime_type": src["mime_type"],
        "size_bytes": Path(out_path).stat().st_size,
        "width": width,
        "height": height,
        "temp_path": out_path,
    }


def optimize_image(input_data: dict[str, Any], _context: ToolContext) -> dict[str, Any]:
    _require_pillow()
    files = _input_files(input_data, min_files=1, max_files=1)
    quality = int(input_data.get("quality") or 75)
    strip_metadata = bool(input_data.get("strip_metadata", True))
    src = files[0]
    with Image.open(src["temp_path"]) as img:
        cleaned = ImageOps.exif_transpose(img)
        save_img = cleaned.copy()
        if strip_metadata:
            save_img.info.pop("exif", None)
        suffix = Path(src["name"]).suffix or ".jpg"
        out_path = _save_image(save_img, suffix=suffix, fmt=suffix.replace(".", "") or "jpeg", quality=quality)
        width, height = save_img.size
    return {
        "kind": "file",
        "file_id": str(uuid.uuid4()),
        "file_name": f"{Path(src['name']).stem}_optimized{Path(out_path).suffix}",
        "mime_type": src["mime_type"],
        "size_bytes": Path(out_path).stat().st_size,
        "width": width,
        "height": height,
        "temp_path": out_path,
    }


def metadata_image(input_data: dict[str, Any], _context: ToolContext) -> dict[str, Any]:
    _require_pillow()
    files = _input_files(input_data, min_files=1, max_files=1)
    src = files[0]
    with Image.open(src["temp_path"]) as img:
        width, height = img.size
        mode = img.mode
        image_format = img.format
        exif = {}
        if hasattr(img, "getexif"):
            raw_exif = img.getexif()
            if raw_exif:
                exif = {str(k): str(v) for k, v in raw_exif.items()}
    return {
        "kind": "metadata",
        "file_id": src["file_id"],
        "file_name": src["name"],
        "mime_type": src["mime_type"],
        "size_bytes": src["size_bytes"],
        "width": width,
        "height": height,
        "metadata": {"format": image_format, "mode": mode, "exif": exif},
    }


IMAGE_INPUT_BASE = {
    "type": "object",
    "required": ["files"],
    "allow_text": False,
    "allow_url": False,
    "accepted_mime_types": ["image/png", "image/jpeg", "image/webp", "image/bmp", "image/tiff"],
    "properties": {"files": {"type": "array"}},
}


def create_module() -> NekoraModule:
    return NekoraModule(
        id="nekora.image",
        name="NekoraImage",
        version="0.1.0",
        description="Image conversion, editing, optimization, and metadata toolkit.",
        author="Nekora",
        permissions=(),
        source="submodule",
        tools=(
            NekoraTool(
                id="image.convert",
                name="Converter",
                description="Convert image format (single file or batch zip output).",
                input_schema={
                    **IMAGE_INPUT_BASE,
                    "min_files": 1,
                    "max_files": 200,
                    "output_kind": "file",
                    "properties": {
                        **IMAGE_INPUT_BASE["properties"],
                        "target_format": {"type": "string"},
                        "quality": {"type": "integer"},
                    },
                },
                output_schema={"type": "object", "properties": {"kind": {"type": "string"}}},
                run=convert_image,
            ),
            NekoraTool(
                id="image.resize",
                name="Resize",
                description="Resize one image to width and height.",
                input_schema={
                    **IMAGE_INPUT_BASE,
                    "min_files": 1,
                    "max_files": 1,
                    "output_kind": "file",
                    "properties": {
                        **IMAGE_INPUT_BASE["properties"],
                        "width": {"type": "integer"},
                        "height": {"type": "integer"},
                    },
                },
                output_schema={"type": "object", "properties": {"kind": {"type": "string"}}},
                run=resize_image,
            ),
            NekoraTool(
                id="image.optimize",
                name="Optimize",
                description="Compress and optimize one image.",
                input_schema={
                    **IMAGE_INPUT_BASE,
                    "min_files": 1,
                    "max_files": 1,
                    "output_kind": "file",
                    "properties": {
                        **IMAGE_INPUT_BASE["properties"],
                        "quality": {"type": "integer"},
                        "strip_metadata": {"type": "boolean"},
                    },
                },
                output_schema={"type": "object", "properties": {"kind": {"type": "string"}}},
                run=optimize_image,
            ),
            NekoraTool(
                id="image.metadata",
                name="Metadata",
                description="Inspect image metadata.",
                input_schema={**IMAGE_INPUT_BASE, "min_files": 1, "max_files": 1, "output_kind": "metadata"},
                output_schema={"type": "object", "properties": {"kind": {"type": "string"}}},
                run=metadata_image,
            ),
        ),
    )
