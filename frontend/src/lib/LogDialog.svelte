<script>
  // ------ [ACTIVITY LOG] ------
  // Lists the latest actions. Labels are shown in lower case but file names keep theirs.
  import { onMount } from 'svelte';
  import Modal from './Modal.svelte';
  import { activity, KIND_LEVEL, loadLog } from './activity.svelte.js';
  import { fmtTime } from './format.js';

  let { onclose } = $props();

  onMount(loadLog);

  const NAMED = new Set(['UPLOAD', 'DOWNLOAD', 'MKDIR', 'RENAME', 'MOVE', 'DELETE', 'RESTORE']);
  const LABELS = /^TRASH( EMPTIED)?(?= · )|DELETED FOREVER$|(?<=^\d+ item\(s\) as )ZIP|(?<= · )[\d.]+ [KMGT]?B$/g;
  const message = (it) => (NAMED.has(it.kind) ? it.msg.replace(LABELS, (t) => t.toLowerCase()) : it.msg.toLowerCase());
</script>

<Modal title="logs" width={700} {onclose}>
  <ol>
    {#each activity.items as it (it.id)}
      <li class={KIND_LEVEL[it.kind] ?? 'cold'}>
        <span>{fmtTime(it.ts)}</span>
        <b>{it.kind}</b>
        <span class="m raw">{message(it)}<small>{it.user} @ {it.ip}</small></span>
      </li>
    {/each}
  </ol>
  {#snippet actions()}
    <span class="count">{activity.items.length} entries</span>
    <button class="btn" onclick={onclose}>Close</button>
  {/snippet}
</Modal>

<style>
  ol { list-style: none; margin: 0; padding: 0; }
  li { display: grid; grid-template-columns: 90px 120px 1fr; gap: 0.8rem; padding: 0.4rem 0; border-bottom: 1px solid var(--line); }
  b { font-weight: 600; }
  .m { overflow-wrap: anywhere; color: var(--white); }
  small { display: block; font-size: 0.88rem; color: var(--dim); }
  li.crit, li.crit .m { color: #ff8a6d; }
  li.warn b { color: var(--hot); }
  .count { margin-right: auto; color: var(--dim); }

  @media (max-width: 600px) {
    li { grid-template-columns: 90px 1fr; }
    .m { grid-column: 1 / 3; }
  }
</style>
