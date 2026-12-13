/**
 * NotZeka REST API Client
 */
const Api = (() => {
  async function request(url, options = {}) {
    const config = {
      headers: {
        "Content-Type": "application/json",
        ...(options.headers || {}),
      },
      ...options,
    };

    const res = await fetch(url, config);
    const text = await res.text();
    let data = {};
    if (text) {
      try {
        data = JSON.parse(text);
      } catch {
        data = { raw: text };
      }
    }

    if (!res.ok) {
      throw new Error(data.error || `Sunucu hatası (${res.status})`);
    }
    return data;
  }

  return {
    bootstrap: () => request("/api/bootstrap"),

    listNotes: ({ q = "", folderId = "", tag = "", view = "all" } = {}) => {
      const params = new URLSearchParams();
      if (q) params.set("q", q);
      if (folderId) params.set("folder_id", folderId);
      if (tag) params.set("tag", tag);
      if (view) params.set("view", view);
      return request(`/api/notes?${params.toString()}`);
    },

    getNote: (id) => request(`/api/notes/${encodeURIComponent(id)}`),

    createNote: (payload) =>
      request("/api/notes", {
        method: "POST",
        body: JSON.stringify(payload),
      }),

    updateNote: (id, payload) =>
      request(`/api/notes/${encodeURIComponent(id)}`, {
        method: "PUT",
        body: JSON.stringify(payload),
      }),

    deleteNote: (id, permanent = false) =>
      request(
        `/api/notes/${encodeURIComponent(id)}?permanent=${permanent ? "true" : "false"}`,
        { method: "DELETE" }
      ),

    createFolder: (name, color) =>
      request("/api/folders", {
        method: "POST",
        body: JSON.stringify({ name, color }),
      }),

    deleteFolder: (id) =>
      request(`/api/folders/${encodeURIComponent(id)}`, { method: "DELETE" }),

    getSettings: () => request("/api/settings"),

    updateSettings: (payload) =>
      request("/api/settings", {
        method: "PUT",
        body: JSON.stringify(payload),
      }),

    runAI: (payload) =>
      request("/api/ai/run", {
        method: "POST",
        body: JSON.stringify(payload),
      }),

    testAIConnection: (payload) =>
      request("/api/ai/test", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
  };
})();
