const STORAGE_KEYS = {
    theme: 'video-download-studio-theme',
    urls: 'video-download-studio-url-history',
    directories: 'video-download-studio-directory-history',
};

const MAX_HISTORY_ITEMS = 8;
const QUEUE_POLL_INTERVAL = 1200;
const UNSUPPORTED_PAGE_HOSTS = new Set([
    'youtube.com',
    'www.youtube.com',
    'm.youtube.com',
    'youtu.be',
]);
const VALID_DIRECT_URL_EXAMPLES = [
    'https://cdn.example.com/videos/trailer.mp4',
    'https://media.example.org/clips/highlight.webm',
    'https://assets.example.net/exports/event-reel.mov',
];
const FACEBOOK_HOSTS = new Set([
    'facebook.com',
    'www.facebook.com',
    'm.facebook.com',
    'fb.watch',
]);

const tabButtons = document.querySelectorAll('[data-tab-target]');
const tabPanels = document.querySelectorAll('.tab-panel');
const forms = document.querySelectorAll('.download-form');
const queueList = document.querySelector('[data-queue-list]');
const queueCount = document.querySelector('[data-queue-count]');
const themeToggle = document.querySelector('.theme-toggle');

const state = {
    jobs: [],
    latestJobByMode: new Map(),
    queueTimerId: null,
    history: {
        urls: loadStoredArray(STORAGE_KEYS.urls),
        directories: loadStoredArray(STORAGE_KEYS.directories),
    },
};

initialize();

function initialize() {
    initializeTheme();

    for (const button of tabButtons) {
        button.addEventListener('click', () => switchTab(button.dataset.tabTarget));
    }

    for (const form of forms) {
        setupFormInteractions(form);
    }

    document.addEventListener('click', handleGlobalClick);
    renderHistoryAcrossForms();
    void pollQueue();
    state.queueTimerId = window.setInterval(() => {
        void pollQueue();
    }, QUEUE_POLL_INTERVAL);
}

function initializeTheme() {
    const storedTheme = localStorage.getItem(STORAGE_KEYS.theme);
    const initialTheme = storedTheme || 'dark';
    applyTheme(initialTheme);

    themeToggle?.addEventListener('click', () => {
        const nextTheme = document.documentElement.dataset.theme === 'light' ? 'dark' : 'light';
        applyTheme(nextTheme);
        localStorage.setItem(STORAGE_KEYS.theme, nextTheme);
    });
}

function applyTheme(theme) {
    document.documentElement.dataset.theme = theme;
    if (!themeToggle) {
        return;
    }

    const icon = themeToggle.querySelector('.theme-toggle__icon');
    const label = themeToggle.querySelector('.theme-toggle__label');
    const isLight = theme === 'light';

    if (icon) {
        icon.textContent = isLight ? '☀️' : '🌙';
    }
    if (label) {
        label.textContent = isLight ? 'Light mode' : 'Dark mode';
    }
}

function setupFormInteractions(form) {
    form.addEventListener('submit', handleSubmit);

    const urlInput = form.querySelector('input[name="url"]');
    const directoryInput = form.querySelector('input[name="outputDirectory"]');
    const urlDropzone = form.parentElement.querySelector('[data-dropzone="url"]');

    attachDropTarget(urlInput, 'url');
    attachDropTarget(urlDropzone, 'url', urlInput);
    attachInputPersistence(urlInput, 'urls');
    attachInputPersistence(directoryInput, 'directories');
}

function attachDropTarget(element, type, fallbackInput = null) {
    if (!element) {
        return;
    }

    const targetInput = fallbackInput || element;

    element.addEventListener('dragover', (event) => {
        event.preventDefault();
        element.classList.add('is-dragover');
    });

    element.addEventListener('dragleave', () => {
        element.classList.remove('is-dragover');
    });

    element.addEventListener('drop', (event) => {
        event.preventDefault();
        element.classList.remove('is-dragover');

        const draggedType = event.dataTransfer?.getData('text/history-type');
        const value = event.dataTransfer?.getData('text/plain');
        if (draggedType === type && value && targetInput instanceof HTMLInputElement) {
            targetInput.value = value;
            targetInput.focus();
        }
    });
}

function attachInputPersistence(input, historyKey) {
    if (!input) {
        return;
    }

    input.addEventListener('change', () => {
        const value = input.value.trim();
        if (value) {
            saveHistoryItem(historyKey, value);
        }
    });
}

