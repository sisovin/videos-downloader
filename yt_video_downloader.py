# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false

from collections.abc import Callable
from pathlib import Path
import shutil
from urllib.parse import parse_qs, urlparse
import uuid

from pytubefix import Playlist, YouTube

from cli_utils import (
    REQUEST_TIMEOUT,
    build_parser,
    exit_with_error,
    resolve_output_directory,
    resolve_source_url,
    validate_url,
)

ProgressCallback = Callable[[dict[str, object]], None]
EventCallback = Callable[[str], None]
CancellationCheck = Callable[[], bool]
PARTIAL_DOWNLOAD_DIR_NAME = ".yt-partial"


def parse_args():
    parser = build_parser(
        description="Download media from a playlist or video URL using pytubefix.",
        url_help="Playlist or video URL to download.",
    )
    return parser.parse_args()


def ensure_not_cancelled(should_cancel: CancellationCheck | None) -> None:
    if should_cancel is not None and should_cancel():
        raise InterruptedError("Download was cancelled by the user.")


def is_playlist_url(source_url: str) -> bool:
    parsed_url = urlparse(source_url)
    query_params = parse_qs(parsed_url.query)
    return parsed_url.path.rstrip("/").endswith("/playlist") or "list" in query_params


def select_stream(yt: YouTube):
    video = yt.streams.filter(progressive=True, file_extension="mp4").first()
    if video is None:
        video = yt.streams.first()
    return video


def sanitize_filename(file_name: str) -> str:
    cleaned = "".join("_" if character in '<>:"/\\|?*' or ord(character) < 32 else character for character in file_name)
    cleaned = cleaned.strip(" .")
    return cleaned or "youtube-download.mp4"


def unique_output_path(output_dir: Path, file_name: str) -> Path:
    candidate = output_dir / sanitize_filename(file_name)
    if not candidate.exists():
        return candidate

    stem = candidate.stem
    suffix = candidate.suffix
    counter = 1
    while True:
        next_candidate = output_dir / f"{stem} ({counter}){suffix}"
        if not next_candidate.exists():
            return next_candidate
        counter += 1


def partial_download_root(output_dir: Path) -> Path:
    return output_dir / PARTIAL_DOWNLOAD_DIR_NAME


def cleanup_partial_directory(path: Path | None) -> None:
    if path is None:
        return

    shutil.rmtree(path, ignore_errors=True)
    parent = path.parent
    if parent.name == PARTIAL_DOWNLOAD_DIR_NAME:
        try:
            parent.rmdir()
        except OSError:
            pass


