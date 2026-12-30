// ------ [UPLOAD STORE] ------
// Queue with two simultaneous uploads. Files and requests are kept out of the reactive state.
import { lower, notifyUnauthorized } from './api.js';
import { fs, load } from './files.svelte.js';
import { toast } from './toasts.svelte.js';
import { raiseAlarm } from './alarm.svelte.js';

export const uploads = $state({ queue: [] });

const MAX_PARALLEL = 2;
const files = new Map();
const xhrs = new Map();
let seq = 0;
let sweeper;

export function addFiles(list, path) {
  for (const f of list) {
    const id = ++seq;
    files.set(id, f);
    uploads.queue.push({ id, name: f.name, size: f.size, path: [...path], progress: 0, state: 'queued', error: '', doneAt: 0 });
  }
  pump();
  sweeper ??= setInterval(sweep, 500);
}

export function cancelUpload(id) {
  const u = uploads.queue.find((q) => q.id === id);
  if (!u) return;
  if (u.state === 'up') xhrs.get(id)?.abort();
  if (u.state === 'queued' || u.state === 'up') finish(u, 'cancelled');
}

function finish(u, state, error = '') {
  u.state = state;
  u.error = error;
  u.doneAt = Date.now();
  files.delete(u.id);
  xhrs.delete(u.id);
  pump();
}

function pump() {
  let active = uploads.queue.filter((u) => u.state === 'up').length;
  for (const u of uploads.queue) {
    if (u.state === 'queued' && active < MAX_PARALLEL) {
      start(u);
      active++;
    }
  }
}

// ------ [TRANSFER] ------
// Sends the raw file and reports its progress. Lack of space raises the full-width alert.
function start(u) {
  u.state = 'up';
  const xhr = new XMLHttpRequest();
  xhrs.set(u.id, xhr);
  xhr.open('POST', `/api/upload?${new URLSearchParams({ path: u.path.join('/'), name: u.name })}`);
  xhr.setRequestHeader('X-Requested-With', 'mycloud');
  xhr.setRequestHeader('Content-Type', 'application/octet-stream');

  xhr.upload.onprogress = (e) => {
    if (e.lengthComputable) u.progress = (e.loaded / e.total) * 100;
  };

  xhr.onload = () => {
    if (xhr.status >= 200 && xhr.status < 300) {
      u.progress = 100;
      finish(u, 'done');
      toast(`uploaded: ${u.name}`);
      if (u.path.join('/') === fs.path.join('/')) load();
      return;
    }
    if (xhr.status === 401) notifyUnauthorized();
    let msg = `error ${xhr.status}`;
    try {
      msg = JSON.parse(xhr.responseText).detail ?? msg;
      msg = lower(msg);
    } catch {}
    finish(u, 'error', msg);
    if (xhr.status === 507) raiseAlarm({ title: 'no space left', msg: `${u.name}: ${msg}` });
    else toast(`${u.name}: ${msg}`, { type: 'error' });
  };

  xhr.onerror = () => {
    finish(u, 'error', 'upload interrupted (disk full or connection lost?)');
    toast(`${u.name}: upload interrupted`, { type: 'error' });
  };

  xhr.send(files.get(u.id));
}

// ------ [CLEAN-UP] ------
// Finished uploads leave the list after a few seconds.
function sweep() {
  const now = Date.now();
  uploads.queue = uploads.queue.filter((u) => u.state === 'queued' || u.state === 'up' || now - u.doneAt < (u.state === 'error' ? 8000 : 2500));
  if (!uploads.queue.length) {
    clearInterval(sweeper);
    sweeper = null;
  }
}
