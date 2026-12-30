// ------ [FILES STORE] ------
// Current folder, sorting, selection and trash.
import { api, ApiError, errorText } from './api.js';
import { typeLabel } from './filetypes.js';

export const fs = $state({
  path: [],
  entries: [],
  loading: false,
  error: '',
  query: '',
  sort: { key: 'name', dir: 1 },
  selection: [],
  anchor: null,
  trash: []
});

export const pathOf = (name) => [...fs.path, name].join('/');

const extOf = (name) => {
  const i = name.lastIndexOf('.');
  return i > 0 ? name.slice(i + 1).toLowerCase() : '';
};

const toEntry = (f) => ({
  name: f.name,
  dir: f.is_dir,
  size: f.size,
  mtime: f.mtime,
  ext: f.is_dir ? '' : extOf(f.name),
  count: f.count
});

// ------ [LOADING] ------
// A sequence number discards answers that arrive after moving to another folder.
let loadSeq = 0;

export async function load() {
  const seq = ++loadSeq;
  fs.loading = true;
  try {
    const data = await api.get(`/files?path=${encodeURIComponent(fs.path.join('/'))}`);
    if (seq !== loadSeq) return;
    fs.entries = data.map(toEntry);
    fs.error = '';
    fs.selection = fs.selection.filter((n) => fs.entries.some((e) => e.name === n));
  } catch (e) {
    if (seq !== loadSeq) return;
    if (e instanceof ApiError && e.status === 404 && fs.path.length) {
      fs.path = [];
      resetView();
      return load();
    }
    fs.error = errorText(e);
  } finally {
    if (seq === loadSeq) fs.loading = false;
  }
}

let refreshTimer;
export function refreshSoon() {
  clearTimeout(refreshTimer);
  refreshTimer = setTimeout(load, 250);
}

// ------ [SORTING AND SEARCH] ------
// Folders always go first; the search only covers the open folder.
const COMPARE = {
  name: (a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }),
  size: (a, b) => a.size - b.size,
  mtime: (a, b) => a.mtime - b.mtime,
  type: (a, b) => typeLabel(a).localeCompare(typeLabel(b)) || a.name.localeCompare(b.name, undefined, { numeric: true })
};

export function listEntries(query, sort) {
  const q = query.trim().toLowerCase();
  const list = fs.entries.filter((e) => !q || e.name.toLowerCase().includes(q));
  const cmp = COMPARE[sort.key];
  return list.sort((a, b) => (a.dir !== b.dir ? (a.dir ? -1 : 1) : sort.dir * cmp(a, b)));
}

export async function listFolders(path) {
  const data = await api.get(`/files?path=${encodeURIComponent(path.join('/'))}`);
  return data
    .filter((f) => f.is_dir)
    .map((f) => f.name)
    .sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
}

// ------ [NAVIGATION] ------
// Entering a folder or going back clears selection and search.
function resetView() {
  fs.selection = [];
  fs.anchor = null;
  fs.query = '';
}

export function resetFiles() {
  fs.path = [];
  fs.entries = [];
  fs.trash = [];
  fs.error = '';
  resetView();
}

export function enter(name) {
  fs.path = [...fs.path, name];
  fs.entries = [];
  resetView();
  load();
}

export function goTo(index) {
  fs.path = fs.path.slice(0, index + 1);
  resetView();
  load();
}

export function setSort(key) {
  fs.sort = fs.sort.key === key ? { key, dir: -fs.sort.dir } : { key, dir: 1 };
}

// ------ [SELECTION] ------
// Plain, Ctrl and Shift clicks, as in any file manager.
export function selectRow(name, { ctrl, shift }, order) {
  if (shift && fs.anchor && order.includes(fs.anchor)) {
    const a = order.indexOf(fs.anchor);
    const b = order.indexOf(name);
    fs.selection = order.slice(Math.min(a, b), Math.max(a, b) + 1);
  } else if (ctrl) {
    fs.selection = fs.selection.includes(name) ? fs.selection.filter((n) => n !== name) : [...fs.selection, name];
    fs.anchor = name;
  } else {
    fs.selection = [name];
    fs.anchor = name;
  }
}

export function selectAll(order) {
  fs.selection = fs.selection.length === order.length ? [] : [...order];
}

// ------ [OPERATIONS] ------
// Each one returns an error text, or null when it worked.
export async function createFolder(name) {
  try {
    await api.post('/folders', { path: fs.path.join('/'), name });
    await load();
    return null;
  } catch (e) {
    return errorText(e);
  }
}

export async function renameItem(oldName, newName) {
  try {
    const r = await api.post('/rename', { path: pathOf(oldName), new_name: newName });
    fs.selection = fs.selection.map((n) => (n === oldName ? r.path.split('/').pop() : n));
    await load();
    return null;
  } catch (e) {
    return errorText(e);
  }
}

export async function moveItems(names, destPath) {
  try {
    await api.post('/move', { paths: names.map(pathOf), dest: destPath.join('/') });
    fs.selection = [];
    await load();
    return null;
  } catch (e) {
    return errorText(e);
  }
}

export async function trashItems(names) {
  try {
    const items = await api.post('/trash', { paths: names.map(pathOf) });
    fs.selection = [];
    await load();
    return { items };
  } catch (e) {
    return { error: errorText(e) };
  }
}

export async function loadTrash() {
  try {
    fs.trash = await api.get('/trash');
  } catch {}
}

export async function restoreItem(id) {
  try {
    await api.post(`/trash/${id}/restore`);
    await Promise.all([load(), loadTrash()]);
    return null;
  } catch (e) {
    await loadTrash();
    return errorText(e);
  }
}

export async function emptyTrash() {
  try {
    await api.del('/trash');
    fs.trash = [];
    return null;
  } catch (e) {
    return errorText(e);
  }
}
