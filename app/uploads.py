"""Safe file upload, build archive extraction and file type helpers."""

from __future__ import annotations

import io
import re
import shutil
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from fastapi import HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError

from .config import Settings
from .services import safe_filename

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
DOCUMENT_EXTENSIONS = {".pdf", ".txt", ".md", ".rtf", ".csv"}
ARCHIVE_EXTENSIONS = {".zip", ".7z", ".rar"}
DESIGN_EXTENSIONS = {".psd", ".psb", ".clip", ".sai", ".aseprite"}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".ogg", ".flac", ".m4a"}
VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov", ".ogv"}
CODE_EXTENSIONS = {".rpy", ".json", ".yml", ".yaml", ".xml"}
RESOURCE_EXTENSIONS = (
    IMAGE_EXTENSIONS
    | DOCUMENT_EXTENSIONS
    | ARCHIVE_EXTENSIONS
    | DESIGN_EXTENSIONS
    | AUDIO_EXTENSIONS
    | VIDEO_EXTENSIONS
    | CODE_EXTENSIONS
)

# Keep the writable upload tree understandable without putting arbitrary
# user-controlled folder names on disk.
CATEGORY_FOLDERS = {
    "立绘": "characters",
    "背景": "backgrounds",
    "CG": "cg",
    "剧本": "scripts",
    "音频": "audio",
    "音效": "sfx",
    "UI": "ui",
    "工程": "engine",
    "其他": "misc",
}

MIME_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".pdf": "application/pdf",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".csv": "text/csv; charset=utf-8",
    ".rtf": "application/rtf",
    ".zip": "application/zip",
    ".7z": "application/x-7z-compressed",
    ".rar": "application/vnd.rar",
    ".psd": "image/vnd.adobe.photoshop",
    ".psb": "image/vnd.adobe.photoshop",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
    ".flac": "audio/flac",
    ".m4a": "audio/mp4",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mov": "video/quicktime",
    ".ogv": "video/ogg",
    ".rpy": "text/plain; charset=utf-8",
    ".json": "application/json",
    ".yml": "text/yaml; charset=utf-8",
    ".yaml": "text/yaml; charset=utf-8",
    ".xml": "application/xml",
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".wasm": "application/wasm",
    ".svg": "image/svg+xml",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".ttf": "font/ttf",
    ".otf": "font/otf",
}


def mime_for(filename: str) -> str:
    return MIME_TYPES.get(Path(filename).suffix.lower(), "application/octet-stream")


def _read_upload_to_path(upload: UploadFile, target: Path, limit_bytes: int) -> int:
    target.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    upload.file.seek(0)
    with target.open("wb") as output:
        while True:
            chunk = upload.file.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > limit_bytes:
                output.close()
                target.unlink(missing_ok=True)
                raise HTTPException(
                    status_code=413,
                    detail=f"文件超过 {limit_bytes // (1024 * 1024)} MB 限制。",
                )
            output.write(chunk)
    return total


def _save_image_upload(
    upload: UploadFile,
    settings: Settings,
    folder: str,
    *,
    label: str,
    max_bytes: int = 5 * 1024 * 1024,
    max_side: int = 5000,
) -> dict[str, Any]:
    if upload is None or not upload.filename:
        raise HTTPException(status_code=400, detail=f"请选择{label}。")
    filename = safe_filename(upload.filename)
    suffix = Path(filename).suffix.lower()
    if suffix not in IMAGE_EXTENSIONS:
        raise HTTPException(status_code=415, detail=f"{label}仅支持 PNG、JPG、WEBP 或 GIF 图片。")
    data = upload.file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(status_code=413, detail=f"{label}不能超过 5 MB。")
    try:
        image = Image.open(io.BytesIO(data))
        width, height = image.size
        image.verify()
        if width > max_side or height > max_side:
            raise HTTPException(status_code=400, detail=f"{label}尺寸不能超过 {max_side}×{max_side} 像素。")
    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise HTTPException(status_code=415, detail=f"{label}不是有效的图片文件。") from exc
    relative = Path("uploads") / folder / f"{uuid.uuid4().hex}{suffix}"
    target = settings.data_dir / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return {
        "relative_path": relative.as_posix(),
        "file_name": filename,
        "mime_type": mime_for(filename),
        "file_size": len(data),
    }


def save_project_background(upload: UploadFile, settings: Settings) -> dict[str, Any]:
    return _save_image_upload(upload, settings, "projects", label="项目背景")


def save_user_avatar(upload: UploadFile, settings: Settings) -> dict[str, Any]:
    return _save_image_upload(upload, settings, "avatars", label="头像")


def save_brand_icon(upload: UploadFile, settings: Settings) -> dict[str, Any]:
    return _save_image_upload(upload, settings, "branding", label="品牌图标")


