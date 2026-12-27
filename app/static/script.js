// ---------- Helpers ----------
const $ = id => document.getElementById(id);

function setHidden(ids, hidden) {
    ids.forEach(id => $(id).classList.toggle('hidden', hidden));
}

function postForm(path, fields) {
    return fetch(path, {
        method: "POST",
        headers: {"Content-Type": "application/x-www-form-urlencoded"},
        body: new URLSearchParams(fields)
    });
}

const SVG_ATTRS = 'xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"';
const ICON_PATHS = {
    video: '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="m10 9 5 3-5 3z"/>',
    audio: '<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>',
    tiktok: '<rect x="6" y="2" width="12" height="20" rx="2.5"/><path d="M11 18h2"/>',
    batch: '<path d="M4 7h16M4 12h16M4 17h10"/>',
    photos: '<rect x="3" y="4" width="18" height="16" rx="3"/><circle cx="8.5" cy="9.5" r="1.5"/><path d="m21 16-5-5L6 20"/>',
};

function icon(name, size = 'h-4 w-4') {
    return `<svg class="${size}" ${SVG_ATTRS}>${ICON_PATHS[name]}</svg>`;
}

// ---------- Theme ----------
const THEME_KEY = 'video-downloader-theme';
const html = document.documentElement;

function applyTheme(theme) {
    const isLight = theme === 'light';
    html.setAttribute('data-theme', isLight ? 'light' : 'dark');
    $('themeIconSun').classList.toggle('hidden', !isLight);
    $('themeIconMoon').classList.toggle('hidden', isLight);
}

function getStoredTheme() {
    try {
        return localStorage.getItem(THEME_KEY);
    } catch (e) {
        return null;
    }
}

const systemPrefersLight = window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches;
applyTheme(getStoredTheme() || (systemPrefersLight ? 'light' : 'dark'));

$('themeToggle').addEventListener('click', () => {
    const next = html.getAttribute('data-theme') === 'light' ? 'dark' : 'light';
    applyTheme(next);
    try { localStorage.setItem(THEME_KEY, next); } catch (e) {}
});

// ---------- Form state ----------
let mode = 'single';
let previewOk = false;
let previewTitle = '';
let previewIsTikTok = false;
let previewResolutions = [];  // [[height, sizeStr | null], ...], highest first
let audioQuality = '320';  // the highest quality is picked unless changed
let subtitlesEnabled = false;
let subMode = 'srt';

const BATCH_LIMIT = 50;
// Batch videos differ, so these act as a maximum height
const BATCH_RESOLUTIONS = [[1080, null], [720, null], [480, null], [360, null]];

function setFetching(isLoading) {
    $('url').classList.toggle('is-loading', isLoading);
    $('loadingSpinner').classList.toggle('visible', isLoading);
    $('fetchingLabel').classList.toggle('visible', isLoading);
}

function showError(message) {
    $('errorText').textContent = message;
    $('errorMessage').classList.remove('hidden');
}

function hideResults() {
    setHidden(['videoInfo', 'errorMessage'], true);
    previewOk = false;
    updateActions();
}

// Options and buttons show once there is something to download
function updateActions() {
    const ready = mode === 'batch' ? countLinks() > 0 : previewOk;
    $('actions').classList.toggle('hidden', !ready);
}

