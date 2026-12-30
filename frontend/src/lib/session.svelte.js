// ------ [SESSION STORE] ------
// Current user, sign in and sign out.
import { api } from './api.js';

export const session = $state({ user: null, ip: '', checking: true });

export async function checkSession() {
  try {
    const me = await api.get('/me');
    session.user = me.user;
    session.ip = me.ip;
  } catch {
    session.user = null;
  } finally {
    session.checking = false;
  }
}

export async function doLogin(username, password) {
  const r = await api.post('/login', { username, password });
  session.user = r.user;
  session.ip = r.ip;
}

export async function doLogout() {
  try {
    await api.post('/logout');
  } catch {}
  session.user = null;
}
