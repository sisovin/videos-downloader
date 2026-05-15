# FULL DOCUMENT — TECHNICAL SPECIFICATION

## 1. Document Purpose

This document provides a full technical specification for the `videos-downloader` project based on the current repository structure and implementation.

It is intended to help:

- developers understand the codebase quickly
- maintainers modify or extend the system safely
- reviewers understand runtime flow and responsibilities
- future contributors onboard without reverse-engineering everything from source

This specification is based on the actual repository contents and current implementation state as of **May 15, 2026**.

---

## 2. System Overview

`videos-downloader` is a **Flask-based local web application plus CLI toolkit** for downloading media from multiple sources.

The application supports four operational modes:

1. **Direct URL Downloader**
   - for direct media links such as `.mp4`, `.webm`, `.mov`
2. **Owned Media Downloader**
   - same direct-download mechanics, but intended for user-controlled media/archive workflows
3. **YouTube Downloader**
   - downloads YouTube videos or playlists using `pytubefix`
4. **Facebook Downloader**
   - resolves Facebook page/video URLs into downloadable media using HTML extraction and then downloads the file

The system has two interfaces:

- **Web UI**: Flask + HTML/CSS/JavaScript
- **CLI tools**:
  - `yt_video_downloader.py`
  - `fb_video_downloader.py`

The web app delegates actual download execution to a **job manager** and **service layer**, then surfaces progress and results to the browser through polling.

---

## 3. High-Level Architecture

```text
Browser UI
  ├─ static/app.js
  ├─ static/styles.css
  └─ templates/index.html
       │
       ▼
Flask app (app.py)
  ├─ route handling
  ├─ request validation
  ├─ directory browsing endpoint
  └─ preview endpoint
       │
       ▼
Job orchestration (job_manager.py)
  ├─ in-memory job store
  ├─ background worker threads
  ├─ cancellation handling
  ├─ job serialization
  └─ progress/event propagation
       │
       ▼
Download services (download_services.py)
  ├─ direct media download service
  ├─ Facebook service wrapper
  ├─ YouTube service wrapper
  ├─ HTML media extraction helpers
  └─ file metadata / preview classification
       │
       ├─ fb_video_downloader.py
       ├─ yt_video_downloader.py
       └─ cli_utils.py
```

### Architectural style

The project follows a practical layered design:

- **Presentation layer**: HTML/CSS/JS and Flask HTTP routes
- **Application orchestration layer**: job manager
- **Service layer**: download services and file handling helpers
- **Source-specific execution layer**: YouTube and Facebook downloader modules
- **CLI support layer**: shared parsing and validation helpers

---

## 4. Repository Tree /F View

Below is the current effective project tree excluding `.venv` and `__pycache__`.

```text
videos-downloader/
+---mp4/
|   [sample/output .mp4 files]
+---static/
|   app.js
|   styles.css
+---templates/
|   index.html
+---watch/
|   index.html
.gitignore
app.fixed.py
app.py
cli_utils.py
download_services.py
fb_video_downloader.py
job_manager.py
README.md
requirements.txt
yt_video_downloader.py
```

### Notes on tree contents

- `app.py` is the active Flask application entrypoint.
- `app.fixed.py` is a clean fallback/restoration copy of the Flask app.
- `job_manager.py` contains the queue and background worker logic.
- `download_services.py` centralizes shared download logic.
- `yt_video_downloader.py` and `fb_video_downloader.py` work as both CLI tools and reusable modules.
- `static/` holds browser logic and styles.
- `templates/` holds Flask-rendered HTML.
- `mp4/` appears to contain downloaded/sample media files.
- `watch/index.html` appears to be an auxiliary file outside the main Flask template path.

---

## 5. Technology Stack

### Backend

- **Python 3.x**
- **Flask 3.x**
- **requests**
- **pytubefix**
- **threading** from Python standard library
- **tkinter** for native directory selection on Windows

### Frontend

- Vanilla **HTML**
- Vanilla **CSS**
- Vanilla **JavaScript**
- Browser Fetch API for server communication
- polling-based UI refresh

### Environment assumptions

- Runs locally on **Windows**
- Uses local filesystem access for saving downloads
- Exposes a local Flask server, typically at `http://127.0.0.1:5000/`
- Uses a local Python virtual environment (`.venv`) in command examples

### Declared dependencies

From `requirements.txt`:

