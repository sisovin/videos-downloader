from __future__ import annotations

import html
import mimetypes
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

import requests
from requests import exceptions as requests_exceptions

from cli_utils import REQUEST_TIMEOUT
import fb_video_downloader
import yt_video_downloader

CHUNK_SIZE = 1024 * 256
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/136.0.0.0 Safari/537.36"
)
HTML_CONTENT_TYPES = {"text/html", "application/xhtml+xml"}
MEDIA_URL_PATTERN = re.compile(
    r'''(?:src|href)=["'](?P<url>[^"']+\.(?:mp4|mov|webm|mkv|avi|m4v)(?:\?[^"']*)?)["']''',
    re.IGNORECASE,
)
JSON_MEDIA_URL_PATTERN = re.compile(
    r'''https?:\\?/\\?/[^"'\s<>]+\.(?:mp4|mov|webm|mkv|avi|m4v)(?:\\?[^"'\s<>]*)?''',
    re.IGNORECASE,
)

ProgressCallback = Callable[[dict[str, object]], None]
EventCallback = Callable[[str], None]
CancellationCheck = Callable[[], bool]


@dataclass(slots=True)
class DownloadOutcome:
    message: str
    file_path: Path
    file_name: str
    content_type: str | None
    file_type_label: str
    preview_ready: bool
    bytes_downloaded: int = 0
    total_bytes: int | None = None


def classify_file_type(content_type: str | None, file_name: str | None) -> str:
    normalized_type = (content_type or "").lower()
    suffix = Path(file_name or "").suffix.lower()

    if normalized_type.startswith("image/") or suffix in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}:
        return "Image"
    if normalized_type.startswith("video/") or suffix in {".mp4", ".mov", ".webm", ".mkv", ".avi"}:
        return "Video"
    if normalized_type.startswith("audio/") or suffix in {".mp3", ".wav", ".ogg", ".m4a", ".aac"}:
        return "Audio"
    if normalized_type == "application/pdf" or suffix == ".pdf":
        return "PDF"
    if suffix:
        return suffix.removeprefix(".").upper()
    return "File"


def preview_supported(content_type: str | None, file_name: str | None) -> bool:
    normalized_type = (content_type or "").lower()
    suffix = Path(file_name or "").suffix.lower()
    return normalized_type.startswith(("image/", "video/")) or suffix in {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".svg",
        ".mp4",
        ".mov",
        ".webm",
    }


def ensure_not_cancelled(should_cancel: CancellationCheck | None) -> None:
    if should_cancel is not None and should_cancel():
        raise InterruptedError("Download was cancelled by the user.")


def sanitize_filename(file_name: str) -> str:
    cleaned = re.sub(r'[<>:"/|?*\x00-\x1F]', "_", file_name).strip(" .")
    return cleaned or "downloaded-file"


def extract_filename(download_url: str, response: requests.Response) -> str:
    content_disposition = response.headers.get("content-disposition", "")
    filename_match = re.search(r"filename\*=UTF-8''([^;]+)", content_disposition, re.IGNORECASE)
    if filename_match:
        return sanitize_filename(unquote(filename_match.group(1)))

    fallback_match = re.search(r'filename="?([^";]+)"?', content_disposition, re.IGNORECASE)
    if fallback_match:
        return sanitize_filename(fallback_match.group(1))

    parsed_url = urlparse(download_url)
    file_name = sanitize_filename(Path(unquote(parsed_url.path)).name)
    if Path(file_name).suffix:
        return file_name

    content_type = response.headers.get("content-type", "").split(";", 1)[0].strip()
    guessed_extension = mimetypes.guess_extension(content_type) or ""
    if file_name and file_name != "downloaded-file":
        return f"{file_name}{guessed_extension}"

    return f"downloaded-file{guessed_extension or '.bin'}"


def unique_output_path(target_dir: Path, file_name: str) -> Path:
    target_path = target_dir / sanitize_filename(file_name)
    if not target_path.exists():
        return target_path

    stem = target_path.stem
    suffix = target_path.suffix
    counter = 1
    while True:
        candidate = target_dir / f"{stem} ({counter}){suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def normalized_content_type(response: requests.Response) -> str:
    return response.headers.get("content-type", "").split(";", 1)[0].strip().lower()


def is_html_response(response: requests.Response) -> bool:
    return normalized_content_type(response) in HTML_CONTENT_TYPES


def humanize_request_error(exc: requests_exceptions.RequestException, download_url: str) -> str:
    parsed = urlparse(download_url)
    host = parsed.netloc or "the remote server"

    if isinstance(exc, requests_exceptions.SSLError):
        return (
            f"A secure connection to {host} could not be established. "
            "This usually happens when the URL points to a protected web page instead of a direct media file."
        )
    if isinstance(exc, requests_exceptions.Timeout):
        return f"The server at {host} took too long to respond. Please try again with a direct media file URL."
    if isinstance(exc, requests_exceptions.TooManyRedirects):
        return f"The server at {host} redirected too many times. Please verify that the URL is a direct downloadable file."
    if isinstance(exc, requests_exceptions.ConnectionError):
        return f"The app could not connect to {host}. Please verify the link and make sure it points to a direct media file."

    return f"The file could not be fetched from {host}. Please verify that the URL points to a direct downloadable media file."


def extract_media_url_from_html(html_text: str, base_url: str) -> str | None:
    for pattern in (MEDIA_URL_PATTERN, JSON_MEDIA_URL_PATTERN):
        for match in pattern.finditer(html_text):
            raw_url = match.group("url") if "url" in match.groupdict() else match.group(0)
            cleaned_url = html.unescape(raw_url).replace("\\/", "/")
            if cleaned_url.startswith("//"):
                cleaned_url = f"https:{cleaned_url}"

            resolved_url = urljoin(base_url, cleaned_url)
            parsed_url = urlparse(resolved_url)
            if parsed_url.scheme in {"http", "https"} and parsed_url.netloc:
                return resolved_url

    return None


