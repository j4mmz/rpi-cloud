// ------ [ACTIVITY STORE] ------
// Log entries, their severity and the live ones. A file change also refreshes the open folder.
import { api } from './api.js';
import { refreshSoon } from './files.svelte.js';

export const activity = $state({ items: [] });

export const KIND_LEVEL = {
  LOGIN: 'ok',
  LOGOUT: 'cold',
  LOGIN_FAIL: 'crit',
  UPLOAD: 'ok',
  DOWNLOAD: 'cold',
  MKDIR: 'cold',
  RENAME: 'cold',
  MOVE: 'cold',
  DELETE: 'warn',
  RESTORE: 'ok'
};

const FILE_KINDS = new Set(['UPLOAD', 'MKDIR', 'RENAME', 'MOVE', 'DELETE', 'RESTORE']);

export async function loadLog() {
  try {
    activity.items = await api.get('/log?limit=100');
  } catch {}
}

export function pushLog(entry) {
  if (activity.items.some((i) => i.id === entry.id)) return;
  activity.items.unshift(entry);
  if (activity.items.length > 200) activity.items.pop();
  if (FILE_KINDS.has(entry.kind)) refreshSoon();
}

export function resetLog() {
  activity.items = [];
}