```text
Flask>=3.0,<4.0
requests>=2.32,<3.0
pytubefix
```

---

## 6. Core Functional Requirements

The system currently implements the following required behaviors:

### 6.1 Download creation
- user submits a URL and output directory
- backend validates URL and output directory
- backend creates an in-memory job
- job starts on a daemon thread

### 6.2 Download modes
- direct media download
- owned media download
- YouTube single video download
- YouTube playlist download
- Facebook page/video resolution and download

### 6.3 Live progress updates
- frontend polls `/api/jobs`
- backend exposes job state
- UI renders:
  - overall progress
  - bytes transferred
  - events
  - per-item playlist progress for YouTube playlists

### 6.4 Cancellation
- user can cancel active jobs
- cancellation is cooperative
- YouTube playlist downloads can stop mid-run
- partially downloaded staged playlist items are cleaned up before landing in final output folder

### 6.5 Result handling
- completed jobs provide file path and metadata
- preview endpoint is exposed for previewable media
- UI can display image/video preview when supported

---

## 7. Module-by-Module Specification

## 7.1 `app.py`

### Purpose
`app.py` is the active Flask application entrypoint.

### Responsibilities
- initialize the Flask app
- instantiate the `JobManager`
- validate inbound request data at the HTTP boundary
- expose the API routes
- expose the UI route
- expose preview and directory browsing endpoints

### Key globals
- `app = Flask(__name__)`
- `job_manager = JobManager()`
- `BROWSE_DIALOG_LOCK`
- `UNSUPPORTED_PAGE_HOSTS`
- `VALID_DIRECT_URL_EXAMPLES`

### Important functions

#### `validate_download_url(download_url: str) -> None`
Validates that the input is an HTTP/HTTPS URL.

#### `validate_supported_source(download_url: str, mode: str) -> None`
Rejects unsupported page-style URLs for `direct` and `owned` modes.

Key rule:
- `direct` and `owned` are **not** page resolvers
- YouTube-style watch/share pages are intentionally blocked there

#### `browse_output_directory(initial_dir: str | None = None) -> str | None`
Uses `tkinter.filedialog.askdirectory()` to let the user choose a local save folder.

### HTTP endpoints

#### `GET /`
Renders `templates/index.html`.

#### `POST /api/download/<mode>`
Creates a job and starts background processing.

Accepted modes:
- `direct`
- `owned`
- `facebook`
- `youtube`

Expected payload:

```json
{
  "url": "https://...",
  "outputDirectory": "D:\\Downloads\\Videos"
}
```

Success response:

```json
{
  "jobId": "<uuid>",
  "job": { ...serialized job... }
}
```

#### `POST /api/browse-directory`
Opens native folder picker.

Request:

```json
{
  "currentDirectory": "D:\\Downloads"
}
```

Response:

```json
{
  "selected": true,
  "path": "D:\\Downloads\\ChosenFolder"
}
```

#### `GET /api/jobs`
Returns all jobs, newest first.

#### `GET /api/jobs/<job_id>`
Returns a single job.

#### `POST /api/jobs/<job_id>/cancel`
Requests cancellation for a running/queued job.

#### `GET /api/jobs/<job_id>/preview`
Returns downloadable media for preview if supported.

---

## 7.2 `job_manager.py`

### Purpose
Central job orchestration and state management.

### Design
This module owns the **in-memory queue model** and all background-thread worker execution.

### Job storage
- `_jobs: dict[str, DownloadJob]`
- `_jobs_lock = threading.Lock()`

No database is used.
State is process-local and resets when the Flask process restarts.

### Constants

#### `VALID_MODES`
```python
{"direct", "owned", "facebook", "youtube"}
```

#### `_CANCELLABLE_STATES`
```python
{"queued", "running", "cancelling"}
```

#### `_PROGRESS_UPDATE_KEYS`
Includes both general and playlist-specific progress fields:
- `progress`
- `bytes_downloaded`
- `total_bytes`
- `message`
- `current_item_index`
- `current_item_total`
- `current_item_title`
- `current_item_progress`
- `current_item_bytes_downloaded`
- `current_item_total_bytes`
- `completed_items`

### `DownloadJob` data model

#### Identity and input
- `id`
- `mode`
- `url`
- `output_dir`
- `created_at`

#### General state
- `status`
- `message`
- `progress`
- `bytes_downloaded`
- `total_bytes`
- `error`
- `completed_at`
- `cancel_requested`
- `events`