const isTikTok = url => /tiktok\.com/i.test(url);
// Links that can only be photos; a post or share link may also be a video
const isFacebookAlbum = url => /^https?:\/\/([\w-]+\.)?facebook\.com\/(media\/set|photo(\.php)?[/?]|[^/?#]+\/photos)/i.test(url);
const mayHavePhotos = url => /^https?:\/\/([\w-]+\.)?facebook\.com\//i.test(url);

// Buttons fit the link: a single TikTok link downloads without the watermark
// from the Video button (a note says so); the separate TikTok button is only for batches
function showDownloadButtons() {
    $('tiktokNote').classList.toggle('hidden', !(mode === 'single' && previewIsTikTok));
    setHidden(['videoBtn', 'audioBtn'], false);
    $('tiktokBtn').classList.toggle('hidden', mode !== 'batch');
}

// A picker (resolution or audio quality) replaces the Video/Audio/TikTok buttons while open
const PICKERS = ['resolutionPicker', 'audioPicker'];

function openPicker(id) {
    PICKERS.forEach(p => $(p).classList.toggle('hidden', p !== id));
    setHidden(['videoBtn', 'audioBtn', 'tiktokBtn', 'tiktokNote'], true);
}

function closePickers() {
    setHidden(PICKERS, true);
    showDownloadButtons();
}

function setMode(newMode) {
    mode = newMode;
    $('singleInput').classList.toggle('hidden', mode !== 'single');
    $('photosInput').classList.toggle('hidden', mode !== 'photos');
    $('batchInput').classList.toggle('hidden', mode !== 'batch');
    // Trim and subtitles only make sense for one known video, so batch has no options
    $('optionsToggle').classList.toggle('hidden', mode === 'batch');
    if (mode === 'batch') setOptionsOpen(false);
    $('subtitleOptions').classList.toggle('hidden', mode === 'batch' || $('subLang').options.length === 0);
    closePickers();
    hideResults();
    if (mode === 'single' && $('url').value) $('url').dispatchEvent(new Event('input'));
    $({single: 'url', batch: 'urls', photos: 'photosUrl'}[mode]).focus();
}

// Browsers restore old input on refresh/back, so start clean every time
function resetForm() {
    $('url').value = '';
    $('urls').value = '';
    $('photosUrl').value = '';
    updateLinkCount();
    updateInputButtons();
    hideResults();
    setFetching(false);
}

// ---------- Clear ----------
function updateInputButtons() {
    const hasText = $('url').value.length > 0;
    $('clearBtn').classList.toggle('hidden', !hasText);
}

function clearLink() {
    $('url').value = '';
    $('url').dispatchEvent(new Event('input'));
    $('url').focus();
}

// ---------- Options ----------
function setOptionsOpen(open) {
    $('optionsPanel').classList.toggle('hidden', !open);
    $('optionsChevron').classList.toggle('rotate-180', open);
    $('optionsToggle').setAttribute('aria-expanded', String(open));
}

function toggleOptions() {
    setOptionsOpen($('optionsPanel').classList.contains('hidden'));
}

// One line telling what the closed Options panel will do, e.g. "0:30–1:15 · Khmer .srt"
function updateOptionsSummary() {
    const start = $('trimStart').value.trim();
    const end = $('trimEnd').value.trim();
    const trim = start || end ? `${start || '0:00'}–${end || 'end'}` : 'Full video';
    let subs = 'No subtitles';
    const lang = $('subLang').selectedOptions[0];
    if (subtitlesEnabled && lang) {
        subs = `${lang.textContent.replace(/ \(auto.*\)$/, '')} ${subMode === 'burn' ? 'burned in' : '.srt'}`;
    }
    $('optionsSummary').textContent = `${trim} · ${subs}`;
}
['trimStart', 'trimEnd'].forEach(id => $(id).addEventListener('input', updateOptionsSummary));
$('subLang').addEventListener('change', updateOptionsSummary);

function bindChips(containerId, onSelect) {
    $(containerId).addEventListener('click', e => {
        const chip = e.target.closest('.chip');
        if (!chip) return;
        $(containerId).querySelectorAll('.chip').forEach(c => c.classList.toggle('selected', c === chip));
        onSelect(chip.dataset.value);
    });
}
bindChips('subModeChips', value => { subMode = value; updateOptionsSummary(); });

function setSubtitlesEnabled(enabled) {
    subtitlesEnabled = enabled;
    $('subToggle').classList.toggle('on', enabled);
    $('subToggle').setAttribute('aria-checked', String(enabled));
    $('subDetails').classList.toggle('hidden', !enabled);
    updateOptionsSummary();
}

function renderSubtitles(languages) {
    setSubtitlesEnabled(false);  // every new video starts without subtitles
    const select = $('subLang');
    select.replaceChildren(...(languages || []).map(lang => {
        const option = document.createElement('option');
        option.value = lang.code;
        option.textContent = lang.name + (lang.translated ? ' (auto-translated)' : lang.auto ? ' (auto)' : '');
        return option;
    }));
    $('subtitleOptions').classList.toggle('hidden', select.options.length === 0 || mode === 'batch');
}

// ---------- Batch links ----------
function countLinks() {
    const words = $('urls').value.split(/\s+/).filter(w => /^https?:\/\//i.test(w));
    return new Set(words).size;
}

function updateLinkCount() {
    const n = countLinks();
    $('linkCount').textContent = `${n} link${n === 1 ? '' : 's'} (max ${BATCH_LIMIT})`;
    $('linkCount').classList.toggle('text-rose-400', n > BATCH_LIMIT);
}

$('urls').addEventListener('input', () => {
    setHidden(['errorMessage'], true);
    updateLinkCount();
    updateActions();
});

// ---------- Video info lookup ----------
let debounceTimer;

function renderResolutions(resolutions, limitedNote) {
    if (resolutions.length === 0) {
        $('resolutionSelect').value = '';  // don't reuse the previous video's choice
        return;
    }

    // The highest resolution is selected by default
    $('resolutionSelect').value = resolutions[0][0];
    $('resolutionCards').innerHTML = resolutions.map(([h, size], i) =>
        `<button type="button" class="res-card${i === 0 ? ' selected' : ''}" data-value="${h}" data-action="selectResolution" data-arg="${h}">` +
            `<span class="res-card-label">${h}p</span>` +
            (size ? `<span class="res-card-size">${size}</span>` : '') +
        `</button>`
    ).join('');

    // One option, or nothing above 480p, usually means the site is limiting this app
    const maxRes = Math.max(...resolutions.map(([h]) => h));
    $('resolutionLimitedNote').classList.toggle('hidden', !limitedNote || !(resolutions.length <= 1 || maxRes < 480));
}

// Landscape fills the width; portrait (TikTok, Shorts) is capped in height and centered
const PORTRAIT_MAX_HEIGHT = 320;

function showThumbnail(data) {
    const w = data.width || 16, h = data.height || 9;
    const wrap = $('thumbWrap');
    wrap.style.aspectRatio = `${w} / ${h}`;
    wrap.style.width = h > w ? `${Math.round(PORTRAIT_MAX_HEIGHT * w / h)}px` : '100%';
    // No picture: leave the dark box instead of a broken-image icon
    $('thumbnail').classList.toggle('hidden', !data.thumbnail);
    $('thumbnail').src = data.thumbnail || '';
    $('thumbnail').alt = data.title ? `Thumbnail: ${data.title}` : 'Video thumbnail';

    const badge = $('durationBadge');
    badge.classList.toggle('hidden', !data.duration);
    if (data.duration) badge.textContent = formatDuration(data.duration);
    $('trimEnd').placeholder = data.duration ? `End (max ${formatDuration(data.duration)})` : 'End (e.g. 1:30)';
}

$('url').addEventListener('input', () => {
    clearTimeout(debounceTimer);
    const url = $('url').value;
    updateInputButtons();

    hideResults();
    if (!url) return;
    if (isFacebookAlbum(url.trim())) {
        $('url').value = '';
        updateInputButtons();
        setMode('photos');
        $('photosUrl').value = url.trim();
        return;
    }

    debounceTimer = setTimeout(() => {
        setFetching(true);

        postForm("/info", {url})
        .then(res => res.json())
        .then(data => {
            setFetching(false);

            if (data.error) {
                showError(mayHavePhotos(url.trim())
                    ? `${data.error}. If it has photos, use “Download Facebook photos” below the link`
                    : data.error);
                return;
            }

            $('videoInfo').classList.remove('hidden');
            showThumbnail(data);
            $('videoTitle').innerText = data.title;
            // "Vimeo · By Someone"; either part can be missing
            $('videoUploader').innerText = [data.site, data.uploader && "By " + data.uploader]
                .filter(Boolean).join(' · ');

            previewOk = true;
            previewTitle = data.title || '';
            previewIsTikTok = isTikTok(url);
            $('trimStart').value = '';
            $('trimEnd').value = '';
            previewResolutions = data.resolutions || [];
            closePickers();
            renderSubtitles(data.subtitles);
            updateActions();
        })
        .catch(err => {
            setFetching(false);
            showError('Video not found or invalid URL');
            console.error(err);
        });
    }, 500);
});

$('photosUrl').addEventListener('input', () => setHidden(['errorMessage'], true));
$('photosUrl').addEventListener('keydown', e => {
    if (e.key === 'Enter') startDownload('photos');
});

// ---------- Only one person ----------
const MAX_FACE_PHOTOS = 5;
const FACE_PHOTO_SIDE = 900;  // plenty for one face, and five stay under the server's 1 MB limit
const FACE_PHOTO_BYTES = 190000;
let who = 'all';
let facePhotos = [];  // {blob, canvas}

bindChips('whoChips', value => {
    who = value;
    $('facePanel').classList.toggle('hidden', who !== 'person');
    $('photosBtn').textContent = who === 'person' ? 'Find this person' : 'Download all photos';
    setHidden(['errorMessage'], true);
});

async function shrinkPhoto(file) {
    const image = await createImageBitmap(file);
    const scale = Math.min(1, FACE_PHOTO_SIDE / Math.max(image.width, image.height));
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(image.width * scale);
    canvas.height = Math.round(image.height * scale);
    canvas.getContext('2d').drawImage(image, 0, 0, canvas.width, canvas.height);
    let blob;
    for (const quality of [0.9, 0.75, 0.6, 0.4]) {
        blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', quality));
        if (blob.size <= FACE_PHOTO_BYTES) break;
    }
    return {blob, canvas};
}

function renderFacePhotos() {
    $('faceList').replaceChildren(...facePhotos.map((photo, i) => {
        const button = element('button', 'face-photo', photo.canvas);
        button.type = 'button';
        button.title = 'Remove';
        button.setAttribute('aria-label', `Remove face photo ${i + 1}`);
        button.addEventListener('click', () => {
            facePhotos.splice(i, 1);
            renderFacePhotos();
            $('faceAdd').focus();
        });
        return button;
    }));
    $('faceAdd').disabled = facePhotos.length >= MAX_FACE_PHOTOS;
}

$('faceAdd').addEventListener('click', () => $('faceFiles').click());
$('faceFiles').addEventListener('change', async () => {
    const files = [...$('faceFiles').files];
    $('faceFiles').value = '';  // picking the same file again must count as a change
    setHidden(['errorMessage'], true);
    for (const file of files) {
        if (facePhotos.length >= MAX_FACE_PHOTOS) {
            showError(`Only the first ${MAX_FACE_PHOTOS} photos were added`);
            break;
        }
        try {
            facePhotos.push(await shrinkPhoto(file));
        } catch (e) {
            showError(`This browser can't open ${file.name}. Use a JPG or PNG`);
        }
    }
    renderFacePhotos();
});

// Shows the photos found, so the user can fix the search's mistakes before downloading
function openReview(entry) {
    const job = downloadJobs[entry.id];
    const boxes = [];
    const section = (title, names, checked) => names.length ? [
        element('h3', 'text-sm font-bold mt-4 mb-2', `${title} (${names.length})`),
        element('div', 'review-grid', ...names.map((name, i) => {
            const box = element('input', '');
            box.type = 'checkbox';
            box.checked = checked;
            box.value = name;
            box.addEventListener('change', update);
            boxes.push(box);
            const image = element('img', '');
            image.loading = 'lazy';
            image.src = `/jobs/${entry.id}/photos/${encodeURIComponent(name)}`;
            image.alt = `${title}, photo ${i + 1}`;
            return element('label', 'review-photo', box, image);
        })),
    ] : [];
    const picked = () => boxes.filter(b => b.checked).map(b => b.value);
    function update() {
        const n = picked().length;
        $('reviewDownload').textContent = `Download ${n} photo${n === 1 ? '' : 's'}`;
        $('reviewDownload').disabled = n === 0;
    }
    const {match, unsure} = job.matches;
    $('reviewList').replaceChildren(...section('Found', match, true), ...section('Not sure', unsure, false));
    $('reviewHint').textContent = match.length + unsure.length
        ? 'Tick the photos to download. The search makes mistakes, so check both groups.'
        : 'No photos of this person were found. Try again with clearer, front-facing photos.';
    update();
    const send = body => {
        $('reviewDialog').close();
        reopenAlbum(entry, 'select', 'zipping', body);
    };
    $('reviewDownload').onclick = () => send({photos: picked()});
    $('reviewAll').onclick = () => send({all: true});
    $('reviewDialog').showModal();
}
$('reviewClose').addEventListener('click', () => $('reviewDialog').close());

// ---------- Resolution picker ----------
// "Video" opens the picker, or downloads at best quality when there's nothing to pick
function handleVideoClick() {
    if (mode === 'single' && previewIsTikTok) {
        startDownload('tiktok');
        return;
    }
    const resolutions = mode === 'batch' ? BATCH_RESOLUTIONS : previewResolutions;
    if (resolutions.length === 0) {
        $('resolutionSelect').value = '';
        startDownload('video');
        return;
    }
    $('resolutionLabel').textContent = mode === 'batch' ? 'Max resolution' : 'Resolution';
    renderResolutions(resolutions, mode === 'single');
    openPicker('resolutionPicker');
}

function selectResolution(value) {
    $('resolutionSelect').value = value;
    document.querySelectorAll('#resolutionCards .res-card').forEach(card => {
        card.classList.toggle('selected', card.dataset.value === value);
    });
}

function selectAudioQuality(value) {
    audioQuality = value;
    document.querySelectorAll('#audioCards .res-card').forEach(card => {
        card.classList.toggle('selected', card.dataset.value === value);
    });
}

// ---------- Download ----------
const START_GUARD_MS = 1000;
const recentStarts = new Set();  // a double click must not download twice

// The form as /download expects it; kept with the entry so Retry can send it again
function downloadFields(dtype) {
    if (mode === 'photos') return {mode, type: 'photos', url: $('photosUrl').value.trim(), who};
    const fields = {
        mode,
        type: dtype,
        audio_quality: audioQuality,
        // Only video downloads use a resolution
        resolution: dtype === 'video' ? $('resolutionSelect').value : '',
    };
    if (mode === 'batch') {
        fields.urls = $('urls').value;
    } else {
        fields.url = $('url').value;
        fields.trim_start = $('trimStart').value;
        fields.trim_end = $('trimEnd').value;
        if (subtitlesEnabled && dtype !== 'audio' && $('subLang').value) {
            fields.sub_lang = $('subLang').value;
            fields.sub_mode = subMode;
        }
    }
    return fields;
}

/**
 * Asks the server to start a download.
 * Returns the job id; throws an Error with a message for the page.
 */
async function requestDownload(fields, photos = []) {
    let response, data;
    try {
        if (photos.length) {
            const form = new FormData();
            Object.entries(fields).forEach(([name, value]) => form.append(name, value));
            photos.forEach(photo => form.append('faces', photo, 'face.jpg'));
            response = await fetch('/download', {method: 'POST', body: form});
        } else {
            response = await postForm('/download', fields);
        }
        data = await response.json();
    } catch (err) {
        throw new Error('Could not reach the server');
    }
    if (!response.ok) throw new Error(data.error || 'Could not start the download');
    return data.job_id;
}

async function startDownload(dtype) {
    const fields = downloadFields(dtype);
    const onePerson = mode === 'photos' && who === 'person';
    if (onePerson && !facePhotos.length) {
        showError('Add at least one photo of the person first');
        return;
    }
    const photos = onePerson ? facePhotos.map(f => f.blob) : [];
    const key = JSON.stringify(fields);
    if (recentStarts.has(key)) return;
    recentStarts.add(key);

    // Reading a playlist can take a while, so a row shows up before the server answers
    const entry = {
        id: `starting-${Date.now()}`,
        title: mode === 'single' ? previewTitle : '',
        dtype,
        kind: mode,
        created: Date.now(),
        // The face photos aren't kept in the browser, so a person search can't be retried from here
        ...(onePerson ? {person: true} : {fields}),
    };
    startingEntries.unshift(entry);
    downloadJobs[entry.id] = newJob('starting');
    setHidden(['errorMessage'], true);
    closePickers();
    renderDownloads();

    try {
        const id = await requestDownload(fields, photos);
        downloadJobs[id] = newJob('queued');
        saveEntries([{...entry, id, autosave: true}, ...loadEntries()]);
    } catch (err) {
        showError(err.message);
    } finally {
        startingEntries = startingEntries.filter(e => e !== entry);
        delete downloadJobs[entry.id];
        setTimeout(() => recentStarts.delete(key), START_GUARD_MS);
    }
    renderDownloads();
    schedulePoll(0);
}

let nextSaveAt = 0;

// Off-DOM links start the browser downloads; spaced out, across every row, so browsers allow several
function saveJobFiles(id, files) {
    files.forEach(name => {
        const at = Math.max(Date.now(), nextSaveAt);
        nextSaveAt = at + 600;
        setTimeout(() => {
            const link = document.createElement('a');
            link.href = `/files/${id}/${encodeURIComponent(name)}`;
            link.download = name;
            document.body.appendChild(link);
            link.click();
            link.remove();
        }, at - Date.now());
    });
}

// ---------- Download list (remembered in this browser only) ----------
const HISTORY_KEY = 'video-downloader-history';
const HISTORY_LIMIT = 50;
const HISTORY_SHOWN = 5;  // finished rows shown before "Show N more"
const POLL_MS = 1000;
const POLL_RETRY_MS = 3000;
let downloadJobs = {};  // id -> job fields from the server, null when expired, missing when unknown
let startingEntries = [];  // sent to the server, no job id yet
let listExpanded = false;
let connectionLost = false;
const rowMessages = {};  // id -> why its last button press failed
const rows = {};  // id -> the row's elements, updated in place so bars glide and focus stays

function newJob(status) {
    return {status, percent: 0, files: [], failed_items: [], item_index: 0, item_count: 1};
}

function loadEntries() {
    try {
        const list = JSON.parse(localStorage.getItem(HISTORY_KEY));
        return Array.isArray(list) ? list : [];
    } catch (e) {
        return [];
    }
}

function saveEntries(list) {
    try { localStorage.setItem(HISTORY_KEY, JSON.stringify(list.slice(0, HISTORY_LIMIT))); } catch (e) {}
}

function removeEntry(id) {
    saveEntries(loadEntries().filter(e => e.id !== id));
    delete downloadJobs[id];
    delete rowMessages[id];
    renderDownloads();
}

function relativeTime(ms) {
    const minutes = Math.floor((Date.now() - ms) / 60000);
    if (minutes < 1) return 'just now';
    if (minutes < 60) return `${minutes} min ago`;
    const hours = Math.floor(minutes / 60);
    if (hours < 24) return `${hours} h ago`;
    return new Date(ms).toLocaleDateString();
}

function titleOf(entry) {
    const job = downloadJobs[entry.id];
    if (entry.kind === 'batch') return (job && job.title) || 'Batch';
    return entry.title || (job && job.title) || (entry.kind === 'photos' ? 'Facebook photos' : 'Download');
}

// Deleting a running job stops it on the server and frees its files
async function deleteDownload(entry) {
    let response = null;
    try { response = await fetch(`/jobs/${entry.id}`, {method: 'DELETE'}); } catch (e) {}
    // 404: the server already dropped it. Any other failure keeps the row, as the job still exists.
    if (response && (response.ok || response.status === 404)) {
        removeEntry(entry.id);
    } else {
        rowMessages[entry.id] = 'Could not reach the server, try again';
        renderDownloads();
    }
}

async function retryDownload(entry) {
    const failedJob = downloadJobs[entry.id];
    delete rowMessages[entry.id];
    downloadJobs[entry.id] = newJob('starting');
    renderDownloads();
    try {
        const id = await requestDownload(entry.fields);
        downloadJobs[id] = newJob('queued');
        const fresh = {...entry, id, created: Date.now(), autosave: true};
        saveEntries([fresh, ...loadEntries().filter(e => e.id !== entry.id)]);
        delete downloadJobs[entry.id];
        fetch(`/jobs/${entry.id}`, {method: 'DELETE'}).catch(() => {});  // the failed try's leftovers
    } catch (err) {
        downloadJobs[entry.id] = failedJob;
        rowMessages[entry.id] = err.message;
    }
    renderDownloads();
    schedulePoll(0);
}

// Goes on with a paused album, zips the photos it has, or zips the picked ones
async function reopenAlbum(entry, action, status, body) {
    delete rowMessages[entry.id];
    try {
        const response = await fetch(`/jobs/${entry.id}/${action}`, {
            method: 'POST',
            ...(body && {headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)}),
        });
        if (response.ok) {
            downloadJobs[entry.id] = {...downloadJobs[entry.id], status, note: null};
            // Saved by itself when it finishes, like a new download
            saveEntries(loadEntries().map(e => e.id === entry.id ? {...e, autosave: true} : e));
        } else {
            delete downloadJobs[entry.id];  // another tab was first, or it expired: ask again
        }
    } catch (e) {
        rowMessages[entry.id] = 'Could not reach the server, try again';
    }
    renderDownloads();
    schedulePoll(0);
}

const ROW_BUTTONS = {
    choose: ['Check photos', entry => openReview(entry)],
    continue: ['Continue', entry => reopenAlbum(entry, 'continue', 'queued')],
    finish: ['Save now', entry => reopenAlbum(entry, 'finish', 'zipping')],
    cancel: ['Cancel', deleteDownload],
    retry: ['Retry', retryDownload],
    save: ['Save again', entry => saveJobFiles(entry.id, downloadJobs[entry.id].files)],
    delete: ['Delete', deleteDownload],
    remove: ['Remove', entry => removeEntry(entry.id)],
};

function element(tag, className, ...children) {
    const el = document.createElement(tag);
    el.className = className;
    el.append(...children);
    return el;
}

function createRow(entry) {
    const iconBox = element('span', 'shrink-0 text-muted');
    iconBox.innerHTML = icon(entry.kind === 'batch' ? 'batch' : entry.dtype);
    const title = element('p', 'text-sm font-medium truncate');
    const meta = element('p', 'download-meta text-xs text-faint');
    const buttons = element('div', 'download-buttons');
    const bar = element('div', 'progress-bar h-full rounded-full');
    const track = element('div', 'progress-track download-track w-full rounded-full overflow-hidden', bar);
    track.setAttribute('role', 'progressbar');
    track.setAttribute('aria-valuemin', '0');
    track.setAttribute('aria-valuemax', '100');
    const failedSummary = element('summary', '');
    const failedList = element('ul', '');
    const failed = element('details', 'download-failed text-xs', failedSummary, failedList);
    const li = element('li', 'history-row rounded-xl px-3 py-2',
        element('div', 'download-main', iconBox, element('div', 'min-w-0 flex-1', title, meta), buttons),
        track, failed);
    return {li, title, meta, buttons, bar, track, failed, failedSummary, failedList, actions: null, failedCount: 0};
}

function updateRow(row, entry) {
    const job = downloadJobs[entry.id];
    const running = isRunning(job);
    const title = titleOf(entry);
    row.li.classList.toggle('opacity-50', job === null);
    row.title.textContent = row.title.title = title;

    const state = running && connectionLost ? 'Reconnecting…' : describeDownload(job, entry);
    row.meta.textContent = row.meta.title = [
        !running && relativeTime(entry.created), state, rowMessages[entry.id],
    ].filter(Boolean).join(' · ');

    // A sliding bar while there's no real percentage to show
    const sizeUnknown = running && !job.percent && !job.total_bytes && ['downloading', 'preparing'].includes(job.status);
    row.track.classList.toggle('hidden', !running);
    row.track.classList.toggle('progress-indeterminate', sizeUnknown);
    row.track.setAttribute('aria-label', title);
    if (running && !sizeUnknown) row.track.setAttribute('aria-valuenow', job.percent);
    else row.track.removeAttribute('aria-valuenow');
    row.bar.style.width = (running ? job.percent : 0) + '%';

    const actions = rowActions(entry, job);
    if (actions.join() !== row.actions) {
        row.actions = actions.join();
        row.buttons.replaceChildren(...actions.map(name => {
            const [label, onClick] = ROW_BUTTONS[name];
            const button = element('button', 'history-btn', label);
            button.type = 'button';
            button.setAttribute('aria-label', `${label}: ${title}`);
            button.addEventListener('click', async () => {
                button.disabled = true;
                await onClick(entry);
                button.disabled = false;
                // Its row may be gone or have new buttons; keyboard users continue from the list
                if (!button.isConnected && document.activeElement === document.body) {
                    ($('historyList').querySelector('button') || $('url')).focus();
                }
            });
            return button;
        }));
    }

    const failedItems = (job && job.failed_items) || [];
    row.failed.classList.toggle('hidden', failedItems.length === 0);
    if (failedItems.length !== row.failedCount) {
        row.failedCount = failedItems.length;
        const what = entry.kind === 'photos' ? 'photo' : 'link';
        row.failedSummary.textContent = `${failedItems.length} ${what}${failedItems.length === 1 ? '' : 's'} failed`;
        row.failedList.replaceChildren(...failedItems.map(item => element('li', '', `${item.url} — ${item.error}`)));
    }
}

function renderDownloads() {
    const entries = [...startingEntries, ...loadEntries()];
    const {shown, hiddenCount} = orderDownloads(entries, downloadJobs, HISTORY_SHOWN, listExpanded);
    $('historySection').classList.toggle('hidden', entries.length === 0);
    $('historyMore').classList.toggle('hidden', hiddenCount === 0);
    $('historyMore').textContent = listExpanded ? 'Show less' : `Show ${hiddenCount} more`;

    const ids = shown.map(e => e.id);
    Object.keys(rows).filter(id => !ids.includes(id)).forEach(id => {
        rows[id].li.remove();
        delete rows[id];
    });
    shown.forEach((entry, i) => {
        const row = rows[entry.id] || (rows[entry.id] = createRow(entry));
        updateRow(row, entry);
        // Moving a row restarts its bar and drops focus, so only when it's out of place
        const list = $('historyList');
        if (list.children[i] !== row.li) list.insertBefore(row.li, list.children[i] || null);
    });
}

$('historyMore').addEventListener('click', () => {
    listExpanded = !listExpanded;
    renderDownloads();
});

function onDownloadFinished(entry, job) {
    $('downloadAnnouncer').textContent = `${titleOf(entry)}: ${describeDownload(job, entry)}`;
    if (job.status !== 'done') return;
    // Read again: another tab may have saved it already
    const {claimed, entries} = claimAutoSave(loadEntries(), entry.id);
    if (!claimed) return;
    saveEntries(entries);
    saveJobFiles(entry.id, job.files);
}

let pollTimer = null;
let polling = false;

function schedulePoll(delay) {
    clearTimeout(pollTimer);
    pollTimer = setTimeout(pollDownloads, delay);
}

/**
 * Asks the server about every unfinished download in one request, and repeats while any is left.
 * One request instead of a stream per download: browsers allow about 6 connections to a server,
 * and a failed request is simply tried again after the phone wakes up or the Wi-Fi returns.
 */
async function pollDownloads() {
    if (polling) return;  // its own end schedules the next one
    const entries = loadEntries();
    const ids = needsPolling(entries, downloadJobs);
    if (!ids.length) return;

    polling = true;
    let jobs = null;
    try {
        const response = await fetch('/jobs/lookup', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ids}),
            signal: AbortSignal.timeout(10000),
        });
        if (response.ok) jobs = (await response.json()).jobs;
    } catch (e) {}
    polling = false;

    if (jobs) {
        // Rows cancelled while this was on its way must not come back
        const current = loadEntries().filter(e => e.id in jobs);
        current.forEach(e => {
            downloadJobs[e.id] = jobs[e.id];
            if (connectionLost) delete rowMessages[e.id];  // "could not reach the server" is over
        });
        const finished = current.filter(e => jobs[e.id] && !isRunning(jobs[e.id]) && e.autosave);
        finished.forEach(e => onDownloadFinished(e, jobs[e.id]));
        if (finished.length) loadStats();
    }
    connectionLost = !jobs;
    renderDownloads();
    schedulePoll(jobs ? POLL_MS : POLL_RETRY_MS);
}

