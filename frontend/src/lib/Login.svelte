<script>
  // ------ [LOGIN] ------
  // Checks the credentials and flies the camera into the city before entering.
  import { onMount } from 'svelte';
  import { fade } from 'svelte/transition';
  import Scene from './Scene.svelte';
  import { APP_NAME } from './brand.js';
  import { errorText } from './api.js';
  import { doLogin } from './session.svelte.js';

  let { onenter } = $props();

  let user = $state('');
  let pass = $state('');
  let err = $state('');
  let busy = $state(false);
  let booting = $state(false);
  let userInput = $state();
  let passInput = $state();

  onMount(() => userInput?.focus());

  async function start(e) {
    e.preventDefault();
    if (busy || !user.trim() || !pass) return;
    busy = true;
    err = '';
    try {
      await doLogin(user.trim(), pass);
    } catch (ex) {
      err = errorText(ex);
      pass = '';
      busy = false;
      passInput?.focus();
      return;
    }

    booting = true;
    setTimeout(onenter, 1100);
  }
</script>

<div class="login" in:fade={{ duration: 300 }}>
  <div class="city"><Scene place="login" dive={booting} /></div>
  <form class:gone={booting} onsubmit={start}>
    <h1>{APP_NAME}</h1>
    <label>Username<input class="input" bind:this={userInput} bind:value={user} autocomplete="username" required /></label>
    <label>Password<input class="input" type="password" bind:this={passInput} bind:value={pass} oninput={() => (err = '')} autocomplete="current-password" required /></label>
    <button class="btn main" type="submit" disabled={busy}>{busy ? 'Checking…' : 'Sign in'}</button>
    <p class="err" role="alert">{err}</p>
  </form>
</div>

<style>
  .login { position: relative; height: 100vh; height: 100dvh; display: grid; place-items: center; padding: 1rem; }
  .city { position: absolute; inset: 0; pointer-events: none; }
  form { position: relative; width: 100%; max-width: 400px; display: flex; flex-direction: column; gap: 1rem; padding: 1.8rem; background: rgba(3, 19, 17, 0.92); border: 1px solid var(--mint); transition: opacity 0.25s; }
  form.gone { opacity: 0; }
  h1 { margin: 0 0 0.4rem; font-weight: 600; font-size: 2.6rem; line-height: 1; letter-spacing: -0.05em; color: var(--white); }
  .input { margin-top: 0.3rem; font-size: 1.1rem; }
  .btn { padding: 0.8rem; font-size: 1.05rem; }
  .err { margin: 0; min-height: 1.45em; }
</style>
