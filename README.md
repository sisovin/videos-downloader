# Videos Downloader

A modern Flask-based video download workspace with a polished web UI, two dynamic download source modes, and simple standalone Python scripts for experimentation.

> For the full architecture, repository tree, API behavior, job lifecycle, and implementation details, see [`FULL-DOCUMENT.md`](./FULL-DOCUMENT.md).

## Overview

This project now centers on a responsive Flask application that provides **four download workflows** through the browser:

- **Direct URL Downloader** — for direct HTTP/HTTPS media file links
- **Owned Media Downloader** — for media you own or are authorized to archive
- **YouTube Downloader** — for YouTube videos and playlists
- **Facebook Downloader** — for Facebook reel/video page extraction and download

The web app is designed for practical local use on Windows and includes a modern UI with queue management, previews, history, theme switching, cancellation, and richer per-item playlist progress.

![Demo UI for Videos Downloader Studio](/public/01-Home-Page.png)

The repository also contains two standalone Python scripts:

- `yt_video_downloader.py` — a simple playlist/video downloader script using `pytubefix`
- `fb_video_downloader.py` — an experimental page/video extraction script using `requests`

> **Important:** Use this project only for media you own or are authorized to download.

---

## Features

### Flask web app

- Four-tab workflow:
  - **Direct URL Downloader**
  - **Owned Media Downloader**
  - **YouTube Downloader**
  - **Facebook Downloader**
- Modern, mobile-first UI
- Dark/light theme toggle
- Drag-and-drop URL history
- Recent output directory history
- Background job queue with live status polling
- Cancel button for active jobs
- Per-item playlist progress for YouTube playlist downloads
- File type badges
- Preview thumbnails/players for supported image and video files
- Automatic file naming and duplicate-safe output paths
- Output directory auto-creation

### Backend behavior

- Chunked streaming downloads using `requests`
- In-memory job store with per-job event log
- Dedicated `job_manager.py` orchestration layer for queue state and worker execution
- Shared `download_services.py` service layer for direct/Facebook/YouTube execution paths
- Progress tracking using `content-length` when available
- Cancellation support during streaming
- Safer staged cleanup for partially downloaded YouTube playlist items on cancel
- Preview endpoint for supported completed files
- JSON APIs for queue and job detail views

### Included standalone scripts

- `yt_video_downloader.py`
  - Uses `pytubefix`
  - Iterates playlist video URLs
  - Prefers progressive MP4 streams
  - Falls back to any available stream
- `fb_video_downloader.py`
  - Fetches page HTML and attempts to extract a media URL
  - Downloads to a user-specified directory
  - Best viewed as a basic experimental script rather than a production-safe workflow

---

## Tech stack

- **Python 3.12**
- **Flask 3**
- **Requests**
- **Vanilla JavaScript**
- **Responsive CSS**

---

## Project structure

- `app.py` — Flask application entrypoint and HTTP routes
- `job_manager.py` — in-memory job store, worker threads, and cancellation handling
- `download_services.py` — shared service layer for direct/Facebook/YouTube download execution
- `requirements.txt` — Python dependencies
- `templates/index.html` — primary UI template
- `static/app.js` — frontend logic for tabs, queue, history, theme, previews, cancellation, and playlist item progress
- `static/styles.css` — responsive UI styling
- `yt_video_downloader.py` — standalone YouTube-style downloader script
- `fb_video_downloader.py` — standalone page/media extraction script
- `FULL-DOCUMENT.md` — full technical specification generated from the current repository structure and implementation
- `mp4/` — local media output folder currently present in the workspace

---

## Technical specification

For a complete engineering reference, use [`FULL-DOCUMENT.md`](./FULL-DOCUMENT.md).

It includes:

- repository tree /F style structure
- module-by-module responsibilities
- API route contract
- job lifecycle and cancellation model
- YouTube/Facebook/direct download execution flow
- UI architecture and playlist progress behavior
- current limitations and recommended next improvements

---

## Getting started

### 1. Create and activate a virtual environment

On Windows PowerShell:

- create the environment with Python
- activate `.venv`

### 2. Install dependencies

Install the required packages from `requirements.txt`.

Dependencies currently used by the Flask app:

- `Flask>=3.0,<4.0`
- `requests>=2.32,<3.0`

> Note: `yt_video_downloader.py` also requires `pytubefix`, which is not currently listed in `requirements.txt`.

### 3. Run the web app

Start the Flask application by running `app.py` with the virtual environment’s Python.

Then open your browser at:

