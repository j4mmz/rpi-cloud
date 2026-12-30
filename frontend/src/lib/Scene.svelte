<script>
  // ------ [CITY VIEW] ------
  // Isometric city on a 2D canvas: a tower per file, a platform per folder. It is a mirror of the list and
  // only redraws when something changes.
  import { onMount } from 'svelte';

  let {
    items = [], place = '', selected = [], hover = null, dive = false, inset = { left: 0, right: 0, top: 0, bottom: 0 },
    onpick, onopen, onmenu, onhover, onclear
  } = $props();

  // ------ [SCALE AND STATE] ------
  // Size of the grid, camera, target of the camera and the towers being drawn.
  const STEP = 2.6;
  const SIZE = 1.6;
  const UX = 43;
  const UY = 21.5;
  const still = matchMedia('(prefers-reduced-motion: reduce)');

  let canvas = $state();
  let ctx;
  let W = 0;
  let H = 0;
  const cam = { x: 0, y: 0, z: 1 };
  let goal = { x: 0, y: 0, z: 1 };
  let raf = 0;
  let boxes = [];
  let grid = { cols: 1, rows: 1 };
  let panned = false;
  const born = new Map();
  let lastPlace = null;

  // ------ [TOWER LAYOUT] ------
  // Height grows with the logarithm of the size. The tallest towers go at the back so they hide nothing.
  const hash = (s) => {
    let h = 2166136261;
    for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619);
    return ((h ^ (h >>> 13)) >>> 0) / 4294967296;
  };

  const heightOf = (e) => (e.dir ? 12 : 22 + 30 * Math.log10(1 + e.size / 1024));

  function build(list, where) {
    const now = performance.now();
    const fresh = where !== lastPlace;
    if (fresh) born.clear();
    lastPlace = where;

    const cols = Math.max(1, Math.ceil(Math.sqrt(list.length)));
    const rows = Math.max(1, Math.ceil(list.length / cols));
    grid = { cols, rows };
    const [mi, mj] = [(cols - 1) / 2, (rows - 1) / 2];
    const slots = [];
    for (let i = 0; i < cols; i++) for (let j = 0; j < rows; j++) slots.push([i, j]);
    slots.sort((p, q) => p[0] + p[1] - q[0] - q[1] || p[0] - q[0]);
    const order = [...list].sort((a, b) => heightOf(b) - heightOf(a) || a.name.localeCompare(b.name));
    const names = new Set(list.map((e) => e.name));
    for (const k of born.keys()) if (!names.has(k)) born.delete(k);

    boxes = order.map((e, i) => {
      if (!born.has(e.name)) born.set(e.name, now + (fresh ? 120 + Math.min(i, 30) * 22 : 0));
      const [a, b] = slots[slots.length - order.length + i];
      return { e, a: (a - mi) * STEP, b: (b - mj) * STEP, h: heightOf(e) };
    });

    boxes.sort((p, q) => p.a + p.b - q.a - q.b);
  }

  // ------ [CAMERA] ------
  // Fits the city into the free area and moves aside when the card would cover the selected tower.
  const centre = () => ({ x: inset.left + (W - inset.left - inset.right) / 2, y: inset.top + (H - inset.top - inset.bottom) / 2 });

  function fit() {
    const span = ((grid.cols + grid.rows) / 2) * STEP;
    const tallest = Math.max(20, ...boxes.map((b) => b.h));
    const z = Math.min(1.15, (W - inset.left - inset.right) / (span * 2 * UX), (H - inset.top - inset.bottom) / (span * 2 * UY + tallest));
    goal = { x: 0, y: tallest * 0.3 * z, z: Math.max(0.3, z) };
    panned = false;
  }

  function project(a, b, h) {
    const c = centre();
    return [c.x + cam.x + (a - b) * UX * cam.z, c.y + cam.y + ((a + b) * UY - h) * cam.z];
  }

  function reveal(name) {
    const box = boxes.find((b) => b.e.name === name);
    if (!box || W < 1000) return;
    const c = centre();
    const x = c.x + goal.x + (box.a - box.b) * UX * goal.z;
    const y = c.y + goal.y + ((box.a + box.b) * UY - box.h) * goal.z;
    const pad = SIZE * UX * goal.z + 20;
    const dx = Math.min(0, W - 390 - pad - x) || Math.max(0, inset.left + pad - x);
    const dy = Math.max(0, 70 - y) || Math.min(0, H - 90 - y);
    goal = { ...goal, x: goal.x + dx, y: goal.y + dy };
  }

  // ------ [PAINTING] ------
  // Colours, faces and blocks.
  const SKIN = {
    file: { line: '#a8f0d6', top: '#2b6656', left: '#123f36', right: '#0b2d27' },
    dir: { line: '#5fd6d0', top: '#1f6468', left: '#0f4347', right: '#0a3033' },
    hot: { line: '#ff8a6b', top: '#e0482a', left: '#8c2a16', right: '#5c1a0d' }
  };

  function face(points, fill, line) {
    ctx.beginPath();
    points.forEach((p, i) => (i ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1])));
    ctx.closePath();
    ctx.fillStyle = fill;
    ctx.fill();
    ctx.strokeStyle = line;
    ctx.stroke();
  }

  function block(a, b, s, base, h, skin, bands = false) {
    const [T1, T2, T3, T4] = [[a, b], [a + s, b], [a + s, b + s], [a, b + s]].map(([p, q]) => project(p - SIZE / 2, q - SIZE / 2, base + h));
    const [, B2, B3, B4] = [[a, b], [a + s, b], [a + s, b + s], [a, b + s]].map(([p, q]) => project(p - SIZE / 2, q - SIZE / 2, base));
    face([T4, T3, B3, B4], skin.left, skin.line);
    face([T2, T3, B3, B2], skin.right, skin.line);
    face([T1, T2, T3, T4], skin.top, skin.line);
    if (!bands || cam.z < 0.45) return;
    ctx.globalAlpha = 0.32;
    ctx.beginPath();
    for (let y = 9; y < h; y += 9) {
      const d = y * cam.z;
      ctx.moveTo(T4[0], T4[1] + d);
      ctx.lineTo(T3[0], T3[1] + d);
      ctx.lineTo(T2[0], T2[1] + d);
    }
    ctx.stroke();
    ctx.globalAlpha = 1;
  }

  // ------ [FRAME] ------
  // Moves the camera towards its target, draws grid and towers, and asks for another frame only while
  // something moves.
  function growth(e, now) {
    if (still.matches) return 1;
    const t = Math.min(1, Math.max(0, (now - born.get(e.name)) / 420));
    return 1 - (1 - t) ** 3;
  }

  function draw(now) {
    raf = 0;
    if (!ctx) return;
    let moving = false;
    for (const k of ['x', 'y', 'z']) {
      const d = goal[k] - cam[k];
      if (still.matches || Math.abs(d) < (k === 'z' ? 0.002 : 0.4)) cam[k] = goal[k];
      else {
        cam[k] += d * (dive ? 0.07 : 0.2);
        moving = true;
      }
    }

    ctx.clearRect(0, 0, W, H);
    ctx.lineWidth = 1;
    ctx.strokeStyle = 'rgba(110, 240, 200, 0.11)';
    ctx.beginPath();
    const R = (grid.cols / 2 + 9) * STEP;
    for (let i = -R; i <= R + 0.01; i += STEP / 2) {
      for (const [p, q] of [[project(i, -R, 0), project(i, R, 0)], [project(-R, i, 0), project(R, i, 0)]]) {
        ctx.moveTo(p[0], p[1]);
        ctx.lineTo(q[0], q[1]);
      }
    }
    ctx.stroke();

    for (const box of boxes) {
      const { e, a, b } = box;
      const g = growth(e, now);
      if (g < 1) moving = true;
      const hot = selected.includes(e.name);
      const skin = hot ? SKIN.hot : e.dir ? SKIN.dir : SKIN.file;
      const lit = hover === e.name && !hot ? { ...skin, line: '#ffffff' } : skin;
      ctx.lineWidth = hot || lit !== skin ? 2 : 1.3;
      box.now = box.h * g;
      block(a, b, SIZE, 0, box.now, lit, !e.dir);
      if (e.dir) {
        const n = Math.min(e.count, 9);
        for (let i = 0; i < n; i++) {
          const r = hash(`${e.name}${i}`);
          block(a + 0.14 + (i % 3) * 0.48, b + 0.14 + Math.floor(i / 3) * 0.48, 0.36, box.now, (8 + r * 26) * g, lit);
        }
      }
    }
    labels();
    leader();
    if (moving) redraw();
  }

  // ------ [LABELS AND LEADER LINE] ------
  // Names that do not overlap, and the line that joins the selected tower to its card.
  function labels() {
    const rank = (b) => (selected.includes(b.e.name) ? 2 : hover === b.e.name ? 3 : 0);
    const used = [];
    ctx.font = "600 13px 'IBM Plex Mono', monospace";
    ctx.textAlign = 'center';
    for (const box of [...boxes].sort((p, q) => rank(q) - rank(p) || q.a + q.b - p.a - p.b)) {
      const name = box.e.name.length > 22 ? `${box.e.name.slice(0, 20)}…` : box.e.name;
      const [x, y] = project(box.a, box.b, (box.now ?? box.h) + (box.e.dir ? 34 : 0));
      const w = ctx.measureText(name).width + 12;
      const r = [x - w / 2, y - UY * SIZE * cam.z * 0.5 - 22, w, 20];
      const top = rank(box);
      if (!top && (cam.z < 0.5 || used.some((u) => r[0] < u[0] + u[2] + 4 && r[0] + w + 4 > u[0] && r[1] < u[1] + 23 && r[1] + 23 > u[1]))) continue;
      used.push(r);
      ctx.fillStyle = top === 2 ? '#ff5630' : top === 3 ? '#ffffff' : 'rgba(3, 19, 17, 0.88)';
      ctx.fillRect(...r);
      ctx.fillStyle = top ? '#180300' : box.e.dir ? '#8ff0ea' : '#d8fff1';
      ctx.fillText(name, x, r[1] + 14.5);
    }
  }

  function leader() {
    if (selected.length !== 1 || W < 1000) return;
    const box = boxes.find((b) => b.e.name === selected[0]);
    if (!box) return;
    const [x, y] = project(box.a + SIZE / 2, box.b - SIZE / 2, box.now ?? box.h);
    const px = W - 36 - 330;
    if (x > px - 24) return;
    ctx.strokeStyle = '#ff5630';
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(px - 24, 130);
    ctx.lineTo(px, 130);
    ctx.stroke();
  }

  function redraw() {
    raf ||= requestAnimationFrame(draw);
  }

  // ------ [MOUSE] ------
  // Finds the tower under the pointer; drag moves the view, the wheel zooms and the clicks reach the explorer.
  function inside(p, poly) {
    let hit = false;
    for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      const [xi, yi] = poly[i];
      const [xj, yj] = poly[j];
      if (yi > p[1] !== yj > p[1] && p[0] < ((xj - xi) * (p[1] - yi)) / (yj - yi) + xi) hit = !hit;
    }
    return hit;
  }

  function at(ev) {
    const r = canvas.getBoundingClientRect();
    const p = [ev.clientX - r.left, ev.clientY - r.top];
    const s = SIZE / 2;
    for (let i = boxes.length - 1; i >= 0; i--) {
      const { e, a, b, h } = boxes[i];
      const t = e.dir ? h + 20 : h;
      const outline = [project(a - s, b - s, t), project(a + s, b - s, t), project(a + s, b - s, 0), project(a + s, b + s, 0), project(a - s, b + s, 0), project(a - s, b + s, t)];
      if (inside(p, outline)) return e.name;
    }
    return null;
  }

  let drag = null;

  function down(ev) {
    if (ev.button !== 0 || ev.pointerType === 'touch') return;
    drag = { x: ev.clientX, y: ev.clientY, gx: goal.x, gy: goal.y, moved: false };
    canvas.setPointerCapture(ev.pointerId);
  }

  function move(ev) {
    if (!drag) return onhover?.(at(ev));
    const dx = ev.clientX - drag.x;
    const dy = ev.clientY - drag.y;
    if (Math.hypot(dx, dy) > 4) drag.moved = true;
    if (!drag.moved) return;
    panned = true;
    goal.x = cam.x = drag.gx + dx;
    goal.y = cam.y = drag.gy + dy;
    redraw();
  }

  function click(ev) {
    const moved = drag?.moved;
    drag = null;
    if (moved) return;
    const name = at(ev);
    if (name) onpick?.(name, ev);
    else onclear?.();
  }

  function wheel(ev) {
    ev.preventDefault();
    const z = Math.min(2.4, Math.max(0.3, goal.z * (ev.deltaY < 0 ? 1.15 : 1 / 1.15)));
    const r = canvas.getBoundingClientRect();
    const c = centre();
    const mx = ev.clientX - r.left - c.x;
    const my = ev.clientY - r.top - c.y;
    panned = true;
    goal = { x: mx - ((mx - goal.x) * z) / goal.z, y: my - ((my - goal.y) * z) / goal.z, z };
    redraw();
  }

  function open(ev) {
    const name = at(ev);
    if (name) onopen?.(name);
  }

  function menu(ev) {
    ev.preventDefault();
    const name = at(ev);
    if (name) onmenu?.(ev, name);
  }

  // ------ [LIFE CYCLE] ------
  // Adapts the canvas to its size and reacts to changes in files, selection and hover.
  onMount(() => {
    ctx = canvas.getContext('2d');
    canvas.addEventListener('wheel', wheel, { passive: false });
    const ro = new ResizeObserver(() => {
      const d = devicePixelRatio || 1;
      W = canvas.clientWidth;
      H = canvas.clientHeight;
      canvas.width = W * d;
      canvas.height = H * d;
      ctx.setTransform(d, 0, 0, d, 0, 0);
      fit();
      Object.assign(cam, goal);
      redraw();
    });
    ro.observe(canvas);
    document.fonts.load("600 13px 'IBM Plex Mono'").then(redraw);
    return () => {
      ro.disconnect();
      cancelAnimationFrame(raf);
      ctx = null;
    };
  });

  $effect(() => {
    const moved = place !== lastPlace;
    const { cols, rows } = grid;
    build(items, place);
    if (!ctx) return;
    if (moved) {
      fit();
      Object.assign(cam, goal, { z: goal.z * 0.72 });
    } else if (cols !== grid.cols || rows !== grid.rows) fit();
    redraw();
  });

  $effect(() => {
    if (selected.length === 1) reveal(selected[0]);
    else if (!selected.length && !panned && ctx && !dive) fit();
    redraw();
  });

  $effect(() => {
    void hover;
    redraw();
  });

  $effect(() => {
    if (!dive) return;
    goal = { x: 0, y: 260, z: 5 };
    redraw();
  });
</script>

<!-- ------ [MARKUP] ------
     Hidden from screen readers, because the list already offers everything. -->
<canvas
  bind:this={canvas}
  class:point={hover}
  aria-hidden="true"
  onpointerdown={down}
  onpointermove={move}
  onpointerleave={() => onhover?.(null)}
  onclick={click}
  ondblclick={open}
  oncontextmenu={menu}
></canvas>

<style>
  canvas { display: block; width: 100%; height: 100%; cursor: grab; }
  canvas:active { cursor: grabbing; }
  .point { cursor: pointer; }
</style>