function handleGlobalClick(event) {
    const copyCommandButton = event.target.closest('[data-copy-note-command]');
    if (copyCommandButton) {
        void copyNoteCommand(copyCommandButton);
        return;
    }

    const browseButton = event.target.closest('[data-browse-directory]');
    if (browseButton) {
        void browseForDirectory(browseButton);
        return;
    }

    const historyChip = event.target.closest('[data-history-value]');
    if (historyChip) {
        const form = historyChip.closest('.tab-panel')?.querySelector('.download-form');
        const targetName = historyChip.dataset.target;
        const input = form?.querySelector(`input[name="${targetName}"]`);
        if (input) {
            input.value = historyChip.dataset.historyValue || '';
            input.focus();
        }
        return;
    }

    const clearButton = event.target.closest('[data-clear-history]');
    if (clearButton) {
        const type = clearButton.dataset.clearHistory;
        if (type === 'url') {
            state.history.urls = [];
            localStorage.removeItem(STORAGE_KEYS.urls);
        }
        if (type === 'directory') {
            state.history.directories = [];
            localStorage.removeItem(STORAGE_KEYS.directories);
        }
        renderHistoryAcrossForms();
        return;
    }

    const cancelButton = event.target.closest('[data-cancel-job-id]');
    if (cancelButton) {
        void cancelJob(cancelButton.dataset.cancelJobId, cancelButton);
    }
}

async function browseForDirectory(button) {
    const form = button.closest('.download-form');
    const directoryInput = form?.querySelector('input[name="outputDirectory"]');
    if (!(directoryInput instanceof HTMLInputElement)) {
        return;
    }

    const originalLabel = button.textContent;
    button.disabled = true;
    button.textContent = 'Opening...';

    try {
        const response = await fetch('/api/browse-directory', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify({
                currentDirectory: directoryInput.value.trim(),
            }),
        });

        const data = await response.json();
        if (!response.ok) {
            throw new Error(data.error || 'Could not open the directory picker.');
        }

        if (data.selected && data.path) {
            directoryInput.value = data.path;
            directoryInput.focus();
            saveHistoryItem('directories', data.path);
        }
    } catch (error) {
        window.alert(error.message || 'Could not open the directory picker.');
    } finally {
        button.disabled = false;
        button.textContent = originalLabel;
    }
}

function switchTab(target) {
    for (const button of tabButtons) {
        const isActive = button.dataset.tabTarget === target;
        button.classList.toggle('is-active', isActive);
        button.setAttribute('aria-selected', String(isActive));
    }

    for (const panel of tabPanels) {
        panel.classList.toggle('is-active', panel.id === `panel-${target}`);
    }
}

async function handleSubmit(event) {
    event.preventDefault();

    const form = event.currentTarget;
    const mode = form.dataset.mode;
    const formData = new FormData(form);
    const payload = {
        url: String(formData.get('url') || '').trim(),
        outputDirectory: String(formData.get('outputDirectory') || '').trim(),
    };

    const submitButton = form.querySelector('button[type="submit"]');
    const statusCard = document.querySelector(`[data-status-for="${mode}"]`);

    resetStatusCard(statusCard);

    const validationError = validateClientDownloadRequest(payload.url, mode);
    if (validationError) {
        updateStatusCard(statusCard, {
            title: validationError.title,
            message: validationError.message,
            pillText: 'Blocked',
            pillClass: 'is-failed',
            progressText: '0%',
            bytesText: 'No request sent',
            indeterminate: false,
            progressValue: 0,
            events: ['Blocked before any download request was sent.'],
            allowCancel: false,
            cancelJobId: '',
            resultPath: '',
            showResult: false,
            previewUrl: '',
            previewKind: '',
            note: buildValidationNote(validationError.note, payload, mode),
        });
        submitButton.disabled = false;
        return;
    }

    updateStatusCard(statusCard, {
        title: 'Submitting download request...',
        message: 'Your download job is being created.',
        pillText: 'Starting',
        pillClass: 'is-running',
        progressText: '0%',
        bytesText: 'Waiting for server response',
        indeterminate: true,
        progressValue: 0,
        events: ['Creating download job...'],
        allowCancel: false,
        cancelJobId: '',
        resultPath: '',
        showResult: false,
        previewUrl: '',
        previewKind: '',
        note: null,
    });

    submitButton.disabled = true;

    try {
        const response = await fetch(`/api/download/${mode}`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify(payload),
        });

        const data = await response.json();
        if (!response.ok) {
            throw new Error(data.error || 'Failed to create the download job.');
        }

        saveHistoryItem('urls', payload.url);
        saveHistoryItem('directories', payload.outputDirectory);
        state.latestJobByMode.set(mode, data.jobId);
        submitButton.disabled = false;
        await pollQueue();
    } catch (error) {
        updateStatusCard(statusCard, {
            title: 'Could not start download',
            message: error.message,
            pillText: 'Failed',
            pillClass: 'is-failed',
            progressText: '0%',
            bytesText: 'No data transferred',
            indeterminate: false,
            progressValue: 0,
            events: [error.message],
            allowCancel: false,
            cancelJobId: '',
            resultPath: '',
            showResult: false,
            previewUrl: '',
            previewKind: '',
            note: null,
        });
        submitButton.disabled = false;
    }
}

