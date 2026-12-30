<script>
  // ------ [FILE CARD] ------
  // Preview and details of the current selection.
  import { fs, listEntries, pathOf } from './files.svelte.js';
  import { category, typeLabel } from './filetypes.js';
  import { fmtSize, fmtDate } from './format.js';
  import { downloadItems, rawUrl, textUrl } from './downloads.js';

  const sel = $derived(listEntries(fs.query, fs.sort).filter((e) => fs.selection.includes(e.name)));
  const one = $derived(sel.length === 1 ? sel[0] : null);
  const cat = $derived(one ? category(one) : null);
  const where = $derived(`/${fs.path.join('/')}`);
  const isText = $derived(one && (cat === 'text' || cat === 'code' || one.ext === 'csv'));
  const src = $derived(one && !one.dir ? rawUrl(pathOf(one.name)) : '');

  // ------ [TEXT PREVIEW] ------
  // Loads the beginning of text files and cancels the request if the selection changes.
  let text = $state(null);

  $effect(() => {
    text = null;
    if (!isText) return;
    const ctrl = new AbortController();
    fetch(textUrl(pathOf(one.name)), { credentials: 'same-origin', signal: ctrl.signal })
      .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
      .then((d) => (text = d))
      .catch(() => {
        if (!ctrl.signal.aborted) text = { text: '', failed: true };
      });
    return () => ctrl.abort();
  });
</script>

<!-- ------ [MARKUP] ------
     One viewer per type; several selected items show a summary. -->
{#if sel.length}
  <aside aria-label="Preview">
    {#if one}
      <div class="stage {cat}">
        {#if cat === 'image'}
          <img {src} alt="Preview of {one.name}" loading="lazy" />
        {:else if cat === 'video'}
          <video {src} controls preload="metadata"><track kind="captions" /></video>
        {:else if cat === 'audio'}
          <audio {src} controls preload="metadata"></audio>
        {:else if cat === 'pdf'}
          <iframe {src} title="PDF {one.name}"></iframe>
        {:else if isText && text === null}
          <span>Reading…</span>
        {:else if isText && !text.failed}
          <pre class="raw">{text.text}{text.truncated ? '\n…' : ''}</pre>
        {:else}
          <b class="ext raw">{one.dir ? '/' : `.${one.ext || '?'}`}</b>
        {/if}
      </div>
      <h2 class="raw">{one.name}</h2>
      <p>
        {one.dir ? `Folder with ${one.count} ${one.count === 1 ? 'item' : 'items'}` : `${fmtSize(one.size)}, ${typeLabel(one)}`}<br />
        {fmtDate(one.mtime)}, in <span class="raw">{where}</span>
      </p>
    {:else}
      <h2>{sel.length} items</h2>
      <p>{fmtSize(sel.reduce((a, e) => a + e.size, 0))} in total</p>
    {/if}
    <button class="btn hot" onclick={() => downloadItems(fs.path, sel)}>{one && !one.dir ? 'Download' : 'Download as ZIP'}</button>
  </aside>
{/if}

<style>
  aside { position: absolute; z-index: 2; right: 36px; top: 92px; width: 330px; max-height: calc(100% - 190px); overflow: auto; display: flex; flex-direction: column; padding: 14px; background: rgba(3, 19, 17, 0.92); border: 1px solid var(--hot); }

  .stage { flex: 0 0 auto; height: 200px; display: grid; place-items: center; background: #020c0b; overflow: hidden; }
  .stage.audio { height: 80px; }
  .stage.text, .stage.code, .stage.sheet, .stage.pdf { height: 270px; }
  .stage img, .stage video, .stage iframe { width: 100%; height: 100%; min-height: 0; border: 0; object-fit: contain; }
  .stage audio { width: 94%; height: 40px; }
  pre { width: 100%; height: 100%; margin: 0; padding: 0.7rem; overflow: auto; font: inherit; font-size: 0.8rem; white-space: pre-wrap; overflow-wrap: anywhere; }
  .ext { font-weight: 600; font-size: 3.6rem; line-height: 1; color: var(--teal); }

  h2 { margin: 0.8rem 0 0.2rem; font-weight: 600; font-size: 1.15rem; line-height: 1.3; color: #ff8a6d; overflow-wrap: anywhere; }
  p { margin: 0 0 0.9rem; overflow-wrap: anywhere; }
  .btn { flex: 0 0 auto; }

  @media (max-width: 1000px) {
    aside { position: static; width: auto; max-height: none; }
  }
</style>