def download_single_video(
    video_url: str,
    output_dir: Path,
    *,
    video_index: int = 1,
    total_videos: int = 1,
    on_event: EventCallback | None = None,
    on_progress: ProgressCallback | None = None,
    should_cancel: CancellationCheck | None = None,
) -> Path:
    validate_url(video_url, "YouTube video URL")
    ensure_not_cancelled(should_cancel)

    stream_total_bytes: int | None = None
    current_title: str | None = None

    def handle_stream_progress(stream, _chunk, bytes_remaining):
        nonlocal stream_total_bytes

        ensure_not_cancelled(should_cancel)

        if on_progress is None:
            return

        if stream_total_bytes is None:
            stream_total_bytes = getattr(stream, "filesize", None) or getattr(stream, "filesize_approx", None)

        if not stream_total_bytes:
            return

        downloaded_bytes = max(stream_total_bytes - int(bytes_remaining), 0)
        current_progress = downloaded_bytes / stream_total_bytes
        overall_progress = ((video_index - 1) + current_progress) / max(total_videos, 1) * 100

        payload: dict[str, object] = {
            "progress": min(overall_progress, 100),
            "message": f"Downloading YouTube item {video_index} of {total_videos}...",
            "current_item_index": video_index,
            "current_item_total": total_videos,
            "current_item_title": current_title,
            "current_item_progress": min(current_progress * 100, 100),
            "current_item_bytes_downloaded": downloaded_bytes,
            "current_item_total_bytes": stream_total_bytes,
            "completed_items": max(video_index - 1, 0),
        }

        if total_videos == 1:
            payload["bytes_downloaded"] = downloaded_bytes
            payload["total_bytes"] = stream_total_bytes

        on_progress(payload)

    ensure_not_cancelled(should_cancel)
    yt = YouTube(video_url, on_progress_callback=handle_stream_progress)
    stream = select_stream(yt)

    if stream is None:
        raise ValueError(f"No downloadable stream found: {video_url}")

    current_title = yt.title

    if on_event is not None:
        on_event(f"Downloading YouTube item {video_index} of {total_videos}: {yt.title}")

    if on_progress is not None:
        on_progress(
            {
                "progress": min(((video_index - 1) / max(total_videos, 1)) * 100, 100),
                "message": f"Preparing YouTube item {video_index} of {total_videos}...",
                "current_item_index": video_index,
                "current_item_total": total_videos,
                "current_item_title": current_title,
                "current_item_progress": 0.0,
                "current_item_bytes_downloaded": 0,
                "current_item_total_bytes": stream_total_bytes,
                "completed_items": max(video_index - 1, 0),
            }
        )

    ensure_not_cancelled(should_cancel)
    partial_root = partial_download_root(output_dir)
    partial_root.mkdir(parents=True, exist_ok=True)
    partial_directory = partial_root / f"{video_index:04d}-{uuid.uuid4().hex}"
    partial_directory.mkdir(parents=True, exist_ok=True)

    downloaded_path: Path | None = None
    try:
        downloaded_path = Path(stream.download(output_path=str(partial_directory), timeout=REQUEST_TIMEOUT))
        ensure_not_cancelled(should_cancel)

        final_path = unique_output_path(output_dir, downloaded_path.name)
        shutil.move(str(downloaded_path), final_path)
    except InterruptedError:
        cleanup_partial_directory(partial_directory)
        raise
    except (OSError, RuntimeError, TypeError, ValueError):
        cleanup_partial_directory(partial_directory)
        raise
    else:
        cleanup_partial_directory(partial_directory)

    if on_progress is not None:
        payload: dict[str, object] = {
            "progress": min(video_index / max(total_videos, 1) * 100, 100),
            "message": f"Finished YouTube item {video_index} of {total_videos}.",
            "current_item_index": video_index,
            "current_item_total": total_videos,
            "current_item_title": current_title,
            "current_item_progress": 100.0,
            "current_item_bytes_downloaded": stream_total_bytes,
            "current_item_total_bytes": stream_total_bytes,
            "completed_items": video_index,
        }
        if total_videos == 1:
            payload["bytes_downloaded"] = stream_total_bytes
            payload["total_bytes"] = stream_total_bytes
        on_progress(payload)

    return final_path


def download_from_playlist(
    playlist_url: str,
    output_dir: Path,
    *,
    on_event: EventCallback | None = None,
    on_progress: ProgressCallback | None = None,
    should_cancel: CancellationCheck | None = None,
) -> list[Path]:
    ensure_not_cancelled(should_cancel)
    playlist = Playlist(playlist_url)
    video_urls = list(playlist.video_urls)

    print(f"Found {len(video_urls)} videos to download.")

    if on_event is not None:
        on_event(f"Found {len(video_urls)} YouTube videos in the playlist.")

    downloaded_files: list[Path] = []

    for index, url in enumerate(video_urls, start=1):
        ensure_not_cancelled(should_cancel)
        print(f"Processing: {url}")

        try:
            downloaded_files.append(
                download_single_video(
                    url,
                    output_dir,
                    video_index=index,
                    total_videos=len(video_urls),
                    on_event=on_event,
                    on_progress=on_progress,
                    should_cancel=should_cancel,
                )
            )
            print(f"Downloaded: {url}")
        except InterruptedError:
            raise
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            print(f"Failed to download {url}: {exc}")
            if on_event is not None:
                on_event(f"Failed to download playlist item {index}: {exc}")

    return downloaded_files


def download_youtube_media(
    source_url: str,
    output_dir: Path,
    *,
    on_event: EventCallback | None = None,
    on_progress: ProgressCallback | None = None,
    should_cancel: CancellationCheck | None = None,
) -> list[Path]:
    validated_source_url = validate_url(source_url, "YouTube URL")
    ensure_not_cancelled(should_cancel)

    if is_playlist_url(validated_source_url):
        return download_from_playlist(
            validated_source_url,
            output_dir,
            on_event=on_event,
            on_progress=on_progress,
            should_cancel=should_cancel,
        )

    return [
        download_single_video(
            validated_source_url,
            output_dir,
            on_event=on_event,
            on_progress=on_progress,
            should_cancel=should_cancel,
        )
    ]


def main() -> None:
    args = parse_args()
    try:
        source_url = resolve_source_url(
            args.url,
            prompt_text="Enter the playlist or video URL to download: ",
            missing_message="A playlist or video URL is required.",
        )
        output_dir = resolve_output_directory(args.output_dir)
        download_youtube_media(source_url, output_dir)
    except (OSError, RuntimeError, TypeError, ValueError, InterruptedError) as exc:
        exit_with_error(str(exc))


if __name__ == "__main__":
    main()