def save_resource_file(upload: UploadFile, settings: Settings, category: str = "其他") -> dict[str, Any]:
    if upload is None or not upload.filename:
        raise HTTPException(status_code=400, detail="请选择要上传的文件。")
    filename = safe_filename(upload.filename)
    suffix = Path(filename).suffix.lower()
    if suffix not in RESOURCE_EXTENSIONS:
        raise HTTPException(
            status_code=415,
            detail="不支持的文件类型。可上传图片、PDF、文本、音频、设计稿或压缩包。",
        )
    limit = settings.max_upload_mb * 1024 * 1024
    folder = CATEGORY_FOLDERS.get(category, "misc")
    relative = Path("uploads") / folder / f"{uuid.uuid4().hex}{suffix}"
    target = settings.data_dir / relative
    size = _read_upload_to_path(upload, target, limit)
    if size == 0:
        target.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="文件为空，请重新选择。")
    return {
        "relative_path": relative.as_posix(),
        "file_name": filename,
        "mime_type": mime_for(filename),
        "file_size": size,
    }


def _safe_zip_member(name: str) -> PurePosixPath | None:
    raw = name.replace("\\", "/")
    if "\x00" in raw or re.match(r"^[A-Za-z]:", raw):
        return None
    path = PurePosixPath(raw)
    if path.is_absolute():
        return None
    parts = [part for part in path.parts if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        return None
    if "__MACOSX" in parts:
        return None
    return PurePosixPath(*parts)


def extract_web_build(upload: UploadFile, settings: Settings) -> dict[str, Any]:
    if upload is None or not upload.filename:
        raise HTTPException(status_code=400, detail="请选择 Ren'Py Web 构建 ZIP。")
    filename = safe_filename(upload.filename)
    if Path(filename).suffix.lower() != ".zip":
        raise HTTPException(status_code=415, detail="Web 构建必须上传 .zip 压缩包。")

    limit = settings.max_build_mb * 1024 * 1024
    staging = settings.build_dir / ".staging"
    staging.mkdir(parents=True, exist_ok=True)
    zip_path = staging / f"{uuid.uuid4().hex}.zip"
    try:
        size = _read_upload_to_path(upload, zip_path, limit)
        if size == 0:
            raise HTTPException(status_code=400, detail="构建压缩包为空。")

        build_name = f"web-{uuid.uuid4().hex[:12]}"
        target = settings.build_dir / build_name
        target.mkdir(parents=True, exist_ok=False)
        extracted_total = 0
        extracted_count = 0
        max_extracted = 2 * 1024 * 1024 * 1024
        try:
            with zipfile.ZipFile(zip_path) as archive:
                infos = archive.infolist()
                if len(infos) > 12_000:
                    raise HTTPException(status_code=400, detail="压缩包文件数量过多。")
                for info in infos:
                    if info.is_dir():
                        continue
                    member = _safe_zip_member(info.filename)
                    if member is None:
                        raise HTTPException(status_code=400, detail="压缩包包含不安全的路径。")
                    mode = (info.external_attr >> 16) & 0o170000
                    if mode == 0o120000:
                        raise HTTPException(status_code=400, detail="压缩包包含不受支持的符号链接。")
                    extracted_count += 1
                    if extracted_count > 12_000:
                        raise HTTPException(status_code=413, detail="压缩包文件数量过多。")
                    destination = target.joinpath(*member.parts)
                    resolved = destination.resolve()
                    try:
                        resolved.relative_to(target.resolve())
                    except ValueError:
                        raise HTTPException(status_code=400, detail="压缩包包含不安全的路径。")
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(info, "r") as source, destination.open("wb") as output:
                        while True:
                            chunk = source.read(1024 * 1024)
                            if not chunk:
                                break
                            extracted_total += len(chunk)
                            if extracted_total > max_extracted:
                                raise HTTPException(status_code=413, detail="构建解压后体积过大。")
                            output.write(chunk)
        except zipfile.BadZipFile as exc:
            shutil.rmtree(target, ignore_errors=True)
            raise HTTPException(status_code=400, detail="无法读取 ZIP，文件可能已损坏。") from exc
        except RuntimeError as exc:
            shutil.rmtree(target, ignore_errors=True)
            raise HTTPException(status_code=400, detail="ZIP 使用了不支持或已损坏的压缩格式。") from exc
        except Exception:
            shutil.rmtree(target, ignore_errors=True)
            raise

        index_files = sorted(
            (path for path in target.rglob("index.html") if path.is_file()),
            key=lambda item: (len(item.relative_to(target).parts), len(str(item))),
        )
        if not index_files:
            shutil.rmtree(target, ignore_errors=True)
            raise HTTPException(
                status_code=400,
                detail="压缩包内未找到 index.html。请上传 Ren'Py 导出的完整 Web 构建。",
            )
        entry = index_files[0].relative_to(target).as_posix()
        return {
            "build_path": build_name,
            "entry_path": entry,
            "file_name": filename,
            "file_size": extracted_total,
            "archive_size": size,
        }
    finally:
        zip_path.unlink(missing_ok=True)


def delete_data_file(settings: Settings, relative_path: str | None) -> None:
    """Delete a stored data file without allowing paths outside ``data/``."""

    if not relative_path:
        return
    data_root = settings.data_dir.resolve()
    target = (settings.data_dir / relative_path).resolve()
    if target == data_root or data_root not in target.parents:
        return
    target.unlink(missing_ok=True)


def delete_build_directory(settings: Settings, build_path: str) -> None:
    base = settings.build_dir.resolve()
    target = (settings.build_dir / build_path).resolve()
    if target.parent == base and target != base and not target.name.startswith("."):
        shutil.rmtree(target, ignore_errors=True)