#### Result state
- `file_path`
- `file_name`
- `content_type`
- `file_type_label`
- `preview_ready`

#### Playlist-specific state
- `current_item_index`
- `current_item_total`
- `current_item_title`
- `current_item_progress`
- `current_item_bytes_downloaded`
- `current_item_total_bytes`
- `completed_items`

### Public methods

#### `create_job(mode, url, output_dir)`
- creates a `DownloadJob`
- stores it in memory
- starts worker thread

#### `list_jobs()`
Returns jobs sorted by newest creation timestamp.

#### `get_job(job_id)`
Returns a job or `None`.

#### `serialize_job(job)`
Adds computed fields such as:
- `preview_url`
- `can_cancel`

#### `cancel_job(job_id)`
Marks job as cancelling and sets `cancel_requested = True`.

### Worker execution

#### `_download_worker(job_id)`
Routes by mode:
- `facebook` → `download_facebook_job()`
- `youtube` → `download_youtube_job()`
- otherwise → `download_direct_media()`

### Cancellation behavior
The manager uses cooperative cancellation:
- worker checks `cancel_requested`
- progress and event callbacks also check cancellation
- cancelled jobs transition to `cancelled`

### Cleanup behavior
`_cleanup_cancelled_file()` removes partially completed file outputs if the tracked path exists and is a file.

### Important limitation
For YouTube playlists, final cleanup of partially staged current-item downloads is primarily handled in `yt_video_downloader.py`, not only in `job_manager.py`.

---

## 7.3 `download_services.py`

### Purpose
Shared service layer for common download behavior.

### Responsibilities
- direct media downloading
- HTML-page-to-media resolution
- file naming and extension handling
- media preview classification
- service wrappers for Facebook and YouTube module calls

### Core data type

#### `DownloadOutcome`
Represents a normalized service result:
- `message`
- `file_path`
- `file_name`
- `content_type`
- `file_type_label`
- `preview_ready`
- `bytes_downloaded`
- `total_bytes`

### Key helper functions

#### `classify_file_type(content_type, file_name)`
Maps result into labels such as:
- Image
- Video
- Audio
- PDF
- Playlist
- extension-derived fallback

#### `preview_supported(content_type, file_name)`
Determines whether preview should be exposed by `/api/jobs/<id>/preview`.

#### `sanitize_filename(file_name)`
Removes invalid Windows filename characters.

#### `extract_filename(download_url, response)`
Resolves a save filename from:
- `content-disposition`
- response URL path
- guessed MIME extension fallback

#### `unique_output_path(target_dir, file_name)`
Avoids collisions by creating:
- `file.ext`
- `file (1).ext`
- `file (2).ext`
- etc.

#### `extract_media_url_from_html(html_text, base_url)`
Attempts to resolve embedded direct video URLs from HTML via regex patterns.

#### `open_media_response(download_url, headers)`
Behavior:
1. request URL
2. if direct media, return response
3. if HTML page, search for embedded media URL
4. request resolved media URL
5. fail if still HTML

### Service functions

#### `download_direct_media(...)`
Downloads a direct file URL or resolvable embedded media URL.

#### `download_facebook_job(...)`
Wraps `fb_video_downloader.download_facebook_media(...)`.

#### `download_youtube_job(...)`
Wraps `yt_video_downloader.download_youtube_media(...)`.
- single file returns file metadata
- playlist returns folder-level outcome with `Playlist` type label

---

## 7.4 `yt_video_downloader.py`

### Purpose
YouTube downloader module and CLI.

### Library dependency
Uses `pytubefix`.

### Supported workflows
- single video
- playlist

### Important helpers

#### `is_playlist_url(source_url)`
Detects playlist URLs by path/query rules.

#### `select_stream(yt)`
Chooses:
1. progressive mp4 stream if available
2. otherwise first available stream

#### `sanitize_filename()` / `unique_output_path()`
Used for safe final naming.

#### `partial_download_root(output_dir)`
Returns `.yt-partial` staging root.

#### `cleanup_partial_directory(path)`
Deletes staged temp download directories after cancel/failure/success.

### Download strategy

#### Single item flow
`download_single_video(...)`:
1. validate input URL
2. initialize YouTube object with progress callback
3. stage download into `.yt-partial/<unique-folder>/`
4. on success move final file to destination directory
5. on cancel/failure remove temp directory