// Phones pause timers while asleep; catch up as soon as the page is looked at again
document.addEventListener('visibilitychange', () => {
    if (!document.hidden) schedulePoll(0);
});

// ---------- Download counts ----------
/**
 * Shows the download counts under the page, e.g. "128 downloads · 4.2 GB · 14 this week · ...".
 * Says "No downloads yet" before the first one; stays hidden if the server can't be reached.
 */
async function loadStats() {
    let s;
    try {
        const response = await fetch('/stats');
        if (!response.ok) return;
        s = await response.json();
    } catch (e) {
        return;
    }

    $('statsLine').classList.remove('hidden');
    if (!s.total) {
        $('statsLine').textContent = 'No downloads yet';
        return;
    }
    const parts = [
        `${s.total} download${s.total === 1 ? '' : 's'}`,
        s.total_bytes > 0 && formatBytes(s.total_bytes),
        `${s.this_week} this week`,
        `${s.video_percent}% video, ${s.audio_percent}% audio` + (s.photos_percent ? `, ${s.photos_percent}% photos` : ''),
        s.top_site && `${s.top_site} most used`,
    ].filter(Boolean);

    // Each part stays on one line, so a narrow screen wraps between parts
    $('statsLine').replaceChildren(...parts.flatMap((text, i) => {
        const span = document.createElement('span');
        span.className = 'whitespace-nowrap';
        span.textContent = text;
        return i ? [' · ', span] : [span];
    }));
}

