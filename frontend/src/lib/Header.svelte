<script>
  // ------ [TOP BUTTONS] ------
  // Activity log, sign out and a notice while the connection is lost.
  import { live } from './live.svelte.js';

  let { onlog, onlogout } = $props();
</script>

<div class="top">
  {#if !live.connected}<span>Reconnecting…</span>{/if}
  <button class="btn" onclick={onlog} title="activity logs">logs</button>
  <button class="btn" onclick={onlogout} title="sign out">Log out</button>
</div>

<style>
  .top { position: absolute; z-index: 2; right: 36px; top: 28px; display: flex; align-items: center; gap: 0.6rem; }
  span { padding: 0.3rem 0.5rem; color: var(--hot); animation: blink 0.9s steps(1) infinite; }

  @media (max-width: 1000px) {
    .top { position: static; order: -1; justify-content: flex-end; flex-wrap: wrap; }
    span { margin-right: auto; padding-left: 0; }
  }
</style>
