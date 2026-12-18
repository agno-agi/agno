"""Turn inbound attachments into what a model can take: images it can read, notes for everything else."""

from __future__ import annotations

import asyncio
import io
from collections.abc import Mapping
from threading import Lock
from typing import Any

try:
    from PIL import Image as PILImage
    from PIL import ImageOps
    from pillow_heif import register_heif_opener
except ImportError:
    raise ImportError("`pillow-heif` not installed. Please install using `pip install 'agno[photon]'`")

from agno.media import Image
from agno.tools.photon._api import Api
from agno.tools.photon._results import PhotonToolError
from agno.utils.log import log_warning

# Image types every major model API accepts. Others, such as the HEIC photos iPhones send, are
# converted to JPEG first.
MODEL_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
_MAX_IMAGE_SIDE = 2048
# Converting decodes every pixel, so a small file declaring a huge canvas could take gigabytes.
# A 48-megapixel phone photo fits under this limit.
_MAX_SOURCE_PIXELS = 50_000_000
# Photon can list an attachment before its bytes are final: an inbound WhatsApp photo is first
# served as WhatsApp's encrypted media under its final image type, then replaced a few seconds
# later. Bytes that are not the declared image are downloaded again after these delays. Remove
# this once Photon serves the final bytes when it sends message.received.
_IMAGE_RETRY_DELAYS_SECONDS = (1.0, 2.0, 4.0, 8.0)

_heif_registered = False
_heif_lock = Lock()


def _is_model_image(mime: str, data: bytes) -> bool:
    """Whether the bytes start with the signature of the declared model image type."""
    if mime == "image/jpeg":
        return data.startswith(b"\xff\xd8\xff")
    if mime == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if mime == "image/gif":
        return data.startswith((b"GIF87a", b"GIF89a"))
    return mime == "image/webp" and data[:4] == b"RIFF" and data[8:12] == b"WEBP"


def _to_jpeg(data: bytes) -> bytes | None:
    """Convert an image the model API may reject (HEIC, TIFF, ...) to JPEG; None if not possible."""
    global _heif_registered
    with _heif_lock:
        if not _heif_registered:
            register_heif_opener()
            _heif_registered = True
    try:
        with PILImage.open(io.BytesIO(data)) as source:
            width, height = source.size
            if width * height > _MAX_SOURCE_PIXELS:
                return None
            # The JPEG output drops EXIF, so apply any orientation tag to the pixels first.
            image = ImageOps.exif_transpose(source).convert("RGB")
        image.thumbnail((_MAX_IMAGE_SIDE, _MAX_IMAGE_SIDE))
        output = io.BytesIO()
        image.save(output, "JPEG", quality=90)
        return output.getvalue()
    except Exception:
        return None


def _attachment_note(attachment_id: str, meta: Mapping[str, Any], mime: str) -> str:
    """Tell the agent about an attachment it has to open itself."""
    name = meta.get("filename") or "unnamed"
    size = meta.get("sizeBytes")
    return (
        f"(Attachment {attachment_id}: {name}, {mime}"
        + (f", {size} bytes" if size is not None else "")
        + ". It was not opened for you. If you need its content, read it with your tools, for example"
        " download_attachment to save it as a local file; if none of your tools can read it, say so.)"
    )


async def prepare_media(api: Api, attachment_ids: list[str]) -> tuple[list[Image], list[str]]:
    """Download image attachments for the model and describe every other attachment in a note.

    Only images go to the model directly: every major model API reads them. Any other file, such
    as a document, a recording or a video, is left for the agent to read with its own tools,
    because which files a model can take differs by provider and most reject the rest outright.
    """
    images: list[Image] = []
    notes: list[str] = []
    for attachment_id in attachment_ids:
        try:
            meta = await api.arun(api.request("get_attachment", path={"attachmentId": attachment_id}))
        except PhotonToolError as error:
            log_warning(f"Photon: could not read attachment {attachment_id}: {error.message}")
            notes.append(f"(Attachment {attachment_id} could not be read.)")
            continue
        mime = meta.get("contentType") or "application/octet-stream"
        if not mime.startswith("image/"):
            notes.append(_attachment_note(attachment_id, meta, mime))
            continue
        image = await _image(api, attachment_id, mime)
        if image is None:
            notes.append(f"(Attachment {attachment_id} ({mime}) could not be shown to you.)")
        else:
            images.append(image)
    return images, notes


async def _download(api: Api, attachment_id: str) -> bytes | None:
    try:
        data, _ = await api.arun(api.attachment_bytes(attachment_id))
    except PhotonToolError as error:
        log_warning(f"Photon: could not download attachment {attachment_id}: {error.message}")
        return None
    return data


async def _image(api: Api, attachment_id: str, mime: str) -> Image | None:
    """The attachment as an image the model API accepts, or None."""
    data = await _download(api, attachment_id)
    if data is not None and mime in MODEL_IMAGE_TYPES:
        for delay in _IMAGE_RETRY_DELAYS_SECONDS:
            if data is None or _is_model_image(mime, data):
                break
            await asyncio.sleep(delay)
            data = await _download(api, attachment_id)
        if data is not None and not _is_model_image(mime, data):
            log_warning(f"Photon: attachment {attachment_id} is not a readable {mime}")
            return None
    if data is None:
        return None
    if mime not in MODEL_IMAGE_TYPES:
        # Off the event loop: decoding a 12-megapixel photo would stall the stream heartbeat.
        converted = await asyncio.to_thread(_to_jpeg, data)
        if converted is None:
            log_warning(f"Photon: cannot convert {mime} attachment {attachment_id} to JPEG")
            return None
        data, mime = converted, "image/jpeg"
    return Image(content=data, mime_type=mime)