// ---------- yt-dlp update ----------
/** Shows a notice when a newer yt-dlp is out; stays hidden if that can't be checked. */
async function loadUpdateNotice() {
    let update;
    try {
        const response = await fetch('/yt-dlp-update');
        if (!response.ok) return;
        update = await response.json();
    } catch (e) {
        return;
    }
    if (!update.latest) return;
    $('updateCommand').textContent = update.command;
    $('updateNotice').classList.remove('hidden');
    $('updateText').textContent =
        `yt-dlp is out of date (${update.installed}, newest is ${update.latest}). Downloads may stop working until you update it.`;
}

/** Copies the update command; shows it to copy by hand if the browser refuses. */
async function copyUpdateCommand() {
    try {
        await navigator.clipboard.writeText($('updateCommand').textContent);
        $('updateCopy').textContent = 'Copied';
    } catch (e) {
        $('updateCommand').classList.remove('hidden');
    }
    $('updateHelp').classList.remove('hidden');
}

// ---------- Shared links ----------
// First http(s) link in a ?url= or ?text= value (phones may share "Title https://...")
function sharedLinkFrom(search) {
    const params = new URLSearchParams(search);
    const text = params.get('url') || params.get('text') || '';
    const match = text.match(/https?:\/\/\S+/i);
    return match ? match[0] : '';
}

