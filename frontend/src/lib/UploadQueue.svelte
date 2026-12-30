<script>
  // ------ [UPLOAD QUEUE] ------
  // Progress of each upload and a button to cancel it.
  import { slide } from 'svelte/transition';
  import { uploads, cancelUpload } from './uploads.svelte.js';

  const pending = $derived(uploads.queue.filter((u) => u.state === 'up' || u.state === 'queued').length);
  const LABEL = { done: 'Done', cancelled: 'Cancelled', error: 'Error', queued: 'Queued' };
</script>

{#if uploads.queue.length}
  <div class="queue" transition:slide={{ duration: 160 }}>
    <div>{pending ? `Uploading, ${pending} left` : 'Upload finished'}</div>
    {#each uploads.queue as u (u.id)}
      <div class="item {u.state}" style="--p:{u.progress}%">
        <span class="name raw" title={u.error || u.name}>{u.name}{u.error ? `: ${u.error}` : ''}</span>
        <span>{LABEL[u.state] ?? `${Math.floor(u.progress)}%`}</span>
        <button disabled={u.state !== 'up' && u.state !== 'queued'} onclick={() => cancelUpload(u.id)} title="cancel upload" aria-label="Cancel upload of {u.name}">✕</button>
      </div>
    {/each}
  </div>
{/if}

<style>
  .queue { flex: 0 0 auto; max-height: 150px; overflow: auto; color: var(--dim); }
  .item { display: grid; grid-template-columns: minmax(0, 1fr) auto 24px; gap: 0.8rem; margin-top: 4px; padding: 0.3rem 0.6rem; color: var(--white); background: linear-gradient(90deg, rgba(88, 199, 166, 0.45) var(--p), var(--glass) var(--p)); }
  .item.error { background: #5c1a0d; }
  .name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  button { padding: 0; background: none; border: 0; cursor: pointer; }
  button:disabled { visibility: hidden; }
</style>
