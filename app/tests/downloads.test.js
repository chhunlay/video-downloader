// Tests for the download list's rules (static/downloads.js). Run: node --test tests/downloads.test.js
const test = require('node:test');
const assert = require('node:assert');
const {
    isRunning, needsPolling, orderDownloads, describeDownload, rowActions, claimAutoSave, formatBytes,
} = require('../static/downloads.js');

const entry = (id, extra = {}) => ({id, title: id, dtype: 'video', kind: 'single', created: 1, ...extra});
const job = (status, extra = {}) => ({status, percent: 0, files: [], failed_items: [], item_index: 0, item_count: 1, ...extra});

test('running means not finished, not expired and known', () => {
    ['queued', 'downloading', 'processing', 'optimizing', 'zipping', 'starting'].forEach(s =>
        assert.equal(isRunning(job(s)), true, s));
    ['done', 'error', 'interrupted'].forEach(s => assert.equal(isRunning(job(s)), false, s));
    assert.equal(isRunning(null), false);
    assert.equal(isRunning(undefined), false);
});

test('polls running and still-unknown downloads, not finished or expired ones', () => {
    const jobs = {a: job('downloading'), b: job('done'), c: null, e: job('starting')};
    const ids = needsPolling(['a', 'b', 'c', 'd', 'e'].map(id => entry(id)), jobs);
    assert.deepEqual(ids, ['a', 'd']);
    assert.deepEqual(needsPolling([], {}), []);
});

test('running downloads come first and are never hidden behind "Show more"', () => {
    const entries = ['a', 'b', 'c', 'd'].map(id => entry(id));
    const jobs = {a: job('done'), b: job('done'), c: job('done'), d: job('queued')};
    const collapsed = orderDownloads(entries, jobs, 2, false);
    assert.deepEqual(collapsed.shown.map(e => e.id), ['d', 'a', 'b']);
    assert.equal(collapsed.hiddenCount, 1);
    assert.deepEqual(orderDownloads(entries, jobs, 2, true).shown.map(e => e.id), ['d', 'a', 'b', 'c']);
});

test('describes each state', () => {
    assert.equal(describeDownload(job('queued')), 'Waiting…');
    assert.equal(describeDownload(null), 'Expired');
    assert.equal(describeDownload(undefined), '');
    assert.equal(describeDownload(job('error', {error: 'This video is private'})), 'Failed: This video is private');
    assert.equal(describeDownload(job('done', {failed_items: [{}, {}]})), 'Downloaded · 2 skipped');
    assert.equal(describeDownload(job('done', {saved_locally: true})), 'Saved to Downloads');
    assert.equal(describeDownload(job('downloading', {item_index: 1, item_count: 5}), entry('a', {kind: 'batch'})),
        'Downloading · 2 / 5');
    assert.equal(describeDownload(job('downloading', {
        downloaded_bytes: 38 * 1024 ** 2, total_bytes: 120 * 1024 ** 2, speed: 4.2 * 1024 ** 2, eta: 35,
    })), 'Downloading · 38 MB of 120 MB · 4.2 MB/s · 0:35 left');
});

test('buttons fit the state', () => {
    const withFields = entry('a', {fields: {url: 'x'}});
    assert.deepEqual(rowActions(withFields, job('starting')), []);
    assert.deepEqual(rowActions(withFields, job('downloading')), ['cancel']);
    assert.deepEqual(rowActions(withFields, job('error')), ['retry', 'remove']);
    assert.deepEqual(rowActions(withFields, job('interrupted')), ['retry', 'remove']);
    assert.deepEqual(rowActions(withFields, job('done', {files: ['a.mp4']})), ['save', 'delete']);
    assert.deepEqual(rowActions(withFields, null), ['remove']);
    assert.deepEqual(rowActions(withFields, undefined), []);
    // Downloads made before Retry existed don't know their link
    assert.deepEqual(rowActions(entry('old'), job('error')), ['remove']);
});

test('a finished download is saved exactly once', () => {
    const first = claimAutoSave([entry('a', {autosave: true}), entry('b', {autosave: true})], 'a');
    assert.equal(first.claimed, true);
    assert.equal(first.entries[0].autosave, undefined);
    assert.equal(first.entries[1].autosave, true);
    assert.equal(claimAutoSave(first.entries, 'a').claimed, false);
    // Entries from older versions, or removed meanwhile, never save by themselves
    assert.equal(claimAutoSave([entry('old')], 'old').claimed, false);
    assert.equal(claimAutoSave([], 'gone').claimed, false);
});

test('formats sizes', () => {
    assert.equal(formatBytes(4.2 * 1024 ** 2), '4.2 MB');
    assert.equal(formatBytes(512), '1 KB');
    assert.equal(formatBytes(3 * 1024 ** 4), '3072 GB');
});

test('a photo album says how far it is and what is missing', () => {
    const album = entry('p', {kind: 'photos'});
    assert.equal(describeDownload(job('downloading', {item_index: 430, item_count: 800}), album), 'Downloading · 430 of 800 photos');
    assert.equal(describeDownload(job('downloading', {item_index: 1, item_count: 0}), album), 'Downloading · 1 photo');
    assert.equal(describeDownload(job('downloading'), album), 'Downloading');
    assert.equal(describeDownload(job('paused', {item_index: 5, item_count: 9, note: 'Wait'}), album), 'Paused · 5 of 9 photos · Wait');
    assert.equal(describeDownload(job('done', {item_index: 24, item_count: 24}), album), 'Downloaded · 24 photos');
});

test('an album that stopped partway can go on or be saved as it is', () => {
    const album = entry('p', {kind: 'photos', fields: {}});
    assert.equal(isRunning(job('paused')), false);
    ['paused', 'interrupted'].forEach(s =>
        assert.deepEqual(rowActions(album, job(s, {item_index: 5})), ['continue', 'finish', 'delete']));
    assert.deepEqual(rowActions(album, job('interrupted')), ['retry', 'remove']);
    assert.deepEqual(rowActions(entry('v', {fields: {}}), job('interrupted', {item_index: 5})), ['retry', 'remove']);
});

test('a person search says which step it is at', () => {
    const search = entry('p', {kind: 'photos', person: true});
    const at = {item_index: 60, item_count: 756};
    assert.equal(describeDownload(job('downloading', at), search), 'Step 1 of 2: getting the album to search it · 60 of 756 photos');
    assert.equal(describeDownload(job('checking', {item_index: 756, item_count: 756}), search), 'Step 2 of 2: looking for the person · 756 of 756 photos');
    assert.equal(describeDownload(job('downloading', at), entry('a', {kind: 'photos'})), 'Downloading · 60 of 756 photos');
});

test('a searched album waits for its photos to be checked', () => {
    const album = entry('p', {kind: 'photos'});
    const found = job('review', {item_index: 756, matches: {match: ['a', 'b'], unsure: ['c']}});
    assert.equal(isRunning(found), false);
    assert.equal(describeDownload(found, album), 'Ready to check · 2 found · 1 not sure');
    assert.deepEqual(rowActions(album, found), ['choose', 'delete']);
    assert.deepEqual(rowActions(album, job('error')), ['remove']);
});