function validateClientDownloadRequest(rawUrl, mode) {
    let parsedUrl;

    try {
        parsedUrl = new URL(rawUrl);
    } catch {
        return {
            title: 'Enter a valid link',
            message: 'Please paste a full HTTP or HTTPS URL to continue.',
            note: null,
        };
    }

    if (!['http:', 'https:'].includes(parsedUrl.protocol)) {
        return {
            title: 'Enter a valid link',
            message: 'Please paste a full HTTP or HTTPS URL to continue.',
            note: null,
        };
    }

    const host = parsedUrl.hostname.toLowerCase();
    const normalizedPath = parsedUrl.pathname.toLowerCase().replace(/\/+$/, '');

    if (mode === 'youtube' && !UNSUPPORTED_PAGE_HOSTS.has(host)) {
        return {
            title: 'Use a YouTube link in this tab',
            message: 'This downloader tab expects a YouTube video or playlist URL.',
            note: {
                title: 'Paste a YouTube watch or playlist URL',
                body: 'Use a standard YouTube video link or playlist link here so the dedicated YouTube workflow can process it.',
                contextFields: [
                    { label: 'Pasted URL', key: 'url' },
                    { label: 'Output directory', key: 'outputDirectory' },
                ],
                examples: [
                    'https://www.youtube.com/watch?v=dQw4w9WgXcQ',
                    'https://www.youtube.com/playlist?list=PL1234567890ABCDEF',
                ],
            },
        };
    }

    if (mode === 'facebook' && !FACEBOOK_HOSTS.has(host)) {
        return {
            title: 'Use a Facebook link in this tab',
            message: 'This downloader tab expects a Facebook reel, post, or video URL.',
            note: {
                title: 'Paste a Facebook video page URL',
                body: 'Use the dedicated Facebook tab for Facebook links so the page resolver can extract the real video source before downloading.',
                contextFields: [
                    { label: 'Pasted URL', key: 'url' },
                    { label: 'Output directory', key: 'outputDirectory' },
                ],
                examples: [
                    'https://www.facebook.com/watch/?v=1234567890',
                    'https://www.facebook.com/reel/1234567890',
                ],
            },
        };
    }

    if ((mode === 'direct' || mode === 'owned') && UNSUPPORTED_PAGE_HOSTS.has(host)) {
        return {
            title: 'This page only accepts direct media file links',
            message: 'Your pasted link is a page URL, so this direct-file form stopped before sending any download request.',
            note: {
                title: 'Use the local script workflow instead',
                body: 'Your local yt_video_downloader.py script is the separate playlist/video workflow. This web page stays focused on direct .mp4, .webm, or .mov links and files you host yourself.',
                contextFields: [
                    { label: 'Pasted URL', key: 'url' },
                    { label: 'Output directory', key: 'outputDirectory' },
                    { label: 'Local workflow', value: 'yt_video_downloader.py (run manually in your local terminal)' },
                ],
                examples: VALID_DIRECT_URL_EXAMPLES,
            },
        };
    }

    if ((mode === 'direct' || mode === 'owned') && ['/watch', '/playlist', '/shorts'].includes(normalizedPath)) {
        return {
            title: 'This link looks like a web page',
            message: 'Paste a direct media file URL here instead of a page URL.',
            note: {
                title: 'Supported links are direct file URLs',
                body: 'Look for a direct file ending in .mp4, .webm, or .mov rather than a watch or landing page.',
                contextFields: [
                    { label: 'Pasted URL', key: 'url' },
                    { label: 'Output directory', key: 'outputDirectory' },
                ],
                examples: VALID_DIRECT_URL_EXAMPLES,
            },
        };
    }

    return null;
}

async function pollQueue() {
    const response = await fetch('/api/jobs');
    const jobs = await response.json();

    if (!response.ok) {
        throw new Error('Unable to fetch queue data.');
    }

    state.jobs = jobs;
    renderQueue(jobs);
    renderStatusCardsFromJobs(jobs);
}

