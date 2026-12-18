const DEFAULT_PROD_API =
  typeof window !== 'undefined' && window.location.hostname.endsWith('.vercel.app')
    ? 'https://sanskrit-ner-annotation-app.onrender.com'
    : '';

const API_BASE = (import.meta.env.VITE_API_BASE_URL || DEFAULT_PROD_API).replace(/\/+$/, '');

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

export async function apiFetch(path, { method = 'GET', body, token, signal } = {}) {
  const headers = {
    Accept: 'application/json',
  };
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  const res = await fetch(`${API_BASE}${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
    signal,
  });

  const contentType = res.headers.get('content-type') || '';
  const data = contentType.includes('application/json') ? await res.json() : await res.text();

  if (!res.ok) {
    const detail =
      typeof data === 'object' && data !== null
        ? data.detail || data.message || `Request failed (${res.status})`
        : data || `Request failed (${res.status})`;
    throw new ApiError(res.status, detail);
  }

  return data;
}

export function withWorkspace(path, workspace) {
  if (!workspace) return path;
  const sep = path.includes('?') ? '&' : '?';
  return `${path}${sep}workspace=${encodeURIComponent(workspace)}`;
}

export async function downloadExportFile(format, workspace, token) {
  const endpoint = format === 'conll' ? '/api/export/verified.conll' : '/api/export/verified.csv';
  const url = `${API_BASE}${withWorkspace(endpoint, workspace || 'all')}`;
  const res = await fetch(url, {
    headers: {
      Authorization: `Bearer ${token}`,
    },
  });
  if (!res.ok) {
    let msg = `Export failed (${res.status})`;
    try {
      const errData = await res.json();
      msg = errData.detail || msg;
    } catch {
      // ignore non-json error
    }
    throw new ApiError(res.status, msg);
  }
  const blob = await res.blob();
  const ext = format === 'conll' ? 'conll' : 'csv';
  const filename = `sanskrit_ner_verified_${workspace || 'all'}.${ext}`;
  const objectUrl = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = objectUrl;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(objectUrl);
}