This prevents partially downloaded current playlist items from polluting final output.

### Progress reporting
The module emits both:
- overall job progress
- playlist item progress

Reported fields include:
- `progress`
- `current_item_index`
- `current_item_total`
- `current_item_title`
- `current_item_progress`
- `current_item_bytes_downloaded`
- `current_item_total_bytes`
- `completed_items`

### Playlist flow
`download_from_playlist(...)`:
- resolves playlist items
- loops over each item sequentially
- reports item start and finish
- supports cooperative cancellation between items and inside item downloads

### CLI behavior
Can be invoked directly:

```text
.\.venv\Scripts\python yt_video_downloader.py "<video-or-playlist-url>" -o "D:\Downloads\YouTube"
```

---

## 7.5 `fb_video_downloader.py`

### Purpose
Facebook downloader module and CLI.

### Strategy
Facebook pages do not always expose a direct video URL immediately, so the module:
1. fetches page HTML
2. searches known metadata/patterns
3. optionally follows canonical page URL
4. extracts real video source URL
5. downloads it via streamed request

### Request headers
Uses both:
- desktop browser headers
- mobile Safari-like headers

This improves success against pages that differ by user-agent.

### Important functions

#### `fetch_page(url)`
Attempts page retrieval with desktop/mobile headers.

#### `extract_canonical_url(page_html)`
Finds `og:url` canonical page target.

#### `extract_video_url_from_html(page_html)`
Uses several regex patterns for embedded video URL fields.

#### `get_video_url(url)`
Main resolution routine.

#### `download_video(video_url, output_dir, ...)`
Streams the resolved direct video URL to disk.

#### `download_facebook_media(source_url, output_dir, ...)`
Public wrapper for web app and CLI use.

### CLI behavior
Can be invoked directly:

```text
.\.venv\Scripts\python fb_video_downloader.py "<facebook-page-url>" -o "D:\Downloads\Facebook"
```

---

## 7.6 `cli_utils.py`

### Purpose
Shared CLI utilities for the downloader scripts.

### Constants
- `REQUEST_TIMEOUT = 30`
- `VALID_URL_SCHEMES = {"http", "https"}`

### Functions

#### `build_parser(description, url_help)`
Builds common argument parser.

#### `validate_url(url, label="URL")`
Ensures input is a valid HTTP/HTTPS URL.

#### `resolve_source_url(...)`
Uses CLI arg or interactive prompt.

#### `resolve_output_directory(...)`
Uses CLI arg or prompt, and creates folder if missing.

#### `exit_with_error(message)`
Prints error and exits with status code.

---

## 7.7 `templates/index.html`

### Purpose
Single-page HTML shell for the UI.

### Major UI sections
- hero area
- tab switcher
- one form/status card pair per mode
- queue section

### Tabs implemented
- Direct URL Downloader
- Owned Media Downloader
- YouTube Downloader
- Facebook Downloader

### Each tab includes
- URL field
- output directory field
- URL history helper section
- output directory history helper section
- action button
- status card

### Status card features
- status title and pill
- main progress bar
- bytes/progress text
- event log
- saved-result path
- preview area
- note area for validation guidance
- cancellation button
- playlist item progress section

---

## 7.8 `static/app.js`

### Purpose
Browser-side interaction layer.

### Core responsibilities
- initialize theme and UI events
- manage form submission
- call Flask endpoints
- poll queue state
- render queue cards
- render status cards
- render playlist item progress
- manage local history in `localStorage`

### Client-side state

```js
state = {
  jobs: [],
  latestJobByMode: new Map(),
  queueTimerId: null,
  history: {
    urls: [...],
    directories: [...]
  }
}
```

### Persistence
Stored local keys:
- `video-download-studio-theme`
- `video-download-studio-url-history`
- `video-download-studio-directory-history`

### Polling
- queue polling interval: `1200 ms`
- endpoint: `GET /api/jobs`

### Important flows

#### `handleSubmit(event)`
- gathers form data
- runs client-side URL validation
- posts to `/api/download/<mode>`
- updates tracked job ID
- refreshes queue/status views

#### `pollQueue()`
- fetches all jobs
- updates queue list
- updates per-mode status cards

#### `renderQueue(jobs)`
Renders queue cards including:
- mode badge
- file type badge
- preview
- message
- overall progress
- playlist item progress (if applicable)
- cancel button