function renderQueue(jobs) {
    queueCount.textContent = `${jobs.length} job${jobs.length === 1 ? '' : 's'}`;

    if (!jobs.length) {
        queueList.innerHTML = `
            <article class="queue-empty">
                <h3>No downloads yet</h3>
                <p>Your queue will appear here once you start a job.</p>
            </article>
        `;
        return;
    }

    queueList.innerHTML = jobs.map((job) => {
        const statusClass = pillClassFromStatus(job.status);
        const progressValue = Number.isFinite(job.progress) ? Math.max(0, Math.min(job.progress, 100)) : 0;
        const previewMarkup = renderQueuePreview(job);
        const cancelButton = job.can_cancel
            ? `<button class="secondary-button" type="button" data-cancel-job-id="${job.id}">Cancel</button>`
            : '';
        const itemProgressMarkup = renderQueueItemProgress(job);

        return `
            <article class="queue-item">
                <div class="queue-item__preview ${previewMarkup ? '' : 'is-empty'}">
                    ${previewMarkup || '<span>No preview</span>'}
                </div>
                <div class="queue-item__content">
                    <div class="queue-item__header">
                        <div>
                            <div class="queue-item__badges">
                                <span class="queue-badge queue-badge--mode">${capitalize(job.mode)}</span>
                                <span class="queue-badge queue-badge--type">${escapeHtml(job.file_type_label || 'File')}</span>
                            </div>
                            <h3 title="${escapeAttribute(job.file_name || job.url)}">${escapeHtml(job.file_name || job.url)}</h3>
                        </div>
                        <span class="status-pill ${statusClass}">${pillTextFromStatus(job.status)}</span>
                    </div>
                    <p class="queue-item__message">${escapeHtml(job.error || job.message || '')}</p>
                    ${itemProgressMarkup}
                    <div class="progress-track queue-progress" aria-hidden="true">
                        <div class="progress-fill ${job.status === 'running' && !job.total_bytes ? 'is-indeterminate' : ''}" style="width:${job.status === 'running' && !job.total_bytes ? '' : progressValue + '%'}"></div>
                    </div>
                    <div class="queue-item__meta">
                        <span>${formatBytesText(job.bytes_downloaded, job.total_bytes)}</span>
                        <span>${job.status === 'completed' ? '100%' : job.total_bytes ? Math.round(progressValue) + '%' : job.status === 'cancelled' ? '0%' : 'Syncing...'}</span>
                    </div>
                    <div class="queue-item__footer">
                        <code>${escapeHtml(job.output_dir)}</code>
                        ${cancelButton}
                    </div>
                </div>
            </article>
        `;
    }).join('');
}

function renderQueueItemProgress(job) {
    const itemProgress = buildItemProgress(job);
    if (!itemProgress) {
        return '';
    }

    const fillClass = itemProgress.indeterminate ? 'progress-fill is-indeterminate' : 'progress-fill';
    const widthStyle = itemProgress.indeterminate ? '' : `width:${Math.max(0, Math.min(itemProgress.progressValue || 0, 100))}%`;

    return `
        <section class="queue-item__item-progress">
            <div class="item-progress__header">
                <span class="result-label">Playlist item progress</span>
                <strong class="queue-item__item-headline">${escapeHtml(itemProgress.headline)}</strong>
            </div>
            <p class="queue-item__item-title">${escapeHtml(itemProgress.title)}</p>
            <div class="progress-track" aria-hidden="true">
                <div class="${fillClass}" style="${widthStyle}"></div>
            </div>
            <div class="queue-item__meta queue-item__item-meta">
                <span>${escapeHtml(itemProgress.ratioText)}</span>
                <span>${escapeHtml(itemProgress.bytesText)}</span>
            </div>
        </section>
    `;
}

function renderQueuePreview(job) {
    if (!job.preview_url) {
        return '';
    }

    const contentType = (job.content_type || '').toLowerCase();
    if (contentType.startsWith('image/')) {
        return `<img src="${job.preview_url}" alt="Preview of ${escapeAttribute(job.file_name || 'downloaded image')}">`;
    }

    if (contentType.startsWith('video/')) {
        return `<video src="${job.preview_url}" muted playsinline preload="metadata"></video>`;
    }

    return '';
}

