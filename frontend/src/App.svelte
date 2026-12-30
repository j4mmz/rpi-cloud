<script>
  // ------ [PHASES] ------
  // Moves between checking, login and app, and returns to login when the session expires.
  import { onMount } from 'svelte';
  import { fade } from 'svelte/transition';
  import Header from './lib/Header.svelte';
  import Login from './lib/Login.svelte';
  import Explorer from './lib/Explorer.svelte';
  import Preview from './lib/Preview.svelte';
  import LogDialog from './lib/LogDialog.svelte';
  import Alarm from './lib/Alarm.svelte';
  import Toasts from './lib/Toasts.svelte';
  import { setUnauthorizedHandler } from './lib/api.js';
  import { session, checkSession, doLogout } from './lib/session.svelte.js';
  import { connectLive, disconnectLive } from './lib/live.svelte.js';
  import { resetUsage } from './lib/usage.svelte.js';
  import { clearAlarm } from './lib/alarm.svelte.js';
  import { resetFiles } from './lib/files.svelte.js';
  import { resetLog } from './lib/activity.svelte.js';
  import { toast } from './lib/toasts.svelte.js';

  let phase = $state('checking');
  let logOpen = $state(false);

  function leave() {
    disconnectLive();
    resetFiles();
    resetLog();
    resetUsage();
    clearAlarm();
    logOpen = false;
    phase = 'login';
  }

  setUnauthorizedHandler(() => {
    if (phase !== 'app') return;
    leave();
    toast('your session has expired. sign in again.', { type: 'error' });
  });

  onMount(async () => {
    await checkSession();
    if (session.user) enter();
    else phase = 'login';
  });

  function enter() {
    connectLive();
    phase = 'app';
  }

  async function logout() {
    await doLogout();
    leave();
  }
</script>

<!-- ------ [LAYOUT] ------
     The explorer fills the screen; dialogs and messages go on top. -->
{#if phase === 'login'}
  <Login onenter={enter} />
{:else if phase === 'app'}
  <div class="app" in:fade={{ duration: 300 }}>
    <Explorer />
    <Header onlog={() => (logOpen = true)} onlogout={logout} />
    <Preview />
  </div>
  {#if logOpen}<LogDialog onclose={() => (logOpen = false)} />{/if}
{/if}

<Alarm />
<Toasts />

<style>
  .app { position: relative; height: 100vh; height: 100dvh; }

  @media (max-width: 1000px) {
    .app { height: auto; min-height: 100dvh; display: flex; flex-direction: column; gap: 1rem; padding: 0.9rem; }
  }
</style>