// Opened as /?url=<link> (phone Share shortcut, bookmarklet): fill the link and load its preview
function applySharedLink() {
    const link = sharedLinkFrom(location.search);
    if (!link) return;
    history.replaceState(null, '', location.pathname);  // a refresh shouldn't load it again
    if (mode !== 'single') setMode('single');
    $('url').value = link;
    $('url').dispatchEvent(new Event('input'));
}

// ---------- Start ----------
resetForm();
window.addEventListener('pageshow', () => {
    resetForm();
    applySharedLink();
});
renderDownloads();
schedulePoll(0);
loadStats();
loadUpdateNotice();


// Buttons name their action in data-action (and data-arg), instead of inline
// onclick="..." handlers, so the page's Content Security Policy can forbid
// inline scripts entirely.
const ACTIONS = {
    clearLink: () => clearLink(),
    setMode: (mode) => setMode(mode),
    toggleOptions: () => toggleOptions(),
    toggleSubtitles: () => setSubtitlesEnabled(!subtitlesEnabled),
    handleVideoClick: () => handleVideoClick(),
    openPicker: (id) => openPicker(id),
    closePickers: () => closePickers(),
    startDownload: (dtype) => startDownload(dtype),
    selectAudioQuality: (quality) => selectAudioQuality(quality),
    selectResolution: (height) => selectResolution(height),
    copyUpdateCommand: () => copyUpdateCommand(),
};

document.addEventListener('click', (e) => {
    const el = e.target.closest('[data-action]');
    const action = el && ACTIONS[el.dataset.action];
    if (action) action(el.dataset.arg);
});
