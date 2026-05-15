from __future__ import annotations

import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from download_services import (
    DownloadOutcome,
    download_direct_media,
    download_facebook_job,
    download_youtube_job,
)

VALID_MODES = {"direct", "owned", "facebook", "youtube"}
_CANCELLABLE_STATES = {"queued", "running", "cancelling"}
_PROGRESS_UPDATE_KEYS = {
    "progress",
    "bytes_downloaded",
    "total_bytes",
    "message",
    "current_item_index",
    "current_item_total",
    "current_item_title",
    "current_item_progress",
    "current_item_bytes_downloaded",
    "current_item_total_bytes",
    "completed_items",
}


class DownloadCancelledError(Exception):
    pass


@dataclass
class DownloadJob:
    id: str
    mode: str
    url: str
    output_dir: str
    created_at: str
    status: str = "queued"
    message: str = "Waiting to start download..."
    progress: float = 0.0
    bytes_downloaded: int = 0
    total_bytes: int | None = None
    file_path: str | None = None
    file_name: str | None = None
    content_type: str | None = None
    file_type_label: str | None = None
    preview_ready: bool = False
    error: str | None = None
    completed_at: str | None = None
    cancel_requested: bool = False
    events: list[str] = field(default_factory=list)
    current_item_index: int | None = None
    current_item_total: int | None = None
    current_item_title: str | None = None
    current_item_progress: float | None = None
    current_item_bytes_downloaded: int | None = None
    current_item_total_bytes: int | None = None
    completed_items: int = 0

    def add_event(self, message: str) -> None:
        self.events.append(message)
        self.events = self.events[-12:]

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def validate_output_directory(output_dir: str) -> Path:
    if not output_dir.strip():
        raise ValueError("Please provide an output directory.")

    target_dir = Path(output_dir).expanduser()
    target_dir.mkdir(parents=True, exist_ok=True)
    return target_dir


def platform_label(mode: str) -> str:
    match mode:
        case "youtube":
            return "YouTube"
        case "facebook":
            return "Facebook"
        case "owned":
            return "Owned media"
        case _:
            return "Direct media"


