// The download list's rules, with no page access so Node can test them
// (tests/downloads.test.js). Loaded before script.js, which draws the list.

const FINAL_STATUSES = ['done', 'error', 'interrupted', 'paused', 'review'];

const STATUS_LABELS = {
    starting: 'Starting…',  // only on the page: the server hasn't answered yet
    queued: 'Waiting…',
    downloading: 'Downloading',
    processing: 'Processing',
    optimizing: 'Optimizing for social media',
    zipping: 'Zipping',
    done: 'Downloaded',
    error: 'Failed',
    interrupted: 'Interrupted',
    paused: 'Paused',
    preparing: 'Reading the face photos (the first time takes a few minutes)',
    checking: 'Looking for the person',  // describeDownload adds the step
    review: 'Ready to check',
};

function formatBytes(bytes) {
    const units = ['KB', 'MB', 'GB'];
    let value = bytes / 1024, unit = 0;
    while (value >= 1024 && unit < units.length - 1) {
        value /= 1024;
        unit++;
    }
    return `${value < 10 && unit ? value.toFixed(1) : Math.round(value)} ${units[unit]}`;
}

function formatDuration(seconds) {
    const s = Math.round(seconds);
    const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, sec = String(s % 60).padStart(2, '0');
    return h ? `${h}:${String(m).padStart(2, '0')}:${sec}` : `${m}:${sec}`;
}

// A job is an object from the server, null when the server no longer has it
// (expired), or undefined while the page hasn't heard about it yet.
function isRunning(job) {
    return Boolean(job) && !FINAL_STATUSES.includes(job.status);
}

function needsPolling(entries, jobs) {
    return entries.map(e => e.id).filter(id =>
        jobs[id] === undefined || (isRunning(jobs[id]) && jobs[id].status !== 'starting'));
}

// Running downloads first and always visible; "Show N more" only hides finished ones
function orderDownloads(entries, jobs, limit, expanded) {
    const running = entries.filter(e => isRunning(jobs[e.id]));
    const rest = entries.filter(e => !isRunning(jobs[e.id]));
    return {
        shown: [...running, ...(expanded ? rest : rest.slice(0, limit))],
        hiddenCount: Math.max(0, rest.length - limit),
    };
}

// "38 MB of 120 MB · 4.2 MB/s · 0:35 left"; unknown parts are left out
function progressDetail(job) {
    if (job.status !== 'downloading' || !job.downloaded_bytes) return '';
    const parts = [job.total_bytes
        ? `${formatBytes(job.downloaded_bytes)} of ${formatBytes(job.total_bytes)}`
        : formatBytes(job.downloaded_bytes)];
    if (job.speed) parts.push(`${formatBytes(job.speed)}/s`);
    if (job.eta != null && job.speed) parts.push(`${formatDuration(job.eta)} left`);
    return parts.join(' · ');
}

function describeDownload(job, entry = {}) {
    if (job === null) return 'Expired';
    if (!job) return '';
    let label = STATUS_LABELS[job.status] || job.status;
    // Every photo has to be fetched to find the person, which looks like downloading them all
    if (entry.person && job.status === 'downloading') label = 'Step 1 of 2: getting the album to search it';
    if (job.status === 'checking') label = 'Step 2 of 2: looking for the person';
    if (job.status === 'done' && job.saved_locally) label = 'Saved to Downloads';
    if (job.status === 'error' && job.error) label += ': ' + job.error;
    const parts = [label];
    if (entry.kind === 'batch' && isRunning(job) && job.item_count > 1) {
        parts.push(`${job.item_index + 1} / ${job.item_count}`);
    }
    if (job.status === 'review') {
        parts.push(`${job.matches.match.length} found`, `${job.matches.unsure.length} not sure`);
    } else if (entry.kind === 'photos' && job.item_index && job.status !== 'queued') {
        // item_count is 0 while Facebook hasn't said how many there are
        const count = job.status === 'done' ? job.item_index
            : job.item_count ? `${job.item_index} of ${job.item_count}` : job.item_index;
        parts.push(`${count} photo${count === 1 ? '' : 's'}`);
    }
    parts.push(progressDetail(job));
    if (job.status === 'done' && job.failed_items.length) parts.push(`${job.failed_items.length} skipped`);
    if (job.note) parts.push(job.note);
    return parts.filter(Boolean).join(' · ');
}

// An album that stopped partway keeps its photos: go on, or take what's there
function canContinue(entry, job) {
    return entry.kind === 'photos' && ['paused', 'interrupted'].includes(job.status) && job.item_index > 0;
}

function rowActions(entry, job) {
    if (job === undefined) return [];
    if (job === null) return ['remove'];
    if (job.status === 'starting') return [];  // nothing to cancel until the server has a job
    if (isRunning(job)) return ['cancel'];
    if (job.status === 'done') return ['save', 'delete'];
    if (job.status === 'review') return ['choose', 'delete'];
    if (canContinue(entry, job)) return ['continue', 'finish', 'delete'];
    return entry.fields ? ['retry', 'remove'] : ['remove'];
}

// Takes the one-time right to save a finished download, so a refresh or a
// second tab doesn't save it again
function claimAutoSave(entries, id) {
    const claimed = entries.some(e => e.id === id && e.autosave);
    if (!claimed) return {claimed, entries};
    return {
        claimed,
        entries: entries.map(e => {
            if (e.id !== id) return e;
            const {autosave, ...rest} = e;
            return rest;
        }),
    };
}

if (typeof module !== 'undefined') {
    module.exports = {
        isRunning, needsPolling, orderDownloads, describeDownload, rowActions, claimAutoSave, formatBytes,
    };
}