function renderStatusCardsFromJobs(jobs) {
    for (const form of forms) {
        const mode = form.dataset.mode;
        const submitButton = form.querySelector('button[type="submit"]');
        const statusCard = document.querySelector(`[data-status-for="${mode}"]`);
        const trackedJobId = state.latestJobByMode.get(mode);
        const activeJob = jobs.find((job) => job.id === trackedJobId) || jobs.find((job) => job.mode === mode);

        if (!activeJob) {
            submitButton.disabled = false;
            continue;
        }

        submitButton.disabled = Boolean(activeJob.can_cancel);

        const hasKnownSize = Number.isFinite(activeJob.total_bytes) && activeJob.total_bytes > 0;
        const progressValue = activeJob.status === 'completed'
            ? 100
            : hasKnownSize
                ? Number(activeJob.progress || 0)
                : 0;

        updateStatusCard(statusCard, {
            title: statusTitleFromJob(activeJob),
            message: formatJobMessage(activeJob),
            pillText: pillTextFromStatus(activeJob.status),
            pillClass: pillClassFromStatus(activeJob.status),
            progressText: activeJob.status === 'completed'
                ? '100%'
                : hasKnownSize
                    ? `${Math.round(progressValue)}%`
                    : activeJob.status === 'cancelled'
                        ? '0%'
                        : 'Syncing...',
            bytesText: formatBytesText(activeJob.bytes_downloaded, activeJob.total_bytes),
            progressValue,
            indeterminate: !hasKnownSize && ['running', 'cancelling'].includes(activeJob.status),
            events: activeJob.events || [],
            resultPath: activeJob.file_path || '',
            showResult: Boolean(activeJob.file_path && activeJob.status === 'completed'),
            allowCancel: Boolean(activeJob.can_cancel),
            cancelJobId: activeJob.id,
            previewUrl: activeJob.preview_url || '',
            previewKind: previewKindFromJob(activeJob),
            itemProgress: buildItemProgress(activeJob),
        });
    }
}

async function cancelJob(jobId, button) {
    if (!jobId) {
        return;
    }

    button.disabled = true;

    try {
        const response = await fetch(`/api/jobs/${jobId}/cancel`, {
            method: 'POST',
        });
        const data = await response.json();
        if (!response.ok) {
            throw new Error(data.error || 'Could not cancel the job.');
        }
        await pollQueue();
    } catch (error) {
        console.error(error);
        button.disabled = false;
    }
}

function renderHistoryAcrossForms() {
    for (const form of forms) {
        renderUrlHistoryChips(form, state.history.urls);
        renderDirectoryChips(form, state.history.directories);
    }
}

function renderUrlHistoryChips(form, values) {
    const container = form.parentElement.querySelector('[data-history-chips="url"]');
    if (!container) {
        return;
    }

    if (!values.length) {
        container.innerHTML = '<span class="helper-empty">No recent URLs yet.</span>';
        return;
    }

    container.innerHTML = '';
    for (const value of values) {
        const chip = document.createElement('button');
        chip.type = 'button';
        chip.className = 'history-chip';
        chip.draggable = true;
        chip.dataset.historyValue = value;
        chip.dataset.target = 'url';
        chip.title = value;
        chip.textContent = value;
        chip.addEventListener('dragstart', (event) => {
            event.dataTransfer?.setData('text/plain', value);
            event.dataTransfer?.setData('text/history-type', 'url');
        });
        container.appendChild(chip);
    }
}

function renderDirectoryChips(form, values) {
    const container = form.parentElement.querySelector('[data-directory-chips]');
    if (!container) {
        return;
    }

    if (!values.length) {
        container.innerHTML = '<span class="helper-empty">No recent directories yet.</span>';
        return;
    }

    container.innerHTML = values.map((value) => `
        <button class="directory-chip" type="button" data-history-value="${escapeAttribute(value)}" data-target="outputDirectory" title="${escapeAttribute(value)}">
            ${escapeHtml(value)}
        </button>
    `).join('');
}

function saveHistoryItem(kind, value) {
    const trimmed = value.trim();
    if (!trimmed) {
        return;
    }

    const historyKey = kind === 'urls' ? 'urls' : 'directories';
    const storageKey = historyKey === 'urls' ? STORAGE_KEYS.urls : STORAGE_KEYS.directories;
    const nextValues = state.history[historyKey].filter((item) => item !== trimmed);
    nextValues.unshift(trimmed);
    state.history[historyKey] = nextValues.slice(0, MAX_HISTORY_ITEMS);
    localStorage.setItem(storageKey, JSON.stringify(state.history[historyKey]));
    renderHistoryAcrossForms();
}