def open_media_response(download_url: str, headers: dict[str, str]) -> tuple[requests.Response, str]:
    try:
        response = requests.get(download_url, stream=True, timeout=REQUEST_TIMEOUT, headers=headers)
        response.raise_for_status()
    except requests_exceptions.RequestException as exc:
        raise ValueError(humanize_request_error(exc, download_url)) from exc

    if not is_html_response(response):
        return response, download_url

    html_text = response.text
    resolved_url = extract_media_url_from_html(html_text, response.url)
    response.close()

    if not resolved_url:
        raise ValueError(
            "The provided URL points to an HTML page instead of a downloadable video file. "
            "Please use a direct media URL or a page that contains an embedded .mp4 source."
        )

    try:
        media_response = requests.get(resolved_url, stream=True, timeout=REQUEST_TIMEOUT, headers=headers)
        media_response.raise_for_status()
    except requests_exceptions.RequestException as exc:
        raise ValueError(humanize_request_error(exc, resolved_url)) from exc

    if is_html_response(media_response):
        media_response.close()
        raise ValueError("Resolved page content is still HTML, so no downloadable .mp4 file was found.")

    return media_response, resolved_url


def download_direct_media(
    url: str,
    target_dir: Path,
    *,
    on_event: EventCallback | None = None,
    on_progress: ProgressCallback | None = None,
    should_cancel: CancellationCheck | None = None,
) -> DownloadOutcome:
    ensure_not_cancelled(should_cancel)
    headers = {"User-Agent": USER_AGENT}
    if on_event is not None:
        on_event(f"Requesting: {url}")

    response: requests.Response | None = None
    try:
        response, resolved_download_url = open_media_response(url, headers)
        if resolved_download_url != url and on_event is not None:
            on_event(f"Resolved media source: {resolved_download_url}")

        ensure_not_cancelled(should_cancel)
        total_bytes_header = response.headers.get("content-length")
        total_bytes = int(total_bytes_header) if total_bytes_header and total_bytes_header.isdigit() else None
        content_type = normalized_content_type(response) or None
        file_name = extract_filename(resolved_download_url, response)
        output_path = unique_output_path(target_dir, file_name)
        file_type_label = classify_file_type(content_type, file_name)
        can_preview = preview_supported(content_type, file_name)

        if on_event is not None:
            on_event(f"Saving as: {output_path.name}")

        downloaded_bytes = 0
        with output_path.open("wb") as output_file:
            for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                if not chunk:
                    continue

                ensure_not_cancelled(should_cancel)
                output_file.write(chunk)
                downloaded_bytes += len(chunk)

                progress = None
                if total_bytes:
                    progress = min((downloaded_bytes / total_bytes) * 100, 100)

                if on_progress is not None:
                    on_progress(
                        {
                            "bytes_downloaded": downloaded_bytes,
                            "total_bytes": total_bytes,
                            "progress": progress,
                            "message": "Downloading media...",
                        }
                    )

        return DownloadOutcome(
            message="Direct media download completed successfully.",
            file_path=output_path,
            file_name=output_path.name,
            content_type=content_type,
            file_type_label=file_type_label,
            preview_ready=can_preview,
            bytes_downloaded=downloaded_bytes,
            total_bytes=total_bytes or downloaded_bytes,
        )
    finally:
        if response is not None:
            response.close()


def download_facebook_job(
    url: str,
    target_dir: Path,
    *,
    on_event: EventCallback | None = None,
    on_progress: ProgressCallback | None = None,
    should_cancel: CancellationCheck | None = None,
) -> DownloadOutcome:
    ensure_not_cancelled(should_cancel)
    output_path = fb_video_downloader.download_facebook_media(
        url,
        target_dir,
        on_event=on_event,
        on_progress=on_progress,
        should_cancel=should_cancel,
    )
    content_type = mimetypes.guess_type(output_path.name)[0]
    return DownloadOutcome(
        message="Facebook video downloaded successfully.",
        file_path=output_path,
        file_name=output_path.name,
        content_type=content_type,
        file_type_label=classify_file_type(content_type, output_path.name),
        preview_ready=preview_supported(content_type, output_path.name),
    )


def download_youtube_job(
    url: str,
    target_dir: Path,
    *,
    on_event: EventCallback | None = None,
    on_progress: ProgressCallback | None = None,
    should_cancel: CancellationCheck | None = None,
) -> DownloadOutcome:
    ensure_not_cancelled(should_cancel)
    downloaded_files = yt_video_downloader.download_youtube_media(
        url,
        target_dir,
        on_event=on_event,
        on_progress=on_progress,
        should_cancel=should_cancel,
    )

    if not downloaded_files:
        raise ValueError("No YouTube files were downloaded.")

    if len(downloaded_files) == 1:
        file_path = downloaded_files[0]
        content_type = mimetypes.guess_type(file_path.name)[0]
        return DownloadOutcome(
            message="YouTube video downloaded successfully.",
            file_path=file_path,
            file_name=file_path.name,
            content_type=content_type,
            file_type_label=classify_file_type(content_type, file_path.name),
            preview_ready=preview_supported(content_type, file_path.name),
        )

    return DownloadOutcome(
        message=f"YouTube playlist download finished with {len(downloaded_files)} files.",
        file_path=target_dir,
        file_name=f"{len(downloaded_files)} YouTube downloads",
        content_type=None,
        file_type_label="Playlist",
        preview_ready=False,
    )
