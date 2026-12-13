/**
 * NotZeka Frontend Controller
 */
(() => {
  const PROVIDER_LABELS = {
    local: "Yerel Çevrimdışı AI",
    gemini: "Google Gemini",
    openai: "OpenAI / Uyumlu",
    ollama: "Ollama (Yerel LLM)",
  };

  const VIEW_TITLES = {
    all: "Tüm Notlar",
    pinned: "Sabitlenenler",
    archived: "Arşiv",
    trash: "Çöp Kutusu",
  };

  const ACTION_LABELS = {
    summarize: "Özet",
    improve: "Yazım İyileştirme",
    bulletize: "Maddeleştirme",
    expand: "Genişletme",
    tasks: "Görev Çıkarma",
    tags: "Etiket & Başlık",
    translate: "Çeviri",
    ask: "Soru-Cevap",
    custom: "Özel AI Komutu",
  };

  const state = {
    notes: [],
    folders: [],
    tags: [],
    counts: { all: 0, pinned: 0, archived: 0, trash: 0 },
    settings: {},
    activeView: "all",
    activeFolderId: "",
    activeTag: "",
    searchQuery: "",
    activeNoteId: null,
    activeNote: null,
    aiHistory: [],
    editorMode: "edit",
    saveTimer: null,
    searchTimer: null,
    isDirty: false,
    lastSelectionRange: null,
    lastAiOutput: null,
    undoSnapshot: null,
    clearGeminiKey: false,
    clearOpenaiKey: false,
    selectedFolderColor: "#7c6cff",
  };

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  // ---------- Utilities ----------
  function showToast(message, type = "info") {
    const container = $("#toast-container");
    const toast = document.createElement("div");
    toast.className = `toast ${type}`;
    toast.textContent = message;
    container.appendChild(toast);
    setTimeout(() => {
      toast.remove();
    }, 3400);
  }

  function formatRelativeTime(isoStr) {
    if (!isoStr) return "";
    const date = new Date(isoStr);
    const diffSec = Math.max(0, Math.floor((Date.now() - date.getTime()) / 1000));
    if (diffSec < 60) return "Az önce";
    if (diffSec < 3600) return `${Math.floor(diffSec / 60)} dk önce`;
    if (diffSec < 86400) return `${Math.floor(diffSec / 3600)} sa önce`;
    if (diffSec < 604800) return `${Math.floor(diffSec / 86400)} gün önce`;
    return date.toLocaleDateString("tr-TR");
  }

  function formatFullDate(isoStr) {
    if (!isoStr) return "";
    return new Date(isoStr).toLocaleString("tr-TR", {
      day: "2-digit",
      month: "short",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function stripMarkdownSnippet(text) {
    return String(text || "")
      .replace(/```[\s\S]*?```/g, "")
      .replace(/[#*_`>[\]]+/g, " ")
      .replace(/\s+/g, " ")
      .trim();
  }

  function setSaveStatus(statusText, cls = "") {
    const el = $("#save-status");
    el.textContent = statusText;
    el.className = `save-status ${cls}`;
  }

  function applyTheme(theme) {
    const mode = theme === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", mode);
    $("#theme-icon-sun").classList.toggle("hidden", mode === "dark");
    $("#theme-icon-moon").classList.toggle("hidden", mode === "light");
  }

  function updateProviderLabels() {
    const provider = state.settings.ai_provider || "local";
    const label = PROVIDER_LABELS[provider] || provider;
    $("#sidebar-provider-name").textContent = label;
    $("#ai-panel-provider-badge").textContent = label;
  }

  // ---------- Bootstrap & Data Loading ----------
  async function init() {
    bindEvents();
    try {
      const data = await Api.bootstrap();
      state.notes = data.notes || [];
      state.folders = data.folders || [];
      state.tags = data.tags || [];
      state.counts = data.counts || state.counts;
      state.settings = data.settings || {};

      applyTheme(state.settings.theme || "dark");
      updateProviderLabels();
      renderSidebar();
      renderNotesList();

      if (state.notes.length > 0) {
        await selectNote(state.notes[0].id);
      } else {
        renderEditor();
      }
    } catch (err) {
      showToast(`Başlatma hatası: ${err.message}`, "error");
    }
  }

  async function refreshNotesList({ keepActive = true } = {}) {
    if (state.isDirty && state.activeNoteId) {
      await flushSave();
    }
    try {
      const data = await Api.listNotes({
        q: state.searchQuery,
        folderId: state.activeFolderId,
        tag: state.activeTag,
        view: state.activeView,
      });
      state.notes = data.notes || [];
      if (data.counts) state.counts = data.counts;
      renderSidebarCounts();
      renderNotesList();

      if (keepActive && state.activeNoteId) {
        const stillInList = state.notes.some((n) => n.id === state.activeNoteId);
        if (!stillInList && state.notes.length > 0) {
          await selectNote(state.notes[0].id);
        } else if (!stillInList && state.notes.length === 0) {
          state.activeNoteId = null;
          state.activeNote = null;
          renderEditor();
        }
      } else if (!state.activeNoteId && state.notes.length > 0) {
        await selectNote(state.notes[0].id);
      }
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function selectNote(noteId) {
    if (state.isDirty && state.activeNoteId && state.activeNoteId !== noteId) {
      await flushSave();
    }
    try {
      const data = await Api.getNote(noteId);
      state.activeNoteId = noteId;
      state.activeNote = data.note;
      state.aiHistory = data.ai_history || [];
      state.lastSelectionRange = null;
      state.undoSnapshot = null;
      $("#undo-ai-edit-btn").classList.add("hidden");
      renderNotesList();
      renderEditor();
      renderAiHistory();
      updateSelectionBadge();
      setSaveStatus("Kaydedildi", "saved");
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  // ---------- Rendering ----------
  function renderSidebarCounts() {
    $("#count-all").textContent = state.counts.all ?? 0;
    $("#count-pinned").textContent = state.counts.pinned ?? 0;
    $("#count-archived").textContent = state.counts.archived ?? 0;
    $("#count-trash").textContent = state.counts.trash ?? 0;
  }

  function renderSidebar() {
    renderSidebarCounts();

    $$(".nav-item[data-view]").forEach((btn) => {
      const isActive =
        btn.dataset.view === state.activeView &&
        !state.activeFolderId &&
        !state.activeTag;
      btn.classList.toggle("active", isActive);
    });

    // Folders list
    const foldersEl = $("#folders-list");
    foldersEl.innerHTML = "";
    state.folders.forEach((f) => {
      const row = document.createElement("button");
      row.className = `nav-item folder-item ${
        state.activeFolderId === f.id ? "active" : ""
      }`;
      row.type = "button";
      row.innerHTML = `
        <span class="nav-label">
          <span class="folder-dot" style="background:${MarkdownRenderer.escapeHtml(
            f.color
          )}"></span>
          <span>${MarkdownRenderer.escapeHtml(f.name)}</span>
        </span>
        <span class="folder-right">
          <span class="count-pill">${f.note_count}</span>
          <span class="folder-del-btn" title="Klasörü Sil" data-del-folder="${MarkdownRenderer.escapeHtml(
            f.id
          )}">×</span>
        </span>
      `;
      row.addEventListener("click", async (e) => {
        if (e.target.dataset.delFolder) {
          e.stopPropagation();
          await handleDeleteFolder(f.id, f.name);
          return;
        }
        state.activeView = "all";
        state.activeFolderId = state.activeFolderId === f.id ? "" : f.id;
        state.activeTag = "";
        renderSidebar();
        await refreshNotesList();
      });
      foldersEl.appendChild(row);
    });

    // Folder select dropdown inside editor
    const folderSelect = $("#note-folder-select");
    const currentVal = state.activeNote ? state.activeNote.folder_id || "" : "";
    folderSelect.innerHTML = '<option value="">Klasörsüz</option>';
    state.folders.forEach((f) => {
      const opt = document.createElement("option");
      opt.value = f.id;
      opt.textContent = f.name;
      folderSelect.appendChild(opt);
    });
    folderSelect.value = currentVal;

    // Tags cloud
    const tagsEl = $("#tags-cloud");
    tagsEl.innerHTML = "";
    if (state.tags.length === 0) {
      tagsEl.innerHTML = '<span class="field-hint">Henüz etiket yok</span>';
    } else {
      state.tags.forEach((t) => {
        const pill = document.createElement("button");
        pill.type = "button";
        pill.className = `tag-filter-pill ${
          state.activeTag === t.name ? "active" : ""
        }`;
        pill.textContent = `#${t.name} (${t.count})`;
        pill.addEventListener("click", async () => {
          state.activeView = "all";
          state.activeFolderId = "";
          state.activeTag = state.activeTag === t.name ? "" : t.name;
          renderSidebar();
          await refreshNotesList();
        });
        tagsEl.appendChild(pill);
      });
    }
  }

  function renderNotesList() {
    const headingEl = $("#list-heading");
    const filterBanner = $("#active-filter-banner");
    const filterText = $("#active-filter-text");

    if (state.activeFolderId) {
      const folder = state.folders.find((f) => f.id === state.activeFolderId);
      headingEl.textContent = folder ? folder.name : "Klasör";
      filterBanner.classList.remove("hidden");
      filterText.textContent = `Klasör: ${folder ? folder.name : ""}`;
    } else if (state.activeTag) {
      headingEl.textContent = `#${state.activeTag}`;
      filterBanner.classList.remove("hidden");
      filterText.textContent = `Etiket: #${state.activeTag}`;
    } else {
      headingEl.textContent = VIEW_TITLES[state.activeView] || "Notlar";
      filterBanner.classList.add("hidden");
    }

    $("#list-count-badge").textContent = `${state.notes.length} not`;

    const listEl = $("#notes-list");
    listEl.innerHTML = "";

    if (state.notes.length === 0) {
      listEl.innerHTML =
        '<div class="list-empty">Bu görünümde eşleşen not bulunamadı.</div>';
      return;
    }

    const folderMap = new Map(state.folders.map((f) => [f.id, f]));

    state.notes.forEach((note) => {
      const card = document.createElement("div");
      card.className = `note-card ${
        note.id === state.activeNoteId ? "active" : ""
      }`;
      const snippet =
        stripMarkdownSnippet(note.summary || note.content) || "İçerik yok...";
      const folder = note.folder_id ? folderMap.get(note.folder_id) : null;
      const doneCount = (note.action_items || []).filter((i) => i.done).length;
      const totalTasks = (note.action_items || []).length;

      const tagsHtml = (note.tags || [])
        .slice(0, 2)
        .map((t) => `<span class="mini-tag">#${MarkdownRenderer.escapeHtml(t)}</span>`)
        .join("");
      const folderDot = folder
        ? `<span class="folder-dot" style="background:${MarkdownRenderer.escapeHtml(
            folder.color
          )}" title="${MarkdownRenderer.escapeHtml(folder.name)}"></span>`
        : "";
      const taskBadge =
        totalTasks > 0
          ? `<span class="mini-task-badge">☑ ${doneCount}/${totalTasks}</span>`
          : "";

      card.innerHTML = `
        <div class="note-card-top">
          <div class="note-card-title">${MarkdownRenderer.escapeHtml(
            note.title || "Başlıksız Not"
          )}</div>
          ${note.is_pinned ? '<span class="pin-indicator" title="Sabitlendi">📌</span>' : ""}
        </div>
        <div class="note-card-snippet">${MarkdownRenderer.escapeHtml(snippet)}</div>
        <div class="note-card-meta">
          <div class="note-card-badges">
            ${folderDot}
            ${tagsHtml}
            ${taskBadge}
          </div>
          <span>${formatRelativeTime(note.updated_at)}</span>
        </div>
      `;
      card.addEventListener("click", () => selectNote(note.id));
      listEl.appendChild(card);
    });
  }

  function renderEditor() {
    const note = state.activeNote;
    const emptyEl = $("#empty-editor-state");
    const containerEl = $("#editor-container");

    if (!note) {
      emptyEl.classList.remove("hidden");
      containerEl.classList.add("hidden");
      return;
    }

    emptyEl.classList.add("hidden");
    containerEl.classList.remove("hidden");

    $("#note-title-input").value = note.title || "";
    $("#note-content-input").value = note.content || "";
    $("#note-folder-select").value = note.folder_id || "";

    $("#pin-note-btn").classList.toggle("active", Boolean(note.is_pinned));
    $("#archive-note-btn").classList.toggle("active", Boolean(note.is_archived));
    $("#trash-note-btn").classList.toggle("hidden", Boolean(note.is_trashed));
    $("#restore-note-btn").classList.toggle("hidden", !note.is_trashed);
    $("#perm-delete-btn").classList.toggle("hidden", !note.is_trashed);

    renderNoteTags();
    renderSummaryCard();
    renderPreview();
    renderTasks();
    updateEditorStats();
  }

  function renderNoteTags() {
    const listEl = $("#note-tags-list");
    listEl.innerHTML = "";
    const tags = state.activeNote?.tags || [];
    tags.forEach((tag) => {
      const chip = document.createElement("span");
      chip.className = "note-tag-chip";
      chip.innerHTML = `#${MarkdownRenderer.escapeHtml(
        tag
      )} <button type="button" aria-label="Etiketi kaldır">×</button>`;
      chip.querySelector("button").addEventListener("click", async () => {
        const nextTags = tags.filter((t) => t !== tag);
        await savePatch({ tags: nextTags }, { immediate: true });
      });
      listEl.appendChild(chip);
    });
  }

  function renderSummaryCard() {
    const summary = state.activeNote?.summary || "";
    const textEl = $("#summary-text");
    const clearBtn = $("#clear-summary-btn");
    if (summary.trim()) {
      textEl.textContent = summary;
      textEl.classList.remove("muted");
      clearBtn.classList.remove("hidden");
    } else {
      textEl.textContent =
        "Henüz özet oluşturulmadı. Tek tıkla bu notun kısa özetini oluşturabilirsiniz.";
      textEl.classList.add("muted");
      clearBtn.classList.add("hidden");
    }
  }

  function renderPreview() {
    if (!state.activeNote) return;
    const content = $("#note-content-input").value;
    $("#note-preview").innerHTML = MarkdownRenderer.render(content);
  }

  function renderTasks() {
    const items = state.activeNote?.action_items || [];
    const listEl = $("#tasks-list");
    listEl.innerHTML = "";
    const done = items.filter((i) => i.done).length;
    $("#tasks-progress-text").textContent = `${done}/${items.length}`;

    items.forEach((item) => {
      const row = document.createElement("div");
      row.className = `task-row ${item.done ? "done" : ""}`;
      row.innerHTML = `
        <label>
          <input type="checkbox" ${item.done ? "checked" : ""} />
          <span>${MarkdownRenderer.escapeHtml(item.text)}</span>
        </label>
        <button type="button" class="task-del-btn" title="Görevi Sil">×</button>
      `;
      row.querySelector("input").addEventListener("change", async (e) => {
        const updated = items.map((t) =>
          t.id === item.id ? { ...t, done: e.target.checked } : t
        );
        await savePatch({ action_items: updated }, { immediate: true });
      });
      row.querySelector(".task-del-btn").addEventListener("click", async () => {
        const updated = items.filter((t) => t.id !== item.id);
        await savePatch({ action_items: updated }, { immediate: true });
      });
      listEl.appendChild(row);
    });
  }

  function updateEditorStats() {
    const content = $("#note-content-input").value || "";
    const words = content.trim() ? content.trim().split(/\s+/).length : 0;
    const chars = content.length;
    const minutes = Math.max(1, Math.ceil(words / 200));
    $("#editor-stats").textContent = `${words} kelime · ${chars} karakter · ~${minutes} dk okuma`;
    if (state.activeNote) {
      $("#editor-dates").textContent = `Güncelleme: ${formatFullDate(
        state.activeNote.updated_at
      )}`;
    }
  }

  function renderAiHistory() {
    const sec = $("#ai-history-section");
    const listEl = $("#ai-history-list");
    listEl.innerHTML = "";

    if (!state.aiHistory || state.aiHistory.length === 0) {
      sec.classList.add("hidden");
      return;
    }

    sec.classList.remove("hidden");
    state.aiHistory.slice(0, 6).forEach((entry) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "history-item";
      const label = ACTION_LABELS[entry.action] || entry.action;
      btn.innerHTML = `
        <div class="history-item-top">
          <span>${MarkdownRenderer.escapeHtml(label)} · ${MarkdownRenderer.escapeHtml(
            entry.provider
          )}</span>
          <span>${formatRelativeTime(entry.created_at)}</span>
        </div>
        <div class="history-item-preview">${MarkdownRenderer.escapeHtml(
          stripMarkdownSnippet(entry.result)
        )}</div>
      `;
      btn.addEventListener("click", () => {
        showAiOutput({
          action: entry.action,
          result: entry.result,
          provider_used: entry.provider,
          fallback_used: false,
          notice: "",
        });
      });
      listEl.appendChild(btn);
    });
  }

  // ---------- Save & CRUD ----------
  async function savePatch(patch, { immediate = false } = {}) {
    if (!state.activeNoteId || !state.activeNote) return;

    Object.assign(state.activeNote, patch);
    if (immediate) {
      clearTimeout(state.saveTimer);
      if (state.isDirty) {
        if (!("title" in patch)) patch.title = $("#note-title-input").value;
        if (!("content" in patch)) patch.content = $("#note-content-input").value;
        Object.assign(state.activeNote, patch);
      }
      state.isDirty = false;
      setSaveStatus("Kaydediliyor...", "saving");
      try {
        const res = await Api.updateNote(state.activeNoteId, patch);
        state.activeNote = res.note;
        if (res.counts) state.counts = res.counts;
        if (res.tags) state.tags = res.tags;
        if (res.folders) state.folders = res.folders;
        const idx = state.notes.findIndex((n) => n.id === res.note.id);
        if (idx >= 0) state.notes[idx] = res.note;
        renderSidebar();
        renderNotesList();
        renderEditor();
        setSaveStatus("Kaydedildi", "saved");
      } catch (err) {
        setSaveStatus("Hata!", "");
        showToast(err.message, "error");
      }
      return;
    }

    state.isDirty = true;
    setSaveStatus("Değişiklik var...", "saving");
    clearTimeout(state.saveTimer);
    state.saveTimer = setTimeout(() => {
      flushSave();
    }, 650);
  }

  async function flushSave() {
    if (!state.activeNoteId || !state.activeNote) return;
    clearTimeout(state.saveTimer);
    const payload = {
      title: $("#note-title-input").value,
      content: $("#note-content-input").value,
    };
    state.isDirty = false;
    setSaveStatus("Kaydediliyor...", "saving");
    try {
      const res = await Api.updateNote(state.activeNoteId, payload);
      state.activeNote = res.note;
      if (res.counts) state.counts = res.counts;
      const idx = state.notes.findIndex((n) => n.id === res.note.id);
      if (idx >= 0) state.notes[idx] = res.note;
      renderSidebarCounts();
      renderNotesList();
      updateEditorStats();
      setSaveStatus("Kaydedildi", "saved");
    } catch (err) {
      setSaveStatus("Kaydedilemedi", "");
      showToast(err.message, "error");
    }
  }

  async function handleCreateNote() {
    if (state.isDirty) await flushSave();
    try {
      const payload = {
        title: "",
        content: "",
        folder_id: state.activeFolderId || null,
        tags: state.activeTag ? [state.activeTag] : [],
      };
      const res = await Api.createNote(payload);
      if (state.activeView === "archived" || state.activeView === "trash") {
        state.activeView = "all";
      }
      if (res.counts) state.counts = res.counts;
      if (res.tags) state.tags = res.tags;
      if (res.folders) state.folders = res.folders;
      await refreshNotesList({ keepActive: false });
      await selectNote(res.note.id);
      $("#note-title-input").focus();
      showToast("Yeni not oluşturuldu.", "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function handleDeleteFolder(folderId, folderName) {
    if (!confirm(`"${folderName}" klasörünü silmek istediğinize emin misiniz? İçindeki notlar silinmez.`)) {
      return;
    }
    try {
      await Api.deleteFolder(folderId);
      if (state.activeFolderId === folderId) state.activeFolderId = "";
      const boot = await Api.bootstrap();
      state.folders = boot.folders || [];
      renderSidebar();
      await refreshNotesList();
      showToast("Klasör silindi.", "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  // ---------- Selection & Formatting ----------
  function getEditorSelection() {
    const textarea = $("#note-content-input");
    const start = textarea.selectionStart ?? 0;
    const end = textarea.selectionEnd ?? 0;
    const selectedText = start < end ? textarea.value.slice(start, end) : "";
    return { start, end, selectedText };
  }

  function updateSelectionBadge() {
    const { selectedText } = getEditorSelection();
    const badge = $("#selection-badge");
    if (selectedText.trim()) {
      badge.textContent = `Seçili (${selectedText.trim().length} krk)`;
    } else {
      badge.textContent = "Tüm not";
    }
  }

  function applyMarkdownFormatting(kind) {
    const textarea = $("#note-content-input");
    const start = textarea.selectionStart;
    const end = textarea.selectionEnd;
    const val = textarea.value;
    const sel = val.slice(start, end);

    const wrapMap = {
      bold: ["**", "**", "kalın metin"],
      italic: ["*", "*", "italik metin"],
      code: ["```\n", "\n```", "kod"],
    };

    let replacement = "";
    if (wrapMap[kind]) {
      const [pre, post, fallback] = wrapMap[kind];
      replacement = `${pre}${sel || fallback}${post}`;
    } else if (kind === "h2") {
      replacement = `## ${sel || "Başlık"}`;
    } else if (kind === "ul") {
      const lines = (sel || "Liste maddesi").split("\n");
      replacement = lines.map((l) => `- ${l.replace(/^[-*]\s+/, "")}`).join("\n");
    } else if (kind === "check") {
      const lines = (sel || "Yapılacak görev").split("\n");
      replacement = lines.map((l) => `- [ ] ${l}`).join("\n");
    } else if (kind === "quote") {
      const lines = (sel || "Alıntı").split("\n");
      replacement = lines.map((l) => `> ${l}`).join("\n");
    }

    textarea.setRangeText(replacement, start, end, "end");
    textarea.focus();
    renderPreview();
    updateEditorStats();
    savePatch({ content: textarea.value });
  }

  // ---------- AI Execution ----------
  async function executeAI(action, extra = {}) {
    if (!state.activeNote && extra.scope !== "all_notes") {
      showToast("Önce bir not seçin veya oluşturun.", "error");
      return;
    }

    // Ensure AI panel is visible
    $("#ai-panel").classList.remove("collapsed");
    $("#toggle-ai-btn").classList.add("active");

    const wrapper = $("#ai-result-wrapper");
    const loading = $("#ai-loading");
    const bodyEl = $("#ai-result-body");
    const noticeEl = $("#ai-notice-banner");
    const citationsEl = $("#ai-result-citations");

    wrapper.classList.remove("hidden");
    loading.classList.remove("hidden");
    bodyEl.innerHTML = "";
    noticeEl.classList.add("hidden");
    citationsEl.classList.add("hidden");

    const scopeRadio = document.querySelector('input[name="ai-scope"]:checked');
    const scope = extra.scope || (scopeRadio ? scopeRadio.value : "note");
    const sel = getEditorSelection();
    state.lastSelectionRange =
      sel.selectedText.trim() && scope === "note"
        ? { start: sel.start, end: sel.end }
        : null;

    const title = $("#note-title-input")?.value || state.activeNote?.title || "";
    const content = $("#note-content-input")?.value || state.activeNote?.content || "";

    $("#ai-result-meta").textContent = `${
      ACTION_LABELS[action] || action
    } çalışıyor...`;

    try {
      const res = await Api.runAI({
        note_id: state.activeNoteId,
        action,
        title,
        content,
        selected_text: scope === "note" ? sel.selectedText : "",
        custom_prompt: extra.custom_prompt || "",
        target_lang: extra.target_lang || "en",
        scope,
        save_summary: Boolean(extra.save_summary),
      });

      loading.classList.add("hidden");
      showAiOutput({ action, ...res });

      if (extra.save_summary && res.summary_text && state.activeNote) {
        state.activeNote.summary = res.summary_text;
        renderSummaryCard();
        renderNotesList();
      }
      if (res.history_entry) {
        state.aiHistory = [res.history_entry, ...state.aiHistory];
        renderAiHistory();
      }
    } catch (err) {
      loading.classList.add("hidden");
      bodyEl.innerHTML = `<p style="color:var(--danger)">Hata: ${MarkdownRenderer.escapeHtml(
        err.message
      )}</p>`;
      $("#ai-result-meta").textContent = "Hata oluştu";
    }
  }

  function showAiOutput(data) {
    state.lastAiOutput = data;
    const wrapper = $("#ai-result-wrapper");
    const noticeEl = $("#ai-notice-banner");
    const bodyEl = $("#ai-result-body");
    const citationsEl = $("#ai-result-citations");

    wrapper.classList.remove("hidden");
    $("#ai-loading").classList.add("hidden");

    const actionLabel = ACTION_LABELS[data.action] || data.action;
    const providerLabel = PROVIDER_LABELS[data.provider_used] || data.provider_used;
    $("#ai-result-meta").textContent = `${actionLabel} · ${providerLabel}`;

    if (data.notice) {
      noticeEl.textContent = data.notice;
      noticeEl.classList.remove("hidden");
    } else {
      noticeEl.classList.add("hidden");
    }

    bodyEl.innerHTML = MarkdownRenderer.render(data.result || "");

    // Citations
    citationsEl.innerHTML = "";
    if (Array.isArray(data.citations) && data.citations.length > 0) {
      citationsEl.classList.remove("hidden");
      data.citations.forEach((c) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "citation-btn";
        btn.textContent = `📄 ${c.title}`;
        btn.addEventListener("click", () => selectNote(c.id));
        citationsEl.appendChild(btn);
      });
    } else {
      citationsEl.classList.add("hidden");
    }

    // Contextual action buttons
    $("#ai-save-summary-btn").classList.toggle(
      "hidden",
      !(data.summary_text && state.activeNote)
    );
    $("#ai-apply-tasks-btn").classList.toggle(
      "hidden",
      !(Array.isArray(data.extracted_tasks) && data.extracted_tasks.length > 0 && state.activeNote)
    );
    $("#ai-apply-tags-btn").classList.toggle(
      "hidden",
      !(Array.isArray(data.suggested_tags) && data.suggested_tags.length > 0 && state.activeNote)
    );
  }

  function applyAiResultToEditor(mode) {
    if (!state.lastAiOutput?.result || !state.activeNote) return;
    const textarea = $("#note-content-input");
    state.undoSnapshot = {
      noteId: state.activeNoteId,
      content: textarea.value,
    };
    $("#undo-ai-edit-btn").classList.remove("hidden");

    const aiText = state.lastAiOutput.result.trim();
    if (mode === "append") {
      const prefix = textarea.value.trim() ? "\n\n" : "";
      textarea.value = `${textarea.value}${prefix}${aiText}`;
    } else if (mode === "replace") {
      if (state.lastSelectionRange) {
        const { start, end } = state.lastSelectionRange;
        textarea.setRangeText(aiText, start, end, "end");
        state.lastSelectionRange = null;
      } else {
        textarea.value = aiText;
      }
    }

    renderPreview();
    updateEditorStats();
    savePatch({ content: textarea.value }, { immediate: true });
    showToast(
      mode === "append" ? "AI çıktısı nota eklendi." : "Metin AI çıktısıyla değiştirildi.",
      "success"
    );
  }

  // ---------- Settings Modal ----------
  function syncProviderConfigPanels() {
    const selected =
      document.querySelector('input[name="ai_provider"]:checked')?.value || "local";
    $("#cfg-gemini").classList.toggle("hidden", selected !== "gemini");
    $("#cfg-openai").classList.toggle("hidden", selected !== "openai");
    $("#cfg-ollama").classList.toggle("hidden", selected !== "ollama");
  }

  async function openSettingsModal() {
    try {
      const { settings } = await Api.getSettings();
      state.settings = settings;
      state.clearGeminiKey = false;
      state.clearOpenaiKey = false;

      const radio = document.querySelector(
        `input[name="ai_provider"][value="${settings.ai_provider || "local"}"]`
      );
      if (radio) radio.checked = true;

      $("#set-gemini-key").value = "";
      $("#set-gemini-model").value = settings.gemini_model || "gemini-2.5-flash";
      $("#gemini-key-hint").textContent = settings.has_gemini_api_key
        ? `Kayıtlı anahtar: ${settings.gemini_api_key_masked}`
        : "Henüz anahtar kayıtlı değil.";
      $("#clear-gemini-key-btn").classList.toggle(
        "hidden",
        !settings.has_gemini_api_key
      );

      $("#set-openai-key").value = "";
      $("#set-openai-model").value = settings.openai_model || "gpt-4o-mini";
      $("#set-openai-base").value =
        settings.openai_base_url || "https://api.openai.com/v1";
      $("#openai-key-hint").textContent = settings.has_openai_api_key
        ? `Kayıtlı anahtar: ${settings.openai_api_key_masked}`
        : "Henüz anahtar kayıtlı değil.";
      $("#clear-openai-key-btn").classList.toggle(
        "hidden",
        !settings.has_openai_api_key
      );

      $("#set-ollama-url").value = settings.ollama_url || "http://localhost:11434";
      $("#set-ollama-model").value = settings.ollama_model || "llama3.2";
      $("#set-ai-tone").value = settings.ai_tone || "profesyonel";
      $("#set-ai-lang").value = settings.ai_language || "tr";
      $("#set-fallback").checked =
        String(settings.fallback_to_local || "true") === "true";

      $("#test-conn-result").classList.add("hidden");
      syncProviderConfigPanels();
      $("#settings-modal").classList.remove("hidden");
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  function collectSettingsPayload() {
    const provider =
      document.querySelector('input[name="ai_provider"]:checked')?.value || "local";
    return {
      ai_provider: provider,
      gemini_api_key: $("#set-gemini-key").value.trim(),
      clear_gemini_api_key: state.clearGeminiKey,
      gemini_model: $("#set-gemini-model").value.trim(),
      openai_api_key: $("#set-openai-key").value.trim(),
      clear_openai_api_key: state.clearOpenaiKey,
      openai_model: $("#set-openai-model").value.trim(),
      openai_base_url: $("#set-openai-base").value.trim(),
      ollama_url: $("#set-ollama-url").value.trim(),
      ollama_model: $("#set-ollama-model").value.trim(),
      ai_tone: $("#set-ai-tone").value,
      ai_language: $("#set-ai-lang").value,
      fallback_to_local: $("#set-fallback").checked,
    };
  }

  // ---------- Event Bindings ----------
  function bindEvents() {
    // Theme toggle
    $("#theme-toggle-btn").addEventListener("click", async () => {
      const next =
        document.documentElement.getAttribute("data-theme") === "dark"
          ? "light"
          : "dark";
      applyTheme(next);
      try {
        await Api.updateSettings({ theme: next });
      } catch {
        // Non-critical
      }
    });

    // Mobile sidebar toggle
    $("#toggle-sidebar-btn").addEventListener("click", () => {
      $("#sidebar").classList.toggle("open");
    });

    // New Note buttons
    $("#new-note-btn").addEventListener("click", handleCreateNote);
    $("#empty-create-btn").addEventListener("click", handleCreateNote);

    // Sidebar view filters
    $$(".nav-item[data-view]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        state.activeView = btn.dataset.view;
        state.activeFolderId = "";
        state.activeTag = "";
        $("#sidebar").classList.remove("open");
        renderSidebar();
        await refreshNotesList();
      });
    });

    $("#clear-filter-btn").addEventListener("click", async () => {
      state.activeFolderId = "";
      state.activeTag = "";
      renderSidebar();
      await refreshNotesList();
    });

    // Search
    $("#search-input").addEventListener("input", (e) => {
      state.searchQuery = e.target.value;
      $("#clear-search-btn").classList.toggle("hidden", !state.searchQuery);
      clearTimeout(state.searchTimer);
      state.searchTimer = setTimeout(() => refreshNotesList(), 220);
    });

    $("#clear-search-btn").addEventListener("click", () => {
      $("#search-input").value = "";
      state.searchQuery = "";
      $("#clear-search-btn").classList.add("hidden");
      refreshNotesList();
    });

    // Editor live inputs
    $("#note-title-input").addEventListener("input", () => {
      savePatch({ title: $("#note-title-input").value });
    });

    const contentEl = $("#note-content-input");
    contentEl.addEventListener("input", () => {
      renderPreview();
      updateEditorStats();
      savePatch({ content: contentEl.value });
    });

    ["keyup", "mouseup", "select"].forEach((ev) => {
      contentEl.addEventListener(ev, updateSelectionBadge);
    });

    // Tab indentation inside editor
    contentEl.addEventListener("keydown", (e) => {
      if (e.key === "Tab") {
        e.preventDefault();
        const start = contentEl.selectionStart;
        const end = contentEl.selectionEnd;
        contentEl.setRangeText("  ", start, end, "end");
        savePatch({ content: contentEl.value });
      }
    });

    // Add tag inline
    $("#add-tag-input").addEventListener("keydown", async (e) => {
      if (e.key !== "Enter") return;
      e.preventDefault();
      const raw = e.target.value.trim().replace(/^#/, "").toLowerCase();
      if (!raw || !state.activeNote) return;
      const existing = state.activeNote.tags || [];
      if (!existing.includes(raw)) {
        await savePatch({ tags: [...existing, raw] }, { immediate: true });
      }
      e.target.value = "";
    });

    // Quick AI tags & summary
    $("#quick-ai-tags-btn").addEventListener("click", () => executeAI("tags"));
    $("#generate-summary-btn").addEventListener("click", () =>
      executeAI("summarize", { save_summary: true })
    );
    $("#clear-summary-btn").addEventListener("click", () =>
      savePatch({ summary: "" }, { immediate: true })
    );

    // Toolbar actions
    $("#note-folder-select").addEventListener("change", (e) => {
      savePatch({ folder_id: e.target.value || null }, { immediate: true });
    });

    $("#pin-note-btn").addEventListener("click", () => {
      if (!state.activeNote) return;
      savePatch({ is_pinned: !state.activeNote.is_pinned }, { immediate: true });
    });

    $("#archive-note-btn").addEventListener("click", async () => {
      if (!state.activeNote) return;
      const next = !state.activeNote.is_archived;
      await savePatch({ is_archived: next }, { immediate: true });
      await refreshNotesList();
      showToast(next ? "Not arşivlendi." : "Not arşivden çıkarıldı.", "info");
    });

    $("#trash-note-btn").addEventListener("click", async () => {
      if (!state.activeNoteId) return;
      try {
        await Api.deleteNote(state.activeNoteId, false);
        showToast("Not çöp kutusuna taşındı.", "info");
        await refreshNotesList({ keepActive: false });
        if (state.notes.length > 0) await selectNote(state.notes[0].id);
        else {
          state.activeNoteId = null;
          state.activeNote = null;
          renderEditor();
        }
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    $("#restore-note-btn").addEventListener("click", async () => {
      if (!state.activeNoteId) return;
      await savePatch({ is_trashed: false }, { immediate: true });
      await refreshNotesList();
      showToast("Not geri yüklendi.", "success");
    });

    $("#perm-delete-btn").addEventListener("click", async () => {
      if (!state.activeNoteId) return;
      if (!confirm("Bu not kalıcı olarak silinecek. Emin misiniz?")) return;
      try {
        await Api.deleteNote(state.activeNoteId, true);
        showToast("Not kalıcı olarak silindi.", "info");
        state.activeNoteId = null;
        state.activeNote = null;
        await refreshNotesList({ keepActive: false });
        if (state.notes.length > 0) await selectNote(state.notes[0].id);
        else renderEditor();
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    // Export dropdown
    $("#export-btn").addEventListener("click", (e) => {
      e.stopPropagation();
      $("#export-menu").classList.toggle("hidden");
    });
    document.addEventListener("click", () => {
      $("#export-menu").classList.add("hidden");
    });
    $$("#export-menu button").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (!state.activeNoteId) return;
        const fmt = btn.dataset.export;
        window.location.href = `/api/notes/${encodeURIComponent(
          state.activeNoteId
        )}/export?format=${fmt}`;
      });
    });

    // Editor view mode
    $$(".seg-btn[data-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        $$(".seg-btn[data-mode]").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        const mode = btn.dataset.mode;
        state.editorMode = mode;
        const panes = $("#editor-panes");
        panes.classList.remove("mode-edit", "mode-split", "mode-preview");
        panes.classList.add(`mode-${mode}`);
        if (mode !== "edit") renderPreview();
      });
    });

    // Format buttons
    $$(".fmt-btn[data-md]").forEach((btn) => {
      btn.addEventListener("click", () => applyMarkdownFormatting(btn.dataset.md));
    });

    // Tasks form & extract
    $("#add-task-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const input = $("#new-task-input");
      const text = input.value.trim();
      if (!text || !state.activeNote) return;
      const items = state.activeNote.action_items || [];
      await savePatch({ action_items: [...items, { text, done: false }] }, { immediate: true });
      input.value = "";
    });

    $("#extract-tasks-quick-btn").addEventListener("click", () => executeAI("tasks"));

    // Toggle AI Panel
    $("#toggle-ai-btn").addEventListener("click", () => {
      const panel = $("#ai-panel");
      panel.classList.toggle("collapsed");
      $("#toggle-ai-btn").classList.toggle(
        "active",
        !panel.classList.contains("collapsed")
      );
    });
    $("#close-ai-btn").addEventListener("click", () => {
      $("#ai-panel").classList.add("collapsed");
      $("#toggle-ai-btn").classList.remove("active");
    });

    // AI Action buttons (both inline bar and AI panel)
    $$("[data-ai-action]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const action = btn.dataset.aiAction;
        const lang = btn.dataset.lang || "en";
        executeAI(action, { target_lang: lang });
      });
    });

    // AI Undo
    $("#undo-ai-edit-btn").addEventListener("click", async () => {
      if (!state.undoSnapshot || state.undoSnapshot.noteId !== state.activeNoteId) {
        return;
      }
      $("#note-content-input").value = state.undoSnapshot.content;
      renderPreview();
      updateEditorStats();
      await savePatch({ content: state.undoSnapshot.content }, { immediate: true });
      state.undoSnapshot = null;
      $("#undo-ai-edit-btn").classList.add("hidden");
      showToast("Son AI düzenlemesi geri alındı.", "info");
    });

    // AI Result buttons
    $("#ai-copy-btn").addEventListener("click", async () => {
      if (!state.lastAiOutput?.result) return;
      try {
        await navigator.clipboard.writeText(state.lastAiOutput.result);
        showToast("AI sonucu panoya kopyalandı.", "success");
      } catch {
        showToast("Kopyalama başarısız oldu.", "error");
      }
    });

    $("#ai-append-btn").addEventListener("click", () =>
      applyAiResultToEditor("append")
    );
    $("#ai-replace-btn").addEventListener("click", () =>
      applyAiResultToEditor("replace")
    );

    $("#ai-save-summary-btn").addEventListener("click", async () => {
      if (!state.lastAiOutput?.summary_text) return;
      await savePatch(
        { summary: state.lastAiOutput.summary_text },
        { immediate: true }
      );
      showToast("Özet not kartına kaydedildi.", "success");
    });

    $("#ai-apply-tasks-btn").addEventListener("click", async () => {
      const newTasks = state.lastAiOutput?.extracted_tasks || [];
      if (!newTasks.length || !state.activeNote) return;
      const existing = state.activeNote.action_items || [];
      const existingTexts = new Set(existing.map((i) => i.text.toLowerCase()));
      const merged = [...existing];
      newTasks.forEach((t) => {
        if (!existingTexts.has(t.toLowerCase())) {
          merged.push({ text: t, done: false });
        }
      });
      await savePatch({ action_items: merged }, { immediate: true });
      showToast("Görevler notun görev listesine aktarıldı.", "success");
    });

    $("#ai-apply-tags-btn").addEventListener("click", async () => {
      const suggested = state.lastAiOutput?.suggested_tags || [];
      if (!suggested.length || !state.activeNote) return;
      const merged = Array.from(
        new Set([...(state.activeNote.tags || []), ...suggested])
      );
      const patch = { tags: merged };
      if (
        state.lastAiOutput.suggested_title &&
        !$("#note-title-input").value.trim()
      ) {
        patch.title = state.lastAiOutput.suggested_title;
      }
      await savePatch(patch, { immediate: true });
      showToast("Etiketler nota uygulandı.", "success");
    });

    // AI Custom Prompt / Ask
    $("#ai-prompt-form").addEventListener("submit", (e) => {
      e.preventDefault();
      const input = $("#ai-custom-input");
      const prompt = input.value.trim();
      if (!prompt) return;
      const scope =
        document.querySelector('input[name="ai-scope"]:checked')?.value || "note";
      const isQuestion = prompt.includes("?") || scope === "all_notes";
      executeAI(isQuestion ? "ask" : "custom", {
        custom_prompt: prompt,
        scope,
      });
    });

    $("#ai-custom-input").addEventListener("keydown", (e) => {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        $("#ai-prompt-form").requestSubmit();
      }
    });

    $$(".prompt-chip[data-prompt]").forEach((chip) => {
      chip.addEventListener("click", () => {
        $("#ai-custom-input").value = chip.dataset.prompt;
        $("#ai-prompt-form").requestSubmit();
      });
    });

    // Settings Modal
    $("#open-settings-btn").addEventListener("click", openSettingsModal);
    $("#close-settings-btn").addEventListener("click", () =>
      $("#settings-modal").classList.add("hidden")
    );
    $("#cancel-settings-btn").addEventListener("click", () =>
      $("#settings-modal").classList.add("hidden")
    );
    $$('input[name="ai_provider"]').forEach((r) => {
      r.addEventListener("change", syncProviderConfigPanels);
    });

    $("#clear-gemini-key-btn").addEventListener("click", () => {
      state.clearGeminiKey = true;
      $("#set-gemini-key").value = "";
      $("#gemini-key-hint").textContent = "Kaydedildiğinde anahtar silinecek.";
    });

    $("#clear-openai-key-btn").addEventListener("click", () => {
      state.clearOpenaiKey = true;
      $("#set-openai-key").value = "";
      $("#openai-key-hint").textContent = "Kaydedildiğinde anahtar silinecek.";
    });

    $("#test-connection-btn").addEventListener("click", async () => {
      const box = $("#test-conn-result");
      box.className = "test-conn-result";
      box.textContent = "Bağlantı test ediliyor...";
      box.classList.remove("hidden");
      try {
        const res = await Api.testAIConnection(collectSettingsPayload());
        box.className = `test-conn-result ${res.ok ? "ok" : "err"}`;
        box.textContent = `${res.message} (${res.latency_ms} ms)`;
      } catch (err) {
        box.className = "test-conn-result err";
        box.textContent = err.message;
      }
    });

    $("#settings-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const { settings } = await Api.updateSettings(collectSettingsPayload());
        state.settings = settings;
        updateProviderLabels();
        $("#settings-modal").classList.add("hidden");
        showToast("Ayarlar kaydedildi.", "success");
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    // Folder Modal
    $("#add-folder-btn").addEventListener("click", () => {
      $("#folder-name-input").value = "";
      $("#folder-modal").classList.remove("hidden");
      $("#folder-name-input").focus();
    });
    $("#close-folder-modal-btn").addEventListener("click", () =>
      $("#folder-modal").classList.add("hidden")
    );
    $("#cancel-folder-btn").addEventListener("click", () =>
      $("#folder-modal").classList.add("hidden")
    );

    $$("#folder-color-palette .color-swatch").forEach((swatch) => {
      swatch.addEventListener("click", () => {
        $$("#folder-color-palette .color-swatch").forEach((s) =>
          s.classList.remove("selected")
        );
        swatch.classList.add("selected");
        state.selectedFolderColor = swatch.dataset.color;
      });
    });

    $("#folder-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const name = $("#folder-name-input").value.trim();
      if (!name) return;
      try {
        const res = await Api.createFolder(name, state.selectedFolderColor);
        state.folders = res.folders || [];
        renderSidebar();
        $("#folder-modal").classList.add("hidden");
        showToast(`"${res.folder.name}" klasörü oluşturuldu.`, "success");
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    // Keyboard shortcuts
    document.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        flushSave();
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        $("#search-input").focus();
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "n") {
        e.preventDefault();
        handleCreateNote();
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "j") {
        e.preventDefault();
        $("#toggle-ai-btn").click();
      } else if (e.key === "Escape") {
        $("#settings-modal").classList.add("hidden");
        $("#folder-modal").classList.add("hidden");
      }
    });
  }

  document.addEventListener("DOMContentLoaded", init);
})();
