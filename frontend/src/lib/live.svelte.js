// ------ [LIVE CONNECTION] ------
// WebSocket that reconnects waiting longer each time. When it closes, a request reveals whether the session
// has expired.
import { api } from './api.js';
import { pushLog } from './activity.svelte.js';
import { refreshUsageSoon } from './usage.svelte.js';

export const live = $state({ connected: false });

let ws;
let timer;
let retry = 0;
let stopped = true;

function open() {
  ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/api/ws`);

  ws.onmessage = (ev) => {
    const m = JSON.parse(ev.data);
    if (m.type === 'hello') {
      live.connected = true;
      retry = 0;
      refreshUsageSoon();
    } else if (m.type === 'log') {
      pushLog(m.entry);
      refreshUsageSoon();
    } else if (m.type === 'dirsize' && m.path === '') {
      refreshUsageSoon();
    }
  };

  ws.onclose = () => {
    live.connected = false;
    if (stopped) return;
    api.get('/me').catch(() => {});
    timer = setTimeout(() => !stopped && open(), Math.min(10000, 1000 * 2 ** retry++));
  };
}

export function connectLive() {
  if (!stopped) return;
  stopped = false;
  open();
}

export function disconnectLive() {
  stopped = true;
  clearTimeout(timer);
  ws?.close();
  live.connected = false;
}
