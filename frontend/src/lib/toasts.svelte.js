// ------ [NOTICES STORE] ------
// Short messages that disappear by themselves.
export const toasts = $state({ items: [] });

let seq = 0;

export function toast(msg, { type = 'info', action = null, ms = 4500 } = {}) {
  const id = ++seq;
  toasts.items.push({ id, msg, type, action });
  setTimeout(() => dismiss(id), action ? Math.max(ms, 7000) : ms);
  return id;
}

export function dismiss(id) {
  const i = toasts.items.findIndex((t) => t.id === id);
  if (i >= 0) toasts.items.splice(i, 1);
}