- `http://127.0.0.1:5000`

---

## Using the web app

### Direct URL Downloader

Use this tab when you have a direct HTTP/HTTPS link to a media file.

Typical flow:

1. Paste the media URL
2. Enter a local output directory
3. Start the download
4. Watch progress and job status
5. Preview the result if supported

### Owned Media Downloader

Use this tab for media you own or are explicitly allowed to archive.

Typical flow:

1. Paste the owned media URL
2. Choose the output directory
3. Start the job
4. Monitor status in the queue
5. Cancel if needed

### UI conveniences

- Click history chips to reuse recent URLs or folders
- Drag URL history chips into the URL field
- Toggle dark/light mode from the header
- Review active and completed jobs in the queue card

---

## API routes

The Flask app exposes the following endpoints:

### `GET /`

Renders the main web interface.

### `POST /api/download/<mode>`

Creates a new download job.

Valid modes:

- `direct`
- `owned`
- `youtube`
- `facebook`

Expected payload fields:

- `url`
- `outputDirectory`

### `GET /api/jobs`

Returns all jobs ordered by newest first.

### `GET /api/jobs/<job_id>`

Returns details for a single job.

### `POST /api/jobs/<job_id>/cancel`

Requests cancellation for a queued or running job.

### `GET /api/jobs/<job_id>/preview`

Serves previewable files for completed jobs when supported.

---

## Download job model

Each download job tracks:

- unique job ID
- mode
- source URL
- output directory
- status
- progress percentage
- bytes downloaded
- total bytes if available
- file path and file name
- content type
- file type label
- preview availability
- completion timestamp
- cancellation state
- recent event log entries

Current statuses include:

- `queued`
- `running`
- `cancelling`
- `cancelled`
- `completed`
- `failed`

---

## Current behavior and limitations

- The queue is stored **in memory**, so jobs reset when the Flask process restarts.
- Cancellation is **cooperative**, meaning the worker stops between streamed chunks.
- Preview support is currently intended for common:
  - image formats
  - video formats
- Progress is best when the remote server provides `content-length`.
- `fb_video_downloader.py` uses brittle HTML parsing and may not work reliably across page formats.
- `yt_video_downloader.py` depends on `pytubefix` and may require separate dependency installation.

---

## Development notes

### Recent UI/UX upgrades

The project now includes:

- drag-and-drop URL history
- recent output directories
- dark/light theme toggle
- download queue view
- cancel button for active jobs
- file type badges and thumbnails
- per-item playlist progress for YouTube playlist jobs

### Architecture snapshot

The current runtime flow is:

- `app.py` handles Flask routing and request validation
- `job_manager.py` owns queue state and worker threads
- `download_services.py` routes actual download execution
- source-specific modules (`yt_video_downloader.py`, `fb_video_downloader.py`) perform platform logic

For the full version of this architecture note, use [`FULL-DOCUMENT.md`](./FULL-DOCUMENT.md).

### Verified during the latest update

The following were successfully validated:

- `app.py` compiles with `py_compile`
- Flask test client returns `200` for `/`
- Rendered HTML contains:
  - theme toggle
  - queue list
  - cancel action
  - preview frame
- editor diagnostics reported no errors for:
  - `app.py`
  - `templates/index.html`
  - `static/app.js`
  - `static/styles.css`

---

## Recommended next improvements

If you want to continue evolving this project, good next steps would be:

- persist jobs in SQLite instead of memory
- move legacy script dependencies into `requirements.txt`
- add unit tests for URL validation and file naming
- add integration tests for API routes
- support configurable app port and host via environment variables
- provide explicit download output presets in the UI
- add a “clear completed jobs” control

---

## Troubleshooting

### The app opens but downloads do not start

Check:

- the URL is valid and directly reachable
- the output directory is writable
- the remote server allows direct download requests

### Progress stays on “Syncing...”

Some servers do not provide `content-length`, so the app cannot compute exact percentage progress.

### Preview does not appear

Previews only work for supported file types and only after successful completion.

### The standalone YouTube script runs but downloads fail

That script depends on `pytubefix` and external platform behavior, which can change over time.

---

## Safety and usage note

This repository should be used only for downloading or archiving media that you own, control, or are explicitly authorized to access and save.

---

## Completion summary

Implemented the advanced UX feature set you asked for in `app.py`, `index.html`, `app.js`, and `styles.css`, then verified it with diagnostics plus backend smoke tests. The Flask app now supports theme switching, URL/output history, queue view, cancel actions, and file preview/badging.
