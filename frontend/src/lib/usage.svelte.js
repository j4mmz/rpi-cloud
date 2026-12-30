// ------ [USAGE STORE] ------
// Used and free space. Several events in a row cause a single request.
import { api } from './api.js';

export const usage = $state({ ready: false, used: 0, free: 0, total: 0, quota: false });

async function loadUsage() {
  try {
    const u = await api.get('/usage');
    if (u.quota) {
      usage.used = (u.files ?? 0) + (u.trash ?? 0);
      usage.free = Math.min(Math.max(0, u.quota - usage.used), u.disk_free);
      usage.total = u.quota;
    } else {
      usage.free = u.disk_free;
      usage.used = u.disk_total - u.disk_free;
      usage.total = u.disk_total;
    }
    usage.quota = !!u.quota;
    usage.ready = true;
  } catch {}
}

let timer;
export function refreshUsageSoon() {
  clearTimeout(timer);
  timer = setTimeout(loadUsage, 300);
}

export function resetUsage() {
  clearTimeout(timer);
  usage.ready = false;
}