function loadStoredArray(storageKey) {
    try {
        const raw = localStorage.getItem(storageKey);
        const parsed = raw ? JSON.parse(raw) : [];
        return Array.isArray(parsed) ? parsed.filter((item) => typeof item === 'string') : [];
    } catch {
        return [];
    }
}

function statusTitleFromJob(job) {
    const label = platformLabel(job.mode);

    switch (job.status) {
        case 'completed':
            return `${label} download complete`;
        case 'failed':
            return `${label} download failed`;
        case 'cancelled':
            return `${label} download cancelled`;
        case 'cancelling':
            return `Cancelling ${label.toLowerCase()} download`;
        case 'running':
            return `${label} download in progress`;
        default:
            return `Preparing ${label.toLowerCase()} download`;
    }
}

function formatJobMessage(job) {
    if (job.error) {
        return `${platformLabel(job.mode)}: ${job.error}`;
    }

    if (job.message) {
        return job.message;
    }

    switch (job.status) {
        case 'completed':
            return `${platformLabel(job.mode)} download finished successfully.`;
        case 'failed':
            return `${platformLabel(job.mode)} download failed before the file could be saved.`;
        case 'cancelled':
            return `${platformLabel(job.mode)} download was cancelled before completion.`;
        case 'cancelling':
            return `Stopping the ${platformLabel(job.mode).toLowerCase()} download after the current step.`;
        case 'running':
            return `${platformLabel(job.mode)} download is currently running.`;
        default:
            return `${platformLabel(job.mode)} download is queued.`;
    }
}

function platformLabel(mode) {
    switch (mode) {
        case 'youtube':
            return 'YouTube';
        case 'facebook':
            return 'Facebook';
        case 'owned':
            return 'Owned media';
        default:
            return 'Direct media';
    }
}

function pillTextFromStatus(status) {
    switch (status) {
        case 'completed':
            return 'Completed';
        case 'failed':
            return 'Failed';
        case 'cancelled':
            return 'Cancelled';
        case 'cancelling':
            return 'Cancelling';
        case 'running':
            return 'Running';
        default:
            return 'Queued';
    }
}

function pillClassFromStatus(status) {
    switch (status) {
        case 'completed':
            return 'is-completed';
        case 'failed':
        case 'cancelled':
            return 'is-failed';
        case 'running':
        case 'cancelling':
            return 'is-running';
        default:
            return 'is-idle';
    }
}

function formatBytesText(downloaded, total) {
    const downloadedLabel = humanizeBytes(Number(downloaded || 0));
    if (Number.isFinite(total) && total > 0) {
        return `${downloadedLabel} of ${humanizeBytes(total)}`;
    }
    return downloaded > 0 ? `${downloadedLabel} transferred` : 'Transfer size unavailable';
}

function humanizeBytes(bytes) {
    const value = Number(bytes || 0);
    if (value <= 0) {
        return '0 B';
    }

    const units = ['B', 'KB', 'MB', 'GB', 'TB'];
    let size = value;
    let unitIndex = 0;

    while (size >= 1024 && unitIndex < units.length - 1) {
        size /= 1024;
        unitIndex += 1;
    }

    return `${size.toFixed(size >= 10 || unitIndex === 0 ? 0 : 1)} ${units[unitIndex]}`;
}

function previewKindFromJob(job) {
    const contentType = (job.content_type || '').toLowerCase();
    if (contentType.startsWith('image/')) {
        return 'image';
    }
    if (contentType.startsWith('video/')) {
        return 'video';
    }
    return '';
}

function resetStatusCard(statusCard) {
    statusCard.querySelector('.result-box').hidden = true;
    statusCard.querySelector('.result-path').textContent = '';
    renderStatusNote(statusCard, null);
    hidePreview(statusCard);
}

