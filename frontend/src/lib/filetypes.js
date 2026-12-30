// ------ [FILE TYPES] ------
// Groups extensions into categories to choose the preview.
const CATEGORIES = {
  image: ['jpg', 'jpeg', 'png', 'gif', 'webp', 'svg', 'bmp'],
  video: ['mp4', 'mkv', 'avi', 'mov', 'webm'],
  audio: ['mp3', 'wav', 'flac', 'ogg', 'm4a'],
  pdf: ['pdf'],
  doc: ['doc', 'docx', 'odt'],
  sheet: ['xls', 'xlsx', 'csv', 'ods'],
  text: ['txt', 'md', 'log', 'json', 'yml', 'yaml', 'ini', 'conf'],
  code: ['py', 'js', 'ts', 'html', 'css', 'sh', 'sql', 'svelte'],
  archive: ['zip', 'rar', 'tar', 'gz', 'tgz', '7z']
};

export function category(ent) {
  if (ent.dir) return 'dir';
  for (const [cat, exts] of Object.entries(CATEGORIES)) {
    if (exts.includes(ent.ext)) return cat;
  }
  return 'other';
}

export const typeLabel = (ent) => (ent.dir ? 'folder' : ent.ext || 'file');
