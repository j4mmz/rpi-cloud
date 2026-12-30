<script>
  // ------ [EXPLORER] ------
  // Main panel. The list on the left offers every action and shares its selection with the city.
  import { onMount } from 'svelte';
  import { fade } from 'svelte/transition';
  import Modal from './Modal.svelte';
  import Scene from './Scene.svelte';
  import Meter from './Meter.svelte';
  import { APP_NAME } from './brand.js';
  import { session } from './session.svelte.js';
  import UploadQueue from './UploadQueue.svelte';
  import {
    fs, load, listEntries, enter, goTo, setSort, selectRow, selectAll, createFolder, renameItem,
    trashItems, restoreItem, emptyTrash, moveItems, listFolders, loadTrash
  } from './files.svelte.js';
  import { typeLabel } from './filetypes.js';
  import { fmtSize, fmtDate } from './format.js';
  import { toast } from './toasts.svelte.js';
  import { addFiles } from './uploads.svelte.js';
  import { downloadItems } from './downloads.js';
  import { errorText } from './api.js';
  import { raiseAlarm } from './alarm.svelte.js';

  onMount(load);

  onMount(() => {
    const mq = matchMedia('(min-width: 1001px)');
    const set = () => (wide = mq.matches);
    set();
    mq.addEventListener('change', set);
    return () => mq.removeEventListener('change', set);
  });

  // ------ [DERIVED STATE] ------
  // Visible entries, selection and totals.
  const entries = $derived(listEntries(fs.query, fs.sort));
  const names = $derived(entries.map((e) => e.name));
  const selected = $derived(entries.filter((e) => fs.selection.includes(e.name)));
  const totalSize = $derived(entries.reduce((a, e) => a + (e.dir ? 0 : e.size), 0));
  const pathKey = $derived(fs.path.join('/'));
  const allSelected = $derived(entries.length > 0 && fs.selection.length === entries.length);

  // ------ [DIALOG STATE] ------
  // Rename, context menu, new folder, move and trash.
  let picker;
  let renaming = $state(null);
  let renameVal = $state('');
  let menu = $state(null);

  let folderOpen = $state(false);
  let folderName = $state('');
  let folderErr = $state('');

  let moveNames = $state(null);
  let moveDir = $state([]);
  let moveFolders = $state([]);
  let moveErr = $state('');
  const moveSame = $derived(moveDir.join('/') === fs.path.join('/'));

  let trashOpen = $state(false);

  let hover = $state(null);
  let wide = $state(true);
  const inset = $derived(wide ? { left: 590, right: 130, top: 90, bottom: 60 } : { left: 10, right: 10, top: 40, bottom: 20 });

  const plural = (n) => `${n} ${n === 1 ? 'item' : 'items'}`;

  // ------ [OPEN, DOWNLOAD AND DELETE] ------
  // Deleting offers an undo action.
  function openEntry(e) {
    if (e.dir) enter(e.name);
    else download([e.name]);
  }

  function download(list) {
    downloadItems(fs.path, entries.filter((e) => list.includes(e.name)));
  }

  async function remove(list) {
    const r = await trashItems(list);
    if (r.error) {
      toast(r.error, { type: 'error' });
      return;
    }
    toast(`${plural(r.items.length)} moved to the trash`, {
      action: {
        label: 'Undo',
        fn: async () => {
          for (const i of r.items) {
            const err = await restoreItem(i.id);
            if (err) toast(err, { type: 'error' });
          }
        }
      }
    });
  }

  // ------ [RENAME] ------
  // The field selects the name without its extension.
  function startRename(name) {
    renaming = name;
    renameVal = name;
  }

  async function commitRename(cancelOnError = false) {
    if (renaming === null) return;
    const old = renaming;
    const val = renameVal;
    renaming = null;
    if (val.trim() === old) return;
    const err = await renameItem(old, val);
    if (err) {
      toast(err, { type: 'error' });
      if (!cancelOnError) {
        renaming = old;
        renameVal = val;
      }
    }
  }

  function focusStem(node) {
    node.focus();
    const dot = node.value.lastIndexOf('.');
    node.setSelectionRange(0, dot > 0 ? dot : node.value.length);
  }

  function focusIt(node) {
    node.focus();
  }

  // ------ [NEW FOLDER] ------
  // Creates the folder and shows the error inside the dialog.
  async function submitFolder(e) {
    e.preventDefault();
    const err = await createFolder(folderName);
    if (err) {
      folderErr = err;
      return;
    }
    toast(`folder created: ${folderName.trim()}`);
    folderOpen = false;
  }

  // ------ [MOVE] ------
  // Walks the folders to choose a destination; the items being moved are hidden.
  async function refreshMove() {
    try {
      const hide = moveSame ? moveNames : [];
      moveFolders = (await listFolders(moveDir)).filter((n) => !hide.includes(n));
    } catch (e) {
      moveErr = errorText(e);
    }
  }

  function openMove(list) {
    moveNames = list;
    moveDir = [...fs.path];
    moveErr = '';
    refreshMove();
  }

  function moveTo(depth) {
    moveDir = moveDir.slice(0, depth);
    moveErr = '';
    refreshMove();
  }

  function moveInto(name) {
    moveDir = [...moveDir, name];
    moveErr = '';
    refreshMove();
  }

  async function submitMove() {
    const err = await moveItems(moveNames, moveDir);
    if (err) {
      moveErr = err;
      return;
    }
    toast(`moved to /${moveDir.join('/')}`);
    moveNames = null;
  }

  // ------ [TRASH] ------
  // Restores items one by one and asks before emptying.
  function openTrash() {
    trashOpen = true;
    loadTrash();
  }

  async function restoreOne(t) {
    const err = await restoreItem(t.id);
    toast(err ?? `restored: ${t.name}`, err ? { type: 'error' } : {});
  }

  async function doEmptyTrash() {
    const err = await emptyTrash();
    toast(err ?? 'trash emptied', err ? { type: 'error' } : {});
  }

  function askEmptyTrash() {
    raiseAlarm({
      title: 'permanent deletion',
      msg: `trash contents that will be deleted forever: ${plural(fs.trash.length)}. this cannot be undone.`,
      confirm: { label: 'Delete forever', fn: doEmptyTrash }
    });
  }

  // ------ [UPLOAD AND CONTEXT MENU] ------
  // Queues the chosen files and places the menu inside the window.
  function onPick(e) {
    const files = [...e.currentTarget.files];
    if (!files.length) return;
    addFiles(files, fs.path);
    toast(files.length === 1 ? 'uploading 1 file' : `uploading ${files.length} files`);
    e.currentTarget.value = '';
  }

  function openMenu(ev, ent) {
    ev.preventDefault();
    ev.stopPropagation();
    if (!fs.selection.includes(ent.name)) {
      fs.selection = [ent.name];
      fs.anchor = ent.name;
    }
    menu = {
      x: Math.min(ev.clientX, window.innerWidth - 260),
      y: Math.min(ev.clientY, window.innerHeight - 250),
      names: [...fs.selection]
    };
  }

  function menuDo(fn) {
    const list = menu.names;
    menu = null;
    fn(list);
  }

  // ------ [ROW SELECTION] ------
  // Mouse and keyboard, keeping the selected row in view.
  const byName = (name) => entries.find((e) => e.name === name);
  const pick = (name, ev) => selectRow(name, { ctrl: ev.ctrlKey || ev.metaKey, shift: ev.shiftKey }, names);

  function follow(node, on) {
    const update = (v) => v && node.scrollIntoView({ block: 'nearest' });
    update(on);
    return { update };
  }

  function rowKey(ev, e) {
    if (ev.target !== ev.currentTarget) return;
    if (ev.key === 'Enter') openEntry(e);
    if (ev.key === ' ') {
      ev.preventDefault();
      selectRow(e.name, { ctrl: ev.ctrlKey, shift: ev.shiftKey }, names);
    }
  }
