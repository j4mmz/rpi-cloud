<script>
  // ------ [STORAGE METER] ------
  // Free space, measured against the quota if there is one or against the disk otherwise.
  import { usage } from './usage.svelte.js';
  import { fmtSize } from './format.js';

  const pct = $derived(usage.total ? Math.min(100, (usage.used / usage.total) * 100) : 0);
</script>

<section class:crit={pct > 90} aria-label="Storage">
  <b>{usage.ready ? `${fmtSize(usage.free)} free` : 'Reading…'}</b>
  <div class="bar" role="progressbar" aria-valuenow={Math.round(pct)} aria-valuemin="0" aria-valuemax="100" aria-label="Used space"><i style="width:{pct}%"></i></div>
  <span>{usage.ready ? `${fmtSize(usage.used)} used of ${fmtSize(usage.total)}${usage.quota ? ' (quota)' : ''}` : ''}</span>
</section>

<style>
  section { flex: 0 0 auto; color: var(--dim); }
  b { display: block; font-weight: 600; font-size: 2.3rem; line-height: 1.1; color: var(--white); }
  .bar { height: 6px; margin: 0.6rem 0 0.4rem; background: rgba(120, 240, 200, 0.16); }
  i { display: block; height: 100%; background: var(--mint); transition: width 0.6s var(--ease); }
  .crit b { color: var(--hot); }
  .crit i { background: var(--hot); }
</style>