function updateStatusCard(statusCard, options) {
    statusCard.querySelector('.status-topline h3').textContent = options.title;
    statusCard.querySelector('.status-message').textContent = options.message;

    const pill = statusCard.querySelector('.status-pill');
    pill.textContent = options.pillText;
    pill.className = `status-pill ${options.pillClass}`;

    statusCard.querySelector('.progress-text').textContent = options.progressText;
    statusCard.querySelector('.bytes-text').textContent = options.bytesText;

    const progressFill = statusCard.querySelector('.progress-fill');
    progressFill.classList.toggle('is-indeterminate', Boolean(options.indeterminate));
    progressFill.style.width = options.indeterminate ? '' : `${Math.max(0, Math.min(options.progressValue || 0, 100))}%`;

    const cancelButton = statusCard.querySelector('[data-cancel-job]');
    cancelButton.hidden = !options.allowCancel;
    cancelButton.disabled = false;
    cancelButton.dataset.cancelJobId = options.cancelJobId || '';

    const eventLog = statusCard.querySelector('.event-log');
    eventLog.innerHTML = '';
    for (const entry of options.events || []) {
        const item = document.createElement('li');
        item.textContent = entry;
        eventLog.appendChild(item);
    }

    const resultBox = statusCard.querySelector('.result-box');
    const resultPath = statusCard.querySelector('.result-path');
    if (options.showResult && options.resultPath) {
        resultPath.textContent = options.resultPath;
        resultBox.hidden = false;
    } else {
        resultPath.textContent = '';
        resultBox.hidden = true;
    }

    renderStatusNote(statusCard, options.note || null);
    renderPreview(statusCard, options.previewUrl, options.previewKind);
    renderItemProgress(statusCard, options.itemProgress || null);
}

function buildItemProgress(job) {
    const itemTotal = Number(job.current_item_total || 0);
    const itemIndex = Number(job.current_item_index || 0);

    if (!Number.isFinite(itemTotal) || itemTotal <= 1 || !Number.isFinite(itemIndex) || itemIndex <= 0) {
        return null;
    }

    const itemProgressValue = Number(job.current_item_progress || 0);
    const hasKnownBytes = Number.isFinite(job.current_item_total_bytes) && job.current_item_total_bytes > 0;
    const completedItems = Number(job.completed_items || 0);
    const ratioText = hasKnownBytes
        ? `${Math.round(itemProgressValue)}%`
        : ['running', 'cancelling'].includes(job.status)
            ? 'Syncing...'
            : job.status === 'completed'
                ? '100%'
                : '0%';

    return {
        headline: `Item ${itemIndex} of ${itemTotal} · ${completedItems} completed`,
        title: job.current_item_title || 'Resolving playlist item…',
        progressValue: Number.isFinite(itemProgressValue) ? itemProgressValue : 0,
        indeterminate: !hasKnownBytes && ['running', 'cancelling'].includes(job.status),
        ratioText,
        bytesText: formatBytesText(job.current_item_bytes_downloaded, job.current_item_total_bytes),
    };
}

function renderItemProgress(statusCard, itemProgress) {
    const card = statusCard.querySelector('.item-progress');
    const headline = statusCard.querySelector('.item-progress__headline');
    const title = statusCard.querySelector('.item-progress__title');
    const fill = statusCard.querySelector('.item-progress__fill');
    const ratio = statusCard.querySelector('.item-progress__ratio');
    const bytes = statusCard.querySelector('.item-progress__bytes');

    if (!card || !headline || !title || !fill || !ratio || !bytes) {
        return;
    }

    if (!itemProgress) {
        card.hidden = true;
        headline.textContent = '';
        title.textContent = '';
        ratio.textContent = '0%';
        bytes.textContent = 'Waiting to start';
        fill.classList.remove('is-indeterminate');
        fill.style.width = '0%';
        return;
    }

    headline.textContent = itemProgress.headline;
    title.textContent = itemProgress.title;
    ratio.textContent = itemProgress.ratioText;
    bytes.textContent = itemProgress.bytesText;
    fill.classList.toggle('is-indeterminate', Boolean(itemProgress.indeterminate));
    fill.style.width = itemProgress.indeterminate ? '' : `${Math.max(0, Math.min(itemProgress.progressValue || 0, 100))}%`;
    card.hidden = false;
}

function renderStatusNote(statusCard, note) {
    const noteCard = statusCard.querySelector('.status-note');
    const noteTitle = statusCard.querySelector('.status-note__title');
    const noteBody = statusCard.querySelector('.status-note__body');
    const noteContext = statusCard.querySelector('.status-note__context');
    const noteCommand = statusCard.querySelector('.status-note__command');
    const noteCommandCode = statusCard.querySelector('.status-note__command-code');
    const noteCommandButton = statusCard.querySelector('[data-copy-note-command]');
    const noteExamples = statusCard.querySelector('.status-note__examples');

    if (!noteCard || !noteTitle || !noteBody || !noteContext || !noteCommand || !noteCommandCode || !noteCommandButton || !noteExamples) {
        return;
    }

    if (!note) {
        noteTitle.textContent = '';
        noteBody.textContent = '';
        noteContext.innerHTML = '';
        noteContext.hidden = true;
        noteCommandCode.textContent = '';
        noteCommandButton.dataset.copyText = '';
        noteCommandButton.textContent = 'Copy command format';
        noteCommand.hidden = true;
        noteExamples.innerHTML = '';
        noteCard.hidden = true;
        return;
    }

    noteTitle.textContent = note.title || '';
    noteBody.textContent = note.body || '';
    renderStatusNoteContext(noteContext, note.context || []);
    renderStatusNoteCommand(noteCommand, noteCommandCode, noteCommandButton, note.command || '');
    noteExamples.innerHTML = (note.examples || [])
        .map((example) => `<span title="${escapeAttribute(example)}">${escapeHtml(example)}</span>`)
        .join('');
    noteCard.hidden = false;
}

