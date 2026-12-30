// ------ [API CLIENT] ------
// Requests with the anti-CSRF header, readable errors and a single handler for expired sessions.
export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

let onUnauthorized = () => {};
export const setUnauthorizedHandler = (fn) => (onUnauthorized = fn);
export const notifyUnauthorized = () => onUnauthorized();

async function request(path, { method = 'GET', json } = {}) {
  let res;
  try {
    res = await fetch(`/api${path}`, {
      method,
      credentials: 'same-origin',
      headers: {
        'X-Requested-With': 'mycloud',
        ...(json !== undefined ? { 'Content-Type': 'application/json' } : {})
      },
      body: json !== undefined ? JSON.stringify(json) : undefined
    });
  } catch {
    throw new ApiError(0, 'Cannot reach the server');
  }

  if (!res.ok) {
    if (res.status === 401 && path !== '/login') onUnauthorized();
    let message = res.statusText || `Error ${res.status}`;
    try {
      const body = await res.json();
      if (typeof body.detail === 'string') message = body.detail;
    } catch {}
    throw new ApiError(res.status, message);
  }
  return res.json();
}

export const api = {
  get: (path) => request(path),
  post: (path, json = {}) => request(path, { method: 'POST', json }),
  del: (path) => request(path, { method: 'DELETE' })
};

// ------ [ERROR TEXTS] ------
// Lower case, except whatever is quoted, because file names are case sensitive.
export const lower = (text) => text.replace(/"[^"]*"|[^"]+/g, (t) => (t[0] === '"' ? t : t.toLowerCase()));
export const errorText = (e) => (e instanceof ApiError ? lower(e.message) : 'unexpected error');
