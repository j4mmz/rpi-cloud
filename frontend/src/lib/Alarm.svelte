<script>
  // ------ [FULL-WIDTH ALERT] ------
  // Reserved for permanent deletion and lack of space. Escape cancels it before any other dialog reacts.
  import { fade } from 'svelte/transition';
  import { alarm, clearAlarm } from './alarm.svelte.js';

  function onKey(e) {
    if (!alarm.current || e.key !== 'Escape') return;
    e.stopPropagation();
    clearAlarm();
  }

  function accept() {
    const { confirm } = alarm.current;
    clearAlarm();
    confirm?.fn();
  }

  const focusIt = (node) => node.focus();
</script>

<svelte:window onkeydowncapture={onKey} />

{#if alarm.current}
  {@const a = alarm.current}
  <div class="overlay" transition:fade={{ duration: 100 }}>
    <div class="box" role="alertdialog" aria-modal="true" aria-label={a.title}>
      <h2>{a.title}</h2>
      <p class="raw">{a.msg}</p>
      <div class="acts">
        {#if a.confirm}
          <button class="btn keep" use:focusIt onclick={clearAlarm}>Cancel</button>
          <button class="btn go" onclick={accept}>{a.confirm.label}</button>
        {:else}
          <button class="btn keep" use:focusIt onclick={accept}>Got it</button>
        {/if}
      </div>
    </div>
  </div>
{/if}

<style>
  .overlay { position: fixed; inset: 0; z-index: 8500; display: flex; align-items: center; background: rgba(20, 3, 0, 0.8); }
  .box { width: 100%; padding: 2.6rem max(1.2rem, calc(50vw - 420px)); background: var(--hot); color: var(--hot-ink); }
  h2 { margin: 0 0 0.6rem; font-weight: 600; font-size: clamp(2rem, 5vw, 3.6rem); line-height: 1; letter-spacing: -0.04em; }
  p { margin: 0; font-size: 1.1rem; overflow-wrap: anywhere; }
  .acts { display: flex; flex-wrap: wrap; gap: 0.7rem; margin-top: 1.5rem; }
  .keep { border-color: var(--hot-ink); background: var(--hot-ink); color: #ffd3c7; }
  .go { border: 2px solid var(--hot-ink); background: none; color: var(--hot-ink); }
</style>