#### `renderStatusCardsFromJobs(jobs)`
Updates each mode’s status card with latest matching job.

#### `buildItemProgress(job)`
Computes playlist item progress display object when job contains playlist state.

#### `renderItemProgress(statusCard, itemProgress)`
Displays dedicated playlist item progress section in the status card.

### Client-side validation behavior
The JS deliberately blocks wrong-mode URLs before sending them to the server.

Examples:
- YouTube links must go to the YouTube tab
- Facebook links must go to the Facebook tab
- YouTube watch/share pages are blocked in direct/owned modes

### UX features
- drag-and-drop history chips
- directory browse button
- validation notes with command hints
- copy command button
- dark/light theme toggle

---

## 7.9 `static/styles.css`

### Purpose
Application styling and responsive layout.

### Design approach
- CSS variables for theme system
- glassmorphism-like panels
- dark/light mode support
- mobile-responsive behavior

### Key UI patterns styled
- tab navigation
- forms
- helper sections
- queue cards
- result and preview blocks
- playlist item progress blocks
- status pills
- progress bars

### Responsive behavior
Includes media queries for:
- smaller desktop/tablet layouts
- mobile layout stacking

---

## 8. Runtime Data Model

## 8.1 Job status lifecycle

A job moves through these states:

```text
queued -> running -> completed
queued -> running -> failed
queued -> running -> cancelling -> cancelled
queued -> cancelling -> cancelled
```

### Notes
- `cancelling` is a transitional UI state
- actual stop occurs when worker or callback reaches cancellation check
- no persistence across app restarts

---

## 9. API Contract

## 9.1 Create download

### Endpoint
`POST /api/download/<mode>`

### Request body
```json
{
  "url": "https://...",
  "outputDirectory": "D:\\Downloads\\Videos"
}
```

### Success
```json
{
  "jobId": "abc123",
  "job": {
    "id": "abc123",
    "mode": "youtube",
    "status": "queued",
    "message": "Waiting to start download...",
    "can_cancel": true
  }
}
```

### Failure examples
- invalid mode → `404`
- invalid URL → `400`
- invalid output directory → `400`

## 9.2 List jobs

### Endpoint
`GET /api/jobs`

### Response
Array of serialized jobs, newest first.

Serialized jobs include computed fields:
- `preview_url`
- `can_cancel`

## 9.3 Get single job

### Endpoint
`GET /api/jobs/<job_id>`

## 9.4 Cancel job

### Endpoint
`POST /api/jobs/<job_id>/cancel`

### Behavior
- if job already terminal: `400`
- if job missing: `404`
- otherwise sets `cancel_requested = true`

## 9.5 Browse directory

### Endpoint
`POST /api/browse-directory`

## 9.6 Preview asset

### Endpoint
`GET /api/jobs/<job_id>/preview`

Returns binary file stream when preview is supported.

---

## 10. Download Flow Specifications

## 10.1 Direct / Owned download flow

```text
UI form submit
  -> Flask validates URL + mode rules + folder
  -> JobManager creates job
  -> worker thread calls download_direct_media()
  -> direct or HTML-embedded media URL resolved
  -> file written to target folder
  -> job marked completed/failed/cancelled
  -> UI polling reflects state
```

## 10.2 YouTube single video flow

```text
UI submit or CLI invoke
  -> validate URL
  -> create YouTube object
  -> choose stream
  -> stage download into .yt-partial/<temp>/
  -> move to final output path on success
  -> emit progress callbacks
  -> complete job
```

## 10.3 YouTube playlist flow

```text
UI submit or CLI invoke
  -> detect playlist
  -> enumerate video URLs
  -> loop item by item
  -> each item downloaded through staged temp folder
  -> on cancellation: current temp item removed
  -> per-item progress sent to job manager/UI
  -> final job reports playlist-level completion
```

## 10.4 Facebook flow

```text
UI submit or CLI invoke
  -> validate Facebook URL
  -> fetch page with desktop/mobile headers
  -> locate embedded/canonical video URL
  -> download resolved file as stream
  -> update progress
  -> complete job
```

---

## 11. Error Handling Specification

### Backend validation errors
- invalid HTTP scheme / malformed URL
- unsupported page URLs in direct/owned modes
- invalid or empty output directory

### Downloader errors
- no direct media found in HTML page
- no downloadable YouTube stream found
- no Facebook video source found
- network timeout / connection failure / redirect issues
- cancellation interruptions

