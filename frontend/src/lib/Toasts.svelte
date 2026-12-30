<script>
  // ------ [NOTICES] ------
  // Short messages that may carry an action, such as undo.
  import { fly } from 'svelte/transition';
  import { toasts, dismiss } from './toasts.svelte.js';
</script>

<div class="stack" aria-live="polite">
  {#each toasts.items as t (t.id)}
    <div class="toast {t.type}" in:fly={{ y: 20, duration: 180 }} out:fly={{ y: 20, duration: 140 }}>
      <span class="raw">{t.msg}</span>
      {#if t.action}
        <button
          onclick={() => {
            t.action.fn();
            dismiss(t.id);
          }}>{t.action.label}</button
        >
      {/if}
    </div>
  {/each}
</div>

<style>
  .stack { position: fixed; right: 36px; bottom: 34px; z-index: 9500; display: flex; flex-direction: column; align-items: flex-end; gap: 0.5rem; max-width: calc(100vw - 2rem); }
  .toast { display: flex; align-items: center; gap: 1rem; max-width: 520px; padding: 0.65rem 1rem; background: var(--mint); color: #03211b; font-weight: 600; }
  .toast.error { background: var(--hot); color: var(--hot-ink); }
  span { overflow-wrap: anywhere; }
  button { flex: 0 0 auto; padding: 0.25rem 0.7rem; border: 0; background: #03211b; color: var(--mint); font-weight: 600; cursor: pointer; }
</style>