function renderStatusNoteContext(container, contextItems) {
    if (!contextItems.length) {
        container.innerHTML = '';
        container.hidden = true;
        return;
    }

    container.innerHTML = contextItems
        .map((item) => `
            <div class="status-note__context-item">
                <span class="status-note__context-label">${escapeHtml(item.label)}</span>
                <p class="status-note__context-value">${escapeHtml(item.value || '—')}</p>
            </div>
        `)
        .join('');
    container.hidden = false;
}

function buildValidationNote(note, payload, mode) {
    if (!note) {
        return null;
    }

    const context = (note.contextFields || []).map((field) => ({
        label: field.label,
        value: field.value || payload[field.key] || '—',
    }));

    return {
        title: note.title,
        body: note.body,
        context,
        command: buildLocalCommandFormat(payload, mode),
        examples: note.examples || [],
    };
}

function renderStatusNoteCommand(container, codeElement, button, commandText) {
    if (!commandText) {
        codeElement.textContent = '';
        button.dataset.copyText = '';
        button.textContent = 'Copy command format';
        container.hidden = true;
        return;
    }

    codeElement.textContent = commandText;
    button.dataset.copyText = commandText;
    button.textContent = 'Copy command format';
    container.hidden = false;
}

function buildLocalCommandFormat(payload, mode) {
    const outputDirectory = payload.outputDirectory || '<output-directory>';

    if (mode === 'youtube') {
        return `.\\.venv\\Scripts\\python yt_video_downloader.py "<video-or-playlist-url>" -o "${outputDirectory}"`;
    }

    if (mode === 'facebook') {
        return `.\\.venv\\Scripts\\python fb_video_downloader.py "<facebook-page-url>" -o "${outputDirectory}"`;
    }

    return `.\\.venv\\Scripts\\python app.py  # then use the direct-file tab with output directory "${outputDirectory}"`;
}

async function copyNoteCommand(button) {
    const commandText = button.dataset.copyText || '';
    if (!commandText) {
        return;
    }

    const originalLabel = button.textContent;

    try {
        await navigator.clipboard.writeText(commandText);
        button.textContent = 'Copied';
    } catch {
        button.textContent = 'Copy failed';
    }

    window.setTimeout(() => {
        button.textContent = originalLabel;
    }, 1400);
}

function renderPreview(statusCard, previewUrl, previewKind) {
    const previewCard = statusCard.querySelector('.preview-card');
    const previewFrame = statusCard.querySelector('.preview-frame');
    previewFrame.innerHTML = '';

    if (!previewUrl || !previewKind) {
        previewCard.hidden = true;
        return;
    }

    let previewElement = null;
    if (previewKind === 'image') {
        previewElement = document.createElement('img');
        previewElement.src = previewUrl;
        previewElement.alt = 'Downloaded file preview';
    } else if (previewKind === 'video') {
        previewElement = document.createElement('video');
        previewElement.src = previewUrl;
        previewElement.controls = true;
        previewElement.preload = 'metadata';
        previewElement.playsInline = true;
    }

    if (!previewElement) {
        previewCard.hidden = true;
        return;
    }

    previewFrame.appendChild(previewElement);
    previewCard.hidden = false;
}

function hidePreview(statusCard) {
    const previewCard = statusCard.querySelector('.preview-card');
    const previewFrame = statusCard.querySelector('.preview-frame');
    previewFrame.innerHTML = '';
    previewCard.hidden = true;
}

function capitalize(value) {
    const stringValue = String(value || '');
    return stringValue.charAt(0).toUpperCase() + stringValue.slice(1);
}

function escapeHtml(value) {
    return String(value)
        .replaceAll('&', '&amp;')
        .replaceAll('<', '&lt;')
        .replaceAll('>', '&gt;')
        .replaceAll('"', '&quot;')
        .replaceAll("'", '&#39;');
}

function escapeAttribute(value) {
    return escapeHtml(value);
}