### User-facing patterns
- route handlers return structured JSON errors
- job failures populate `job.error`
- UI shows platform-specific error messages

---

## 12. Filesystem Behavior

### Output directory handling
- output directories are created automatically if missing
- all user save paths are local filesystem paths

### Collision handling
Direct service layer and YouTube finalization both avoid filename collisions.

### Temporary files
For YouTube staged downloads:
- temporary files are stored under:
  - `<output_dir>/.yt-partial/`
- temp subfolder is deleted after:
  - success
  - cancellation
  - failure

### Preview behavior
Preview is enabled only when file type is recognized as previewable.

---

## 13. Concurrency Model

### Background execution
- each job starts in a `threading.Thread(..., daemon=True)`
- job list is synchronized with a lock

### Important implication
This is suitable for **local desktop/single-user usage**, not high-scale multi-user production.

### Non-goals of current implementation
- no distributed queue
- no persistence layer
- no resume-on-restart
- no multi-process coordination

---

## 14. Security and Safety Notes

### Present safeguards
- direct-mode URL restrictions prevent using wrong workflows
- save path validation ensures directories are explicit and local
- preview route checks file existence and type
- file names are sanitized

### Current limitations
- no authentication
- no authorization
- no CSRF protection for local-only use model
- in-memory jobs are exposed to any local client with access to the app
- Facebook/HTML extraction is regex-driven and may be brittle against markup changes

---

## 15. Operational Assumptions

### Intended deployment style
- local machine
- developer workstation
- Windows desktop environment

### Start command
Typical local launch:

```text
.\.venv\Scripts\python app.py
```

### CLI usage
YouTube:

```text
.\.venv\Scripts\python yt_video_downloader.py "<video-or-playlist-url>" -o "D:\Downloads\YouTube"
```

Facebook:

```text
.\.venv\Scripts\python fb_video_downloader.py "<facebook-page-url>" -o "D:\Downloads\Facebook"
```

---

## 16. Current Strengths

- clean separation between routes, job orchestration, and source-specific downloading
- direct and platform-specific workflows are clearly split
- cooperative cancellation is implemented
- YouTube playlist item cleanup is safer due to temp staging
- UI gives both overall and per-item progress
- CLI modules remain reusable from web services

---

## 17. Current Technical Limitations

- no persistent job storage
- queue disappears on process restart
- polling-based UI instead of push/websocket updates
- Facebook extraction depends on page HTML patterns
- no retry policy abstraction
- no test suite visible in current repository tree
- `app.fixed.py` exists as a backup artifact and may need cleanup or formal retention policy
- root `mp4/` appears to mix runtime/output content with source repository structure

---

## 18. Recommended Future Improvements

### Architecture
- add persistence for job state (SQLite/PostgreSQL)
- isolate downloader adapters behind a formal interface
- move config constants into a config module

### Observability
- structured logging
- explicit retry statistics
- download duration metrics

### UI/UX
- WebSocket or SSE updates instead of polling
- better queue filtering/history
- richer per-item playlist event timelines

### Reliability
- explicit retry/backoff for transient network errors
- optional resume support for interrupted downloads
- cleanup policy for stale `.yt-partial` directories on app startup

### Security
- optional local auth if exposed beyond single-user desktop environment
- stricter path policies if distributed to other users

---

## 19. Summary

`videos-downloader` is a local-first Flask media-downloading application with an integrated browser UI and reusable CLI download modules. Its architecture is centered around a clean flow:

- `app.py` handles HTTP and rendering
- `job_manager.py` handles queue state and background work
- `download_services.py` handles shared media download logic
- `yt_video_downloader.py` and `fb_video_downloader.py` implement platform-specific behavior
- `static/` and `templates/` implement the user experience

The project is currently well-suited for local usage, supports direct media, YouTube, and Facebook flows, and includes safer cancellation handling plus richer playlist progress reporting.

---

## 20. Appendix: Key Active Files

### Application entry
- `app.py`

### Queue and orchestration
- `job_manager.py`

### Shared services
- `download_services.py`
- `cli_utils.py`

### Source-specific downloaders
- `yt_video_downloader.py`
- `fb_video_downloader.py`

### Frontend
- `templates/index.html`
- `static/app.js`
- `static/styles.css`

### Support / docs
- `requirements.txt`
- `README.md`
- `app.fixed.py`

---

End of document.
