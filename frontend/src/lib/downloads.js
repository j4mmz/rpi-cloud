// ------ [DOWNLOADS] ------
// A hidden frame downloads without loading the file in memory. Several items or a folder become a ZIP.
function trigger(href) {
  const frame = document.createElement('iframe');
  frame.style.display = 'none';
  frame.src = href;
  document.body.appendChild(frame);
  setTimeout(() => frame.remove(), 60000);
}

export function downloadItems(dirPath, items) {
  if (!items.length) return;
  if (items.length === 1 && !items[0].dir) {
    trigger(`/api/download?${new URLSearchParams({ path: [...dirPath, items[0].name].join('/') })}`);
    return;
  }
  const params = new URLSearchParams({ dir: dirPath.join('/') });
  items.forEach((i) => params.append('names', i.name));
  trigger(`/api/archive?${params}`);
}

// ------ [LINKS] ------
// Addresses for previews.
export const rawUrl = (path) => `/api/raw?${new URLSearchParams({ path })}`;
export const textUrl = (path) => `/api/text?${new URLSearchParams({ path })}`;
