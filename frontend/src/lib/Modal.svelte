<script>
  // ------ [DIALOG] ------
  // Generic window with a title, scrollable content and optional buttons. Closes with Escape or a click
  // outside.
  import { fade } from 'svelte/transition';

  let { title, onclose, width = 480, children, actions } = $props();
</script>

<svelte:window onkeydown={(e) => e.key === 'Escape' && onclose()} />

<div class="overlay" transition:fade={{ duration: 120 }} onclick={onclose}>
  <div class="dlg" style="max-width:{width}px" role="dialog" aria-modal="true" aria-label={title} tabindex="-1" onclick={(e) => e.stopPropagation()}>
    <h3 class="raw">{title}</h3>
    <div class="bd">{@render children?.()}</div>
    {#if actions}<div class="ft">{@render actions()}</div>{/if}
  </div>
</div>

<style>
  .overlay { position: fixed; inset: 0; z-index: 8000; display: flex; align-items: center; justify-content: center; padding: 1rem; background: rgba(1, 9, 8, 0.74); }
  .dlg { width: 100%; padding: 1.3rem 1.4rem; background: #04201c; border: 1px solid var(--mint); }
  h3 { margin: 0 0 1rem; font-weight: 600; font-size: 1.3rem; color: var(--white); overflow-wrap: anywhere; }
  .bd { max-height: 60vh; overflow: auto; }
  .ft { display: flex; justify-content: flex-end; align-items: center; flex-wrap: wrap; gap: 0.6rem; margin-top: 1.2rem; }
</style>
