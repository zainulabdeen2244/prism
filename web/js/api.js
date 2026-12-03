// Thin wrapper around the PRISM backend.

async function request(method, url, body) {
  const res = await fetch(url, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    let message = `${res.status} ${res.statusText}`;
    try { message = (await res.json()).detail || message; } catch { /* not JSON */ }
    const err = new Error(typeof message === "string" ? message : JSON.stringify(message));
    err.status = res.status;
    throw err;
  }
  return res.json();
}

const p = (id) => `/api/projects/${id}`;
const c = (id) => `/api/chats/${id}`;
const q = (path) => `?path=${encodeURIComponent(path)}`;

function toBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",", 2)[1] || "");
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}

export const api = {
  config: () => request("GET", "/api/config"),

  // projects and chats (the sidebar)
  projects: () => request("GET", "/api/projects"),
  createProject: (name) => request("POST", "/api/projects", { name }),
  renameProject: (id, name) => request("PATCH", p(id), { name }),
  deleteProject: (id) => request("DELETE", p(id)),
  createChat: (projectId) => request("POST", `${p(projectId)}/chats`),
  renameChat: (id, title) => request("PATCH", c(id), { title }),
  deleteChat: (id) => request("DELETE", c(id)),
  downloadUrl: (projectId) => `${p(projectId)}/download`,
  versions: (projectId) => request("GET", `${p(projectId)}/versions`),
  restoreVersion: (projectId, n) => request("POST", `${p(projectId)}/versions/${n}/restore`),
  usage: () => request("GET", "/api/usage"),

  // project files
  files: (id) => request("GET", `${p(id)}/files`),
  tree: (id) => request("GET", `${p(id)}/tree`),
  newFolder: (id, path) => request("POST", `${p(id)}/folder`, { path }),
  move: (id, path, to) => request("POST", `${p(id)}/move`, { path, to }),
  deleteFolder: (id, path) => request("DELETE", `${p(id)}/folder${q(path)}`),
  readFile: (id, path) => request("GET", `${p(id)}/file${q(path)}`),
  saveFile: (id, path, content) => request("PUT", `${p(id)}/file`, { path, content }),
  deleteFile: (id, path) => request("DELETE", `${p(id)}/file${q(path)}`),
  async attach(projectId, files) {
    const payload = await Promise.all(files.map(async (f) => ({ name: f.name, data: await toBase64(f) })));
    return request("POST", `${p(projectId)}/attachments`, { files: payload });
  },

  // one chat
  messages: (id) => request("GET", `${c(id)}/messages`),
  status: (id) => request("GET", `${c(id)}/status`),
  stop: (id) => request("POST", `${c(id)}/stop`),
  interrupt: (id, message, attachments, urgent) => request("POST", `${c(id)}/interrupt`, { message, attachments, urgent }),
  cancelInterrupt: (id, interruptId) => request("POST", `${c(id)}/interrupt/cancel`, { id: interruptId }),
  approve: (id, approvalId, approved) => request("POST", `${c(id)}/approve`, { approval_id: approvalId, approved }),

  clearCache: () => request("DELETE", "/api/cache"),

  /** Starts an agent turn and yields its events. `options` = the user's settings for this request. */
  async *chat(id, message, attachments, options = {}) {
    const res = await fetch(`${c(id)}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, attachments, ...options }),
    });
    if (!res.ok) {
      let detail = res.statusText;
      try { detail = (await res.json()).detail || detail; } catch { /* not JSON */ }
      const err = new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
      err.status = res.status;
      throw err;
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let nl;
      while ((nl = buffer.indexOf("\n")) >= 0) {
        const line = buffer.slice(0, nl).trim();
        buffer = buffer.slice(nl + 1);
        if (line) yield JSON.parse(line);
      }
    }
  },
};