</script>

<svelte:window onclick={() => (menu = null)} onkeydown={(e) => e.key === 'Escape' && (menu = null)} />

{#snippet th(key, label, cls = '')}
  <button class="th {cls}" onclick={() => setSort(key)} title="sort by {label.toLowerCase()}">
    {label}{fs.sort.key === key ? (fs.sort.dir === 1 ? ' ↑' : ' ↓') : ''}
  </button>
{/snippet}

<!-- ------ [CITY] ------
     Isometric view of the same entries. -->
<div class="city">
  <Scene
    items={entries}
    place="/{pathKey}"
    selected={fs.selection}
    {hover}
    {inset}
    onhover={(n) => (hover = n)}
    onpick={pick}
    onopen={(n) => openEntry(byName(n))}
    onmenu={(ev, n) => openMenu(ev, byName(n))}
    onclear={() => (fs.selection = [])}
  />
</div>

<!-- ------ [PANEL] ------
     Path, actions, search and table. -->
<section class="panel">
  <h1>{APP_NAME} <span class="raw">- {session.user}</span></h1>
  <nav class="raw" aria-label="Path">
    <button onclick={() => goTo(-1)}>/home</button>{#each fs.path as seg, i (i + seg)}<button onclick={() => goTo(i)}>/{seg}</button>{/each}
  </nav>

  <div class="acts">
    <input bind:this={picker} type="file" multiple hidden onchange={onPick} />
    <button class="btn main" onclick={() => picker.click()}>Upload</button>
    <button class="btn" onclick={() => { folderName = ''; folderErr = ''; folderOpen = true; }}>New folder</button>
    <button class="btn" onclick={openTrash}>Trash</button>
    <button class="btn" disabled={!selected.length} onclick={() => openMove([...fs.selection])}>Move</button>
    <button class="btn" disabled={!selected.length} onclick={() => remove([...fs.selection])}>Delete</button>
  </div>

  <input class="input" placeholder="search this folder" bind:value={fs.query} aria-label="Search this folder" />

  <div class="table" role="table" aria-label="Files">
    <div class="thead" role="row">
      <button class="chk" class:on={allSelected} onclick={() => selectAll(names)} title="select all" aria-label="Select all"></button>
      {@render th('name', 'Name')}
      {@render th('size', 'Size', 'right')}
      {@render th('mtime', 'Date', 'right')}
      <span></span>
    </div>
    <div class="rows">
      {#each entries as e (e.name)}
        {@const sel = fs.selection.includes(e.name)}
        <div
          class="row"
          class:sel
          class:hov={hover === e.name}
          role="row"
          tabindex="0"
          use:follow={sel}
          onpointerenter={() => (hover = e.name)}
          onpointerleave={() => (hover = null)}
          onclick={(ev) => pick(e.name, ev)}
          ondblclick={() => openEntry(e)}
          oncontextmenu={(ev) => openMenu(ev, e)}
          onkeydown={(ev) => rowKey(ev, e)}
        >
          <button
            class="chk"
            class:on={sel}
            onclick={(ev) => { ev.stopPropagation(); selectRow(e.name, { ctrl: true }, names); }}
            ondblclick={(ev) => ev.stopPropagation()}
            aria-label="Select {e.name}"
          ></button>
          {#if renaming === e.name}
            <input
              class="input rename"
              bind:value={renameVal}
              use:focusStem
              aria-label="New name"
              onclick={(ev) => ev.stopPropagation()}
              ondblclick={(ev) => ev.stopPropagation()}
              onkeydown={(ev) => {
                ev.stopPropagation();
                if (ev.key === 'Enter') commitRename();
                if (ev.key === 'Escape') renaming = null;
              }}
              onblur={() => commitRename(true)}
            />
          {:else}
            <span class="name" class:dir={e.dir}><span class="nm raw" title={typeLabel(e)}>{e.name}</span>{e.dir ? '/' : ''}</span>
          {/if}
          <span class="right">{e.dir ? `${e.count} ${e.count === 1 ? 'item' : 'items'}` : fmtSize(e.size)}</span>
          <span class="right">{fmtDate(e.mtime).slice(0, 8)}</span>
          <button class="more" onclick={(ev) => openMenu(ev, e)} title="actions" aria-label="Actions for {e.name}">…</button>
        </div>
      {/each}
      {#if !entries.length && !fs.loading}
        <p class="empty">{fs.error ? fs.error : fs.query ? 'No file matches the search.' : 'Empty folder. Press Upload to raise the first tower.'}</p>
      {/if}
    </div>
    <div class="foot">
      <span>{plural(entries.length)}{selected.length ? `, ${selected.length} selected` : ''}</span>
      <span>{fmtSize(selected.length ? selected.reduce((a, e) => a + e.size, 0) : totalSize)}</span>
    </div>
  </div>

  <UploadQueue />
  <Meter />
</section>

<!-- ------ [CONTEXT MENU] ------
     Actions on the selection. -->
{#if menu}
  <div class="ctx" style="left:{menu.x}px; top:{menu.y}px" onclick={(e) => e.stopPropagation()} role="menu" tabindex="-1">
    <button role="menuitem" onclick={() => menuDo(download)}>Download</button>
    {#if menu.names.length === 1}<button role="menuitem" onclick={() => menuDo(([n]) => startRename(n))}>Rename</button>{/if}
    <button role="menuitem" onclick={() => menuDo(openMove)}>Move to another folder</button>
    <button role="menuitem" onclick={() => menuDo(remove)}>Delete</button>
  </div>
{/if}

<!-- ------ [DIALOGS] ------
     New folder, move and trash. -->
{#if folderOpen}
  <Modal title="new folder" onclose={() => (folderOpen = false)}>
    <div>
      <form id="folder-form" onsubmit={submitFolder}>
        <label>Name<input class="input" bind:value={folderName} use:focusIt autocomplete="off" /></label>
        {#if folderErr}<p class="err" role="alert">{folderErr}</p>{/if}
      </form>
    </div>
    {#snippet actions()}
      <button class="btn" onclick={() => (folderOpen = false)}>Cancel</button>
      <button class="btn main" type="submit" form="folder-form">Create</button>
    {/snippet}
  </Modal>
{/if}

{#if moveNames}
  <Modal title="move {moveNames.length === 1 ? moveNames[0] : plural(moveNames.length)}" onclose={() => (moveNames = null)}>
    <div>
      <div>
        <nav class="raw" aria-label="Destination">
          <button onclick={() => moveTo(0)}>/home</button>{#each moveDir as seg, i (i + seg)}<button onclick={() => moveTo(i + 1)}>/{seg}</button>{/each}
        </nav>
        <ul class="tree raw">
          {#each moveFolders as f (f)}
            <li><button onclick={() => moveInto(f)}>{f}/</button></li>
          {:else}
            <li>no more folders inside</li>
          {/each}
        </ul>
        {#if moveErr}<p class="err" role="alert">{moveErr}</p>{/if}
      </div>
    </div>
    {#snippet actions()}
      <button class="btn" onclick={() => (moveNames = null)}>Cancel</button>
      <button class="btn main" disabled={moveSame} onclick={submitMove}>Move here</button>
    {/snippet}
  </Modal>
{/if}

{#if trashOpen}
  <Modal title="trash" width={660} onclose={() => (trashOpen = false)}>
    <div>
      <div>
        <ul class="trash">
          {#each fs.trash as t (t.id)}
            <li>
              <span class="nm raw">{t.name}{t.is_dir ? '/' : ''}</span>
              <span class="from raw">/{t.from_dir}</span>
              <button class="btn" onclick={() => restoreOne(t)}>Restore</button>
            </li>
          {:else}
            <li class="none">The trash is empty</li>
          {/each}
        </ul>
      </div>
    </div>
    {#snippet actions()}
      <button class="btn hot" title="empty the trash" disabled={!fs.trash.length} onclick={askEmptyTrash}>Empty</button>
      <button class="btn" onclick={() => (trashOpen = false)}>Close</button>
    {/snippet}
  </Modal>
{/if}

<style>
  .city { position: absolute; inset: 0; }

  .panel { position: absolute; z-index: 1; left: 36px; top: 28px; bottom: 30px; width: 510px; display: flex; flex-direction: column; gap: 0.9rem; pointer-events: none; }
  .panel > :global(*) { pointer-events: auto; }

  h1 { margin: 0; align-self: flex-start; font-weight: 600; font-size: 2.3rem; line-height: 1; letter-spacing: -0.05em; color: var(--white); overflow-wrap: anywhere; }
  h1 span { color: var(--dim); }
  nav { align-self: flex-start; display: flex; flex-wrap: wrap; margin-top: -0.4rem; font-size: 1.05rem; }
  nav button { padding: 0; background: none; border: 0; color: var(--dim); text-align: left; overflow-wrap: anywhere; cursor: pointer; }
  nav button:hover, nav button:last-child { color: var(--white); }
  .acts { align-self: flex-start; display: flex; flex-wrap: wrap; gap: 0.4rem; }
  .acts .btn { padding-inline: 0.72rem; }

  .table { flex: 0 1 auto; min-height: 120px; margin-bottom: auto; display: flex; flex-direction: column; background: var(--glass); }
  .thead, .row { display: grid; grid-template-columns: 16px minmax(0, 1fr) 92px 86px 22px; align-items: center; column-gap: 0.7rem; padding: 0 0.7rem; }
  .thead { flex: 0 0 auto; height: 36px; border-block: 1px solid var(--teal); }
  .th { padding: 0; background: none; border: 0; color: var(--dim); text-align: left; white-space: nowrap; cursor: pointer; }
  .th:hover { color: var(--white); }
  .right { text-align: right; }

  .rows { flex: 0 1 auto; min-height: 0; overflow: auto; }
  .row { height: 38px; border-bottom: 1px solid var(--line); cursor: default; user-select: none; }
  .row .right { color: var(--dim); font-size: 0.92rem; white-space: nowrap; }
  .row.hov { background: rgba(168, 240, 214, 0.16); }
  .row.sel { background: var(--hot); color: var(--hot-ink); font-weight: 600; }
  .row.sel :is(.right, .name) { color: var(--hot-ink); }
  .row:focus-visible { outline-offset: -2px; }

  .name { min-width: 0; display: flex; color: var(--white); }
  .name.dir { color: var(--cyan); }
  .nm { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .rename { padding: 0.1rem 0.4rem; background: var(--bg); color: var(--white); font-weight: 400; }

  .chk { position: relative; width: 15px; height: 15px; padding: 0; background: none; border: 1px solid currentColor; cursor: pointer; }
  .chk.on::after { content: ''; position: absolute; inset: 2px; background: currentColor; }
  .more { padding: 0.2rem 0; background: none; border: 0; font-weight: 600; cursor: pointer; opacity: 0; }
  .row.hov .more, .row.sel .more, .more:focus-visible { opacity: 1; }

  .empty { margin: 0; padding: 1rem 0.7rem; }
  .foot { flex: 0 0 auto; display: flex; justify-content: space-between; padding: 0.45rem 0.7rem; color: var(--dim); }

  .ctx { position: fixed; z-index: 7000; width: 250px; padding: 4px; background: #04201c; border: 1px solid var(--mint); }
  .ctx button { display: block; width: 100%; padding: 0.45rem 0.7rem; background: none; border: 0; text-align: left; cursor: pointer; }
  .ctx button:hover, .ctx button:focus-visible { background: var(--mint); color: #03211b; outline: none; }

  form .input { margin-top: 0.3rem; }
  .tree, .trash { list-style: none; margin: 0; padding: 0; max-height: 300px; overflow: auto; }
  .tree { margin-top: 0.6rem; border-top: 1px solid var(--teal); min-height: 110px; padding-top: 0.4rem; }
  .tree button { width: 100%; padding: 0.35rem 0.4rem; background: none; border: 0; color: var(--cyan); text-align: left; cursor: pointer; }
  .tree button:hover { background: var(--mint); color: #03211b; }
  .trash li { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 0.5fr) auto; align-items: center; gap: 0.8rem; padding: 0.4rem 0; border-bottom: 1px solid var(--line); }
  .trash li.none { display: block; }
  .from { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--dim); }

  @media (max-width: 1000px) {
    .city { position: relative; inset: auto; height: 38vh; margin: 0 -0.9rem; }
    .panel { position: static; width: auto; }
    .more { opacity: 1; }
  }

  @media (max-width: 600px) {
    .thead, .row { grid-template-columns: 16px minmax(0, 1fr) 86px 22px; }
    .thead > :nth-child(4), .row > :nth-child(4) { display: none; }
    .from { display: none; }
    .trash li { grid-template-columns: minmax(0, 1fr) auto; }
  }
</style>
