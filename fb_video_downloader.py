import html
import os
import re
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

import requests

from cli_utils import (
    REQUEST_TIMEOUT,
    build_parser,
    exit_with_error,
    resolve_output_directory,
    resolve_source_url,
    validate_url,
)

DESKTOP_REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/136.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
}

MOBILE_REQUEST_HEADERS = {
    **DESKTOP_REQUEST_HEADERS,
    "User-Agent": (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 18_4 like Mac OS X) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.4 "
        "Mobile/15E148 Safari/604.1"
    ),
}

VIDEO_URL_PATTERNS = (
    r'"browser_native_hd_url":"([^"]+)"',
    r'"browser_native_sd_url":"([^"]+)"',
    r'"playable_url_quality_hd":"([^"]+)"',
    r'"playable_url":"([^"]+)"',
    r'<meta[^>]+property="og:video"[^>]+content="([^"]+)"',
    r'<iframe[^>]+src="([^"]+)"',
)

ProgressCallback = Callable[[dict[str, object]], None]
EventCallback = Callable[[str], None]
CancellationCheck = Callable[[], bool]


def parse_args():
    parser = build_parser(
        description="Download media from a page URL using requests.",
        url_help="Page URL to inspect for a downloadable video source.",
    )
    return parser.parse_args()


def ensure_not_cancelled(should_cancel: CancellationCheck | None) -> None:
    if should_cancel is not None and should_cancel():
        raise InterruptedError("Download was cancelled by the user.")


def decode_embedded_url(raw_url: str) -> str:
    decoded_url = raw_url.encode("utf-8").decode("unicode_escape")
    decoded_url = html.unescape(decoded_url).replace("\\/", "/")
    return validate_url(decoded_url, "Resolved video URL")


def fetch_page(url: str) -> requests.Response:
    last_error: requests.RequestException | None = None

    for headers in (DESKTOP_REQUEST_HEADERS, MOBILE_REQUEST_HEADERS):
        try:
            response = requests.get(url, headers=headers, timeout=REQUEST_TIMEOUT)
            response.raise_for_status()
            return response
        except requests.HTTPError as exc:
            last_error = exc
            status_code = exc.response.status_code if exc.response is not None else None
            if status_code != 400:
                raise
        except requests.RequestException as exc:
            last_error = exc

    if last_error is not None:
        raise last_error

    raise RuntimeError("Failed to fetch Facebook page.")


def extract_canonical_url(page_html: str) -> str | None:
    match = re.search(r'<meta[^>]+property="og:url"[^>]+content="([^"]+)"', page_html, flags=re.IGNORECASE)
    if not match:
        return None

    canonical_url = html.unescape(match.group(1))
    return validate_url(canonical_url, "Canonical Facebook URL")


def extract_video_url_from_html(page_html: str) -> str | None:
    for pattern in VIDEO_URL_PATTERNS:
        match = re.search(pattern, page_html, flags=re.IGNORECASE)
        if match:
            return decode_embedded_url(match.group(1))

    return None


def get_video_url(url: str) -> str | None:
    response = fetch_page(url)
    page_html = response.text

    video_url = extract_video_url_from_html(page_html)
    if video_url:
        return video_url

    canonical_url = extract_canonical_url(page_html)
    if canonical_url and canonical_url.rstrip("/") != response.url.rstrip("/"):
        canonical_response = fetch_page(canonical_url)
        video_url = extract_video_url_from_html(canonical_response.text)
        if video_url:
            return video_url

    raise ValueError(
        "No downloadable Facebook video source was found on the page. "
        "Try opening the reel/video directly in your browser, then paste that final Facebook video URL instead of a share page."
    )


def build_output_path(video_url: str, output_dir: Path, content_type: str) -> Path:
    parsed_url = urlparse(video_url)
    file_name = os.path.basename(parsed_url.path)

    if not file_name:
        default_extension = ".mp4" if "video" in content_type.lower() else ".bin"
        file_name = f"facebook-video{default_extension}"

    return output_dir / file_name


def download_video(
    video_url: str,
    output_dir: Path,
    *,
    on_event: EventCallback | None = None,
    on_progress: ProgressCallback | None = None,
    should_cancel: CancellationCheck | None = None,
) -> Path:
    ensure_not_cancelled(should_cancel)
    with requests.get(video_url, headers=DESKTOP_REQUEST_HEADERS, stream=True, timeout=REQUEST_TIMEOUT) as response:
        response.raise_for_status()
        output_path = build_output_path(
            video_url,
            output_dir,
            response.headers.get("Content-Type", ""),
        )
        total_bytes_header = response.headers.get("Content-Length", "")
        total_bytes = int(total_bytes_header) if total_bytes_header.isdigit() else None

        if on_event is not None:
            on_event(f"Saving Facebook video as {output_path.name}")

        downloaded_bytes = 0

        with output_path.open("wb") as f:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    ensure_not_cancelled(should_cancel)
                    f.write(chunk)
                    downloaded_bytes += len(chunk)

                    if on_progress is not None:
                        progress = None
                        if total_bytes:
                            progress = min((downloaded_bytes / total_bytes) * 100, 100)

                        on_progress(
                            {
                                "bytes_downloaded": downloaded_bytes,
                                "total_bytes": total_bytes,
                                "progress": progress,
                                "message": "Downloading Facebook video...",
                            }
                        )

    print(f"Downloaded video to {output_path}")
    return output_path


def download_facebook_media(
    source_url: str,
    output_dir: Path,
    *,
    on_event: EventCallback | None = None,
    on_progress: ProgressCallback | None = None,
    should_cancel: CancellationCheck | None = None,
) -> Path:
    validated_source_url = validate_url(source_url, "Facebook URL")
    ensure_not_cancelled(should_cancel)

    if on_event is not None:
        on_event(f"Inspecting Facebook page: {validated_source_url}")

    video_url = get_video_url(validated_source_url)
    ensure_not_cancelled(should_cancel)

    if on_event is not None:
        on_event("Resolved downloadable Facebook video URL.")

    return download_video(
        video_url,
        output_dir,
        on_event=on_event,
        on_progress=on_progress,
        should_cancel=should_cancel,
    )


def main() -> None:
    args = parse_args()
    try:
        source_url = resolve_source_url(
            args.url,
            prompt_text="Enter the page URL to inspect: ",
            missing_message="A page URL is required.",
        )
        output_directory = resolve_output_directory(args.output_dir)
        download_facebook_media(source_url, output_directory)
    except requests.RequestException as exc:
        exit_with_error(f"Request failed: {exc}")
    except (OSError, RuntimeError, TypeError, ValueError, InterruptedError) as exc:
        exit_with_error(str(exc))


if __name__ == "__main__":
    main()
