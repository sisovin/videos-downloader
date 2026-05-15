from __future__ import annotations

import mimetypes
import threading
from pathlib import Path
from urllib.parse import urlparse

from flask import Flask, abort, jsonify, render_template, request, send_file

from download_services import preview_supported
from job_manager import JobManager, VALID_MODES, validate_output_directory


app = Flask(__name__)
job_manager = JobManager()
BROWSE_DIALOG_LOCK = threading.Lock()
UNSUPPORTED_PAGE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
}
VALID_DIRECT_URL_EXAMPLES = (
    "Examples of supported links: "
    "https://cdn.example.com/videos/trailer.mp4, "
    "https://media.example.org/clips/highlight.webm, "
    "https://assets.example.net/exports/event-reel.mov"
)


def validate_download_url(download_url: str) -> None:
    parsed = urlparse(download_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Please enter a valid HTTP or HTTPS URL.")


def validate_supported_source(download_url: str, mode: str) -> None:
    if mode not in {"direct", "owned"}:
        return

    parsed = urlparse(download_url)
    host = parsed.netloc.lower()
    normalized_path = parsed.path.lower().rstrip("/")

    if host in UNSUPPORTED_PAGE_HOSTS:
        raise ValueError(
            "The link you entered looks like a YouTube watch/share page, not a direct downloadable media file. "
            "This web form at http://127.0.0.1:5000/ is the direct-file workflow only. "
            "Your separate local `yt_video_downloader.py` script is the playlist/video workflow. "
            f"{VALID_DIRECT_URL_EXAMPLES}"
        )

    if mode == "direct" and normalized_path.endswith(("/watch", "/playlist", "/shorts")):
        raise ValueError(
            "This link looks like a web page rather than a direct media file. "
            f"Please paste a file URL instead. {VALID_DIRECT_URL_EXAMPLES}"
        )


def browse_output_directory(initial_dir: str | None = None) -> str | None:
    if not BROWSE_DIALOG_LOCK.acquire(blocking=False):
        raise RuntimeError("A directory picker is already open.")

    root = None
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        root.update()

        dialog_options: dict[str, str] = {"title": "Select output directory"}
        if initial_dir:
            candidate = Path(initial_dir).expanduser()
            if candidate.exists() and candidate.is_dir():
                dialog_options["initialdir"] = str(candidate)

        selected_dir = filedialog.askdirectory(**dialog_options)
        if not selected_dir:
            return None

        return str(Path(selected_dir).expanduser())
    except Exception as exc:
        raise RuntimeError(f"Directory browsing is unavailable: {exc}") from exc
    finally:
        if root is not None:
            root.destroy()
        BROWSE_DIALOG_LOCK.release()


@app.get("/")
def index() -> str:
    return render_template("index.html")


@app.post("/api/download/<mode>")
def create_download(mode: str):
    if mode not in VALID_MODES:
        return jsonify({"error": "Invalid downloader mode."}), 404

    payload = request.get_json(silent=True) or request.form
    download_url = str(payload.get("url", "")).strip()
    output_dir = str(payload.get("outputDirectory", "")).strip()

    try:
        validate_download_url(download_url)
        validate_supported_source(download_url, mode)
        validate_output_directory(output_dir)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    job = job_manager.create_job(mode, download_url, output_dir)
    return jsonify({"jobId": job.id, "job": job_manager.serialize_job(job)})


@app.post("/api/browse-directory")
def browse_directory():
    payload = request.get_json(silent=True) or {}
    current_directory = str(payload.get("currentDirectory", "")).strip() or None

    try:
        selected_directory = browse_output_directory(current_directory)
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 400

    if not selected_directory:
        return jsonify({"selected": False, "path": ""})

    return jsonify({"selected": True, "path": selected_directory})


@app.get("/api/jobs")
def list_jobs():
    return jsonify([job_manager.serialize_job(job) for job in job_manager.list_jobs()])


@app.get("/api/jobs/<job_id>")
def get_job_status(job_id: str):
    job = job_manager.get_job(job_id)
    if job is None:
        return jsonify({"error": "Job not found."}), 404

    return jsonify(job_manager.serialize_job(job))


@app.post("/api/jobs/<job_id>/cancel")
def cancel_job(job_id: str):
    try:
        job = job_manager.cancel_job(job_id)
    except KeyError:
        return jsonify({"error": "Job not found."}), 404
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify(job_manager.serialize_job(job))


@app.get("/api/jobs/<job_id>/preview")
def preview_job(job_id: str):
    job = job_manager.get_job(job_id)
    if job is None or not job.file_path:
        abort(404)

    file_path = Path(job.file_path)
    if not file_path.exists() or not preview_supported(job.content_type, job.file_name):
        abort(404)

    return send_file(
        file_path,
        mimetype=job.content_type or mimetypes.guess_type(file_path.name)[0] or "application/octet-stream",
    )


if __name__ == "__main__":
    app.run(debug=True)