class JobManager:
    def __init__(self) -> None:
        self._jobs: dict[str, DownloadJob] = {}
        self._jobs_lock = threading.Lock()

    def update_job(self, job_id: str, **changes: object) -> DownloadJob:
        with self._jobs_lock:
            job = self._jobs[job_id]
            for key, value in changes.items():
                setattr(job, key, value)
            return job

    def add_job_event(self, job_id: str, message: str) -> None:
        with self._jobs_lock:
            self._jobs[job_id].add_event(message)

    def get_job(self, job_id: str) -> DownloadJob | None:
        with self._jobs_lock:
            return self._jobs.get(job_id)

    def serialize_job(self, job: DownloadJob) -> dict[str, object]:
        payload = job.to_dict()
        payload["preview_url"] = f"/api/jobs/{job.id}/preview" if job.preview_ready and job.file_path else None
        payload["can_cancel"] = job.status in _CANCELLABLE_STATES
        return payload

    def list_jobs(self) -> list[DownloadJob]:
        with self._jobs_lock:
            return sorted(self._jobs.values(), key=lambda item: item.created_at, reverse=True)

    def create_job(self, mode: str, url: str, output_dir: str) -> DownloadJob:
        job = DownloadJob(
            id=uuid.uuid4().hex,
            mode=mode,
            url=url,
            output_dir=output_dir,
            created_at=utc_timestamp(),
        )
        job.add_event("Download request created.")

        with self._jobs_lock:
            self._jobs[job.id] = job

        worker = threading.Thread(target=self._download_worker, args=(job.id,), daemon=True)
        worker.start()
        return job

    def cancel_job(self, job_id: str) -> DownloadJob:
        with self._jobs_lock:
            job = self._jobs.get(job_id)
            if job is None:
                raise KeyError(job_id)

            if job.status in {"completed", "failed", "cancelled"}:
                raise ValueError(f"Job is already {job.status}.")

            job.cancel_requested = True
            job.status = "cancelling"
            job.message = f"Cancelling {platform_label(job.mode).lower()} download..."
            job.add_event("Cancellation requested.")
            return job

    def _ensure_not_cancelled(self, job_id: str) -> None:
        job = self.get_job(job_id)
        if job and job.cancel_requested:
            raise DownloadCancelledError("Download was cancelled by the user.")

    def _cleanup_cancelled_file(self, job: DownloadJob | None) -> None:
        if not job or not job.file_path:
            return

        file_path = Path(job.file_path)
        if file_path.exists() and file_path.is_file():
            file_path.unlink(missing_ok=True)

    def _cancel_message(self, job: DownloadJob | None) -> str:
        if job is None:
            return "Download cancelled."

        if job.mode == "youtube" and job.current_item_total and job.current_item_total > 1:
            return (
                "YouTube playlist download cancelled after "
                f"{job.completed_items} of {job.current_item_total} items."
            )

        return f"{platform_label(job.mode)} download cancelled."

    def _apply_outcome(self, job_id: str, outcome: DownloadOutcome) -> None:
        self.update_job(
            job_id,
            status="completed",
            message=outcome.message,
            progress=100.0,
            bytes_downloaded=outcome.bytes_downloaded,
            total_bytes=outcome.total_bytes,
            file_path=str(outcome.file_path),
            file_name=outcome.file_name,
            content_type=outcome.content_type,
            file_type_label=outcome.file_type_label,
            preview_ready=outcome.preview_ready,
            completed_at=utc_timestamp(),
            error=None,
            cancel_requested=False,
        )
        self.add_job_event(job_id, f"Finished: {outcome.file_path}")

    def _download_worker(self, job_id: str) -> None:
        job = self.get_job(job_id)
        if job is None:
            return

        url = job.url
        output_dir = job.output_dir
        mode = job.mode

        def push_progress(update: dict[str, object]) -> None:
            self._ensure_not_cancelled(job_id)
            allowed_updates = {
                key: value
                for key, value in update.items()
                if key in _PROGRESS_UPDATE_KEYS and value is not None
            }
            if allowed_updates:
                self.update_job(job_id, **allowed_updates)

        def push_event(message: str) -> None:
            self._ensure_not_cancelled(job_id)
            self.add_job_event(job_id, message)

        def should_cancel() -> bool:
            job_state = self.get_job(job_id)
            return bool(job_state and job_state.cancel_requested)

        try:
            self.update_job(job_id, status="running", message="Validating destination...")
            self.add_job_event(job_id, f"Preparing output directory: {output_dir}")
            self._ensure_not_cancelled(job_id)
            target_dir = validate_output_directory(output_dir)

            if mode == "facebook":
                self.update_job(job_id, message="Resolving Facebook media source...")
                self._apply_outcome(
                    job_id,
                    download_facebook_job(
                        url,
                        target_dir,
                        on_event=push_event,
                        on_progress=push_progress,
                        should_cancel=should_cancel,
                    ),
                )
                return

            if mode == "youtube":
                self.update_job(job_id, message="Resolving YouTube media source...")
                self._apply_outcome(
                    job_id,
                    download_youtube_job(
                        url,
                        target_dir,
                        on_event=push_event,
                        on_progress=push_progress,
                        should_cancel=should_cancel,
                    ),
                )
                return

            self.update_job(job_id, message="Connecting to media source...")
            self._apply_outcome(
                job_id,
                download_direct_media(
                    url,
                    target_dir,
                    on_event=push_event,
                    on_progress=push_progress,
                    should_cancel=should_cancel,
                ),
            )

        except (DownloadCancelledError, InterruptedError) as exc:
            cancelled_job = self.get_job(job_id)
            self._cleanup_cancelled_file(cancelled_job)
            self.update_job(
                job_id,
                status="cancelled",
                message=self._cancel_message(cancelled_job),
                error=None,
                completed_at=utc_timestamp(),
                file_path=None,
                preview_ready=False,
                cancel_requested=False,
            )
            self.add_job_event(job_id, str(exc))
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            self.update_job(
                job_id,
                status="failed",
                message=f"{platform_label(mode)} download failed.",
                error=str(exc),
                completed_at=utc_timestamp(),
            )
            self.add_job_event(job_id, f"Error: {exc}")
