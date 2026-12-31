// Messages page: right-click menu, dialogs, search box, filters, and switching
// conversations without reloading the page.
(() => {
  // Everything here is wired to what's on screen, so it runs again after each
  // switch; `signal` drops the previous round's page-wide listeners.
  const setup = (signal) => {
  // Open every conversation at its newest message. Pictures load late and
  // make the list taller, so go back to the bottom when they do.
  const list = document.querySelector('.msg-list[data-order="oldest-first"]');
  if (list) {
    const toBottom = () => { list.scrollTop = list.scrollHeight; };
    toBottom();
    list.querySelectorAll("img").forEach((img) => img.addEventListener("load", toBottom));
    window.addEventListener("load", toBottom, { signal });
  }

  const menu = document.getElementById("mp-menu");
  const scroll = document.querySelector(".mp-scroll");
  if (!menu || !scroll) return;
  const listUrl = scroll.dataset.listUrl;
  const archivedView = scroll.dataset.view === "archived";
  const quick = document.getElementById("mp-quick-form");
  const rows = [...scroll.querySelectorAll("[data-row]")];
  let target = null;

  const isOpen = (el) => {
    const detail = document.querySelector(".mp-detail[data-thread-id]");
    return detail && detail.dataset.threadId === el.dataset.threadId;
  };

  const send = (action, next, name) => {
    quick.action = `/app/messages/${target.dataset.threadId}/${action}`;
    quick.elements.next.value = next || window.location.pathname + window.location.search;
    quick.elements.name.value = name || "";
    quick.submit();
  };

  const openDialog = (kind) => {
    const dialog = document.getElementById(`mp-dialog-${kind}`);
    const form = dialog.querySelector("form");
    form.reset();
    form.action = `/app/messages/${target.dataset.threadId}/${kind === "categorize" ? "categories" : kind}`;
    form.elements.next.value = window.location.pathname + window.location.search;
    const title = dialog.querySelector("[data-dialog-title]");
    if (title) title.textContent = target.dataset.title;
    if (kind === "categorize") {
      const chosen = JSON.parse(target.dataset.categories);
      form.querySelectorAll("input[name=categories]").forEach((box) => { box.checked = chosen.includes(box.value); });
    }
    if (kind === "todo") {
      form.elements.due_at.value = target.dataset.todoDue;
      form.querySelector("[data-todo-done]").hidden = target.dataset.todo !== "1";
    }
    if (kind === "meeting") {
      const people = JSON.parse(target.dataset.people);
      if (!people.length) { window.alert("There's nobody else on this conversation to invite yet."); return; }
      form.elements.title.value = `Meeting: ${target.dataset.title}`;
      const list = form.querySelector("[data-people-list]");
      list.textContent = "";
      people.forEach((p) => {
        const label = document.createElement("label");
        label.className = "mp-people-opt";
        const box = document.createElement("input");
        box.type = "checkbox";
        box.name = "attendee_ids";
        box.value = p.id;
        box.checked = true;
        label.append(box, ` ${p.name}${p.company ? ` (${p.company})` : ""}`);
        list.appendChild(label);
      });
    }
    dialog.showModal();
  };

  document.querySelectorAll(".mp-dialog [data-close]").forEach((b) => {
    b.addEventListener("click", () => b.closest("dialog").close());
  });

  // Deferred so the click that asked for it doesn't immediately close it.
  const openAddPeople = () => setTimeout(() => {
    const button = document.querySelector(".mp-add-people-btn");
    if (button) button.parentElement.open = true;
  });
  const url = new URL(window.location.href);
  if (url.searchParams.has("people")) {
    openAddPeople();
    url.searchParams.delete("people");
    window.history.replaceState(null, "", url);
  }

  const flagList = document.getElementById("mp-flag-list");
  flagList.addEventListener("click", (e) => {
    const choice = e.target.closest("[data-color]");
    if (!choice) return;
    e.preventDefault();
    menu.hidden = true;
    quick.elements.color.value = choice.dataset.color;
    send("flag");
  });

  const showMenu = (row, x, y) => {
    target = row;
    const label = (action, text) => { menu.querySelector(`[data-action=${action}] .mp-menu-text`).textContent = text; };
    const icon = (action, glyph) => { menu.querySelector(`[data-action=${action}] .mp-menu-icon`).textContent = glyph; };
    label("unread", row.dataset.unread === "1" ? "Mark as read" : "Mark as unread");
    label("flag", "Flag");
    const color = row.dataset.flagColor;
    const flagItem = menu.querySelector("[data-action=flag]");
    flagItem.setAttribute("aria-expanded", "false");
    flagItem.querySelector("svg").setAttribute("class", `mp-flag-svg flag-${color || "none"}`);
    flagList.hidden = true;
    flagList.querySelectorAll("[data-color]").forEach((b) => b.classList.toggle("current", b.dataset.color === color));
    flagList.querySelector(".mp-flag-remove").hidden = !color;
    label("save", row.dataset.saved === "1" ? "Remove from Favorites" : "Add to Favorites (star)");
    label("todo", row.dataset.todo === "1" ? "Edit to-do\u2026" : "Add to To-Dos\u2026");
    label("archive", archivedView ? "Restore from Archive" : "Archive");
    icon("save", row.dataset.saved === "1" ? "\u2605" : "\u2606");
    icon("archive", archivedView ? "\u21a9\ufe0f" : "\ud83d\uddc2\ufe0f");
    menu.querySelector("[data-action=meeting]").hidden = JSON.parse(row.dataset.people).length === 0;
    menu.querySelector("[data-action=people]").hidden = row.dataset.canAdd !== "1";
    menu.hidden = false;
    menu.style.left = `${Math.min(x, window.innerWidth - menu.offsetWidth - 8)}px`;
    menu.style.top = `${Math.min(y, window.innerHeight - menu.offsetHeight - 8)}px`;
  };

  rows.forEach((row) => {
    row.addEventListener("contextmenu", (e) => {
      e.preventDefault();
      showMenu(row, e.clientX, e.clientY);
    });
  });

  document.addEventListener("click", (e) => {
    const more = e.target.closest("[data-open-menu]");
    if (more) {
      const box = more.getBoundingClientRect();
      showMenu(more.closest("[data-row]"), box.left, box.bottom + 2);
      return;
    }
    const opener = e.target.closest("[data-open-dialog]");
    if (opener) {
      target = opener.closest("[data-thread-id]");
      openDialog(opener.dataset.openDialog);
    }
    if (!menu.contains(e.target)) menu.hidden = true;
  }, { signal });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") menu.hidden = true; }, { signal });

  menu.addEventListener("click", (e) => {
    const action = e.target.closest("[data-action]")?.dataset.action;
    if (!action) return;
    if (action === "flag") {
      // Open the color list in place, keeping the menu on screen.
      flagList.hidden = !flagList.hidden;
      e.target.closest("[data-action]").setAttribute("aria-expanded", String(!flagList.hidden));
      const top = menu.getBoundingClientRect().top;
      menu.style.top = `${Math.max(8, Math.min(top, window.innerHeight - menu.offsetHeight - 8))}px`;
      return;
    }
    menu.hidden = true;
    if (action === "people") {
      // The people to pick from are on the conversation itself, so open it
      // there; if it isn't the open one, go to it first.
      if (isOpen(target)) openAddPeople();
      else window.location.href = `${target.querySelector(".mp-row-link").href}?people=1`;
    }
    if (action === "unread") send("toggle-unread", isOpen(target) ? listUrl : null);
    if (action === "save") send("toggle-save");
    if (action === "archive" && (archivedView || window.confirm("Archive this conversation? You can restore it later from Archived."))) send(archivedView ? "restore" : "delete", isOpen(target) ? listUrl : null);
    if (action === "rename") {
      const name = window.prompt("Name for this conversation (leave blank to clear):", target.dataset.rename);
      if (name !== null) send("rename", null, name);
    }
    if (["categorize", "todo", "meeting"].includes(action)) openDialog(action);
  });

  // Search box and the filter bar work together. A filter is "" (all),
  // "unread", "flagged", "todo" or "cat:<name>".
  const search = document.getElementById("mp-search");
  const rail = document.getElementById("mp-rail");
  const catButton = document.getElementById("mp-cat-button");
  const catList = document.getElementById("mp-cat-list");
  const filterNow = document.getElementById("mp-filter-now");
  const noMatch = document.getElementById("mp-no-match");
  const listPage = document.getElementById("mp-rail-all").href;
  let filter = sessionStorage.getItem("mpFilter") || "";
  if (archivedView) filter = "";
  let bodyHits = new Set();
  const passes = (row) => {
    if (!filter) return true;
    // The open conversation stays listed, even once reading it clears "unread".
    if (row.classList.contains("active")) return true;
    if (filter === "unread") return row.dataset.unread === "1";
    if (filter === "flagged") return row.dataset.flagged === "1";
    if (filter === "todo") return row.dataset.todo === "1";
    return JSON.parse(row.dataset.categories).includes(filter.slice(4));
  };
  const filterName = () => ({ unread: "Unread", flagged: "Flagged", todo: "To-Dos" })[filter] || filter.slice(4);

  // Which sections are folded away, remembered on this device.
  let collapsed = [];
  try { collapsed = JSON.parse(localStorage.getItem("mpCollapsed")) || []; } catch (e) { collapsed = []; }

  const apply = () => {
    const q = search.value.trim().toLowerCase();
    let shown = 0;
    rows.forEach((row) => {
      const matches = !q || row.dataset.search.includes(q) || bodyHits.has(Number(row.dataset.threadId));
      row.hidden = !(passes(row) && matches);
      if (!row.hidden) shown += 1;
    });
    const filtering = Boolean(q || filter);
    scroll.querySelectorAll(".mp-section-head").forEach((head) => {
      // Searching or filtering opens every section so no match stays hidden.
      const closed = !filtering && collapsed.includes(head.dataset.section);
      let next = head.nextElementSibling;
      let any = false;
      let unread = 0;
      while (next && !next.classList.contains("mp-section-head")) {
        if (next.matches("[data-row]")) {
          if (!next.hidden) any = true;
          if (next.dataset.unread === "1") unread += 1;
          if (closed) next.hidden = true;
        } else if (next.matches(".mp-empty")) {
          next.hidden = filtering || closed;
        }
        next = next.nextElementSibling;
      }
      head.hidden = filtering && !any;
      head.setAttribute("aria-expanded", String(!closed));
      const badge = head.querySelector(".mp-section-unread");
      badge.textContent = `${unread} unread`;
      badge.hidden = !(closed && unread);
    });
    noMatch.hidden = !(filtering && shown === 0);
    rail.querySelectorAll("[data-filter]").forEach((button) => {
      button.classList.toggle("active", !archivedView && button.dataset.filter === filter);
    });
    catButton.classList.toggle("active", filter.startsWith("cat:"));
    if (!archivedView) {
      filterNow.hidden = !filter;
      filterNow.querySelector("strong").textContent = filterName();
    }
  };

  scroll.querySelectorAll(".mp-section-head").forEach((head) => {
    head.addEventListener("click", () => {
      const key = head.dataset.section;
      collapsed = collapsed.includes(key) ? collapsed.filter((k) => k !== key) : [...collapsed, key];
      try { localStorage.setItem("mpCollapsed", JSON.stringify(collapsed)); } catch (e) { /* private window */ }
      apply();
    });
  });

  catButton.addEventListener("click", (e) => {
    e.stopPropagation();
    catList.hidden = !catList.hidden;
    catButton.setAttribute("aria-expanded", String(!catList.hidden));
  });
  const closeCategories = () => { catList.hidden = true; catButton.setAttribute("aria-expanded", "false"); };
  document.addEventListener("click", (e) => { if (!catList.contains(e.target)) closeCategories(); }, { signal });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeCategories(); }, { signal });
  document.querySelectorAll("[data-filter]").forEach((button) => {
    button.addEventListener("click", (e) => {
      filter = button.dataset.filter;
      sessionStorage.setItem("mpFilter", filter);
      closeCategories();
      // Filters are for current conversations, so leave Archived to use one.
      if (archivedView) { if (button.tagName !== "A") window.location.href = listPage; return; }
      e.preventDefault();
      apply();
    });
  });

  let timer = null;
  search.addEventListener("input", () => {
    bodyHits = new Set();
    apply();
    clearTimeout(timer);
    const q = search.value.trim();
    if (q.length < 2) return;
    timer = setTimeout(() => {
      fetch(`/app/messages/search?q=${encodeURIComponent(q)}`, { headers: { Accept: "application/json" } })
        .then((r) => (r.ok ? r.json() : null))
        .then((data) => {
          if (!data || search.value.trim() !== q) return;
          bodyHits = new Set(data.thread_ids);
          apply();
        })
        .catch(() => {});
    }, 250);
  });

  apply();

  // Some actions still load a new page, so put the list back where it
  // was. An unread one drops from the top to its alphabetical spot once
  // opened; follow it there if that takes it out of view.
  scroll.scrollTop = Number(sessionStorage.getItem("mpListScroll")) || 0;
  const active = scroll.querySelector(".mp-row.active");
  if (active && !active.hidden) {
    const box = scroll.getBoundingClientRect();
    const row = active.getBoundingClientRect();
    if (row.top < box.top || row.bottom > box.bottom) {
      scroll.scrollTop += row.top - box.top - (box.height - row.height) / 2;
    }
  }
  window.addEventListener("pagehide", () => sessionStorage.setItem("mpListScroll", scroll.scrollTop), { signal });
  };

  let round = new AbortController();
  setup(round.signal);

  // "Show earlier messages": add them above without moving what's being read.
  document.addEventListener("click", async (e) => {
    const button = e.target.closest(".mp-earlier");
    if (!button || button.disabled) return;
    const list = button.closest(".msg-list");
    button.disabled = true;
    button.textContent = "Loading\u2026";
    try {
      const reply = await fetch(`/app/messages/${list.dataset.threadId}/earlier?before=${button.dataset.before}`);
      if (!reply.ok || reply.redirected) throw new Error("no earlier messages");
      const older = document.createElement("template");
      older.innerHTML = await reply.text();
      const fromBottom = list.scrollHeight - list.scrollTop;
      let placed = 0;
      const hold = () => { list.scrollTop = list.scrollHeight - fromBottom; placed = list.scrollTop; };
      // Pictures arrive late; keep the place unless the reader has moved.
      older.content.querySelectorAll("img").forEach((img) => {
        img.loading = "eager";
        img.addEventListener("load", () => { if (Math.abs(list.scrollTop - placed) < 2) hold(); });
      });
      button.replaceWith(older.content);
      hold();
    } catch (err) {
      button.disabled = false;
      button.textContent = "Couldn't load. Try again";
    }
  });

  // ---- switching conversations in place ----------------------------------
  const shell = document.querySelector(".mp-shell");
  if (!shell || !window.fetch || !window.AbortController) return;
  let loading = null;
  let shownPath = window.location.pathname + window.location.search;

  // The BuyersForce atom over the conversation, if it takes more than a moment.
  let waiting = null;
  const showLoading = () => {
    const pane = shell.querySelector(".mp-detail");
    const atom = document.getElementById("bf-nav-loading");
    if (!pane || !atom || pane.querySelector(".mp-loading")) return;
    const cover = document.createElement("div");
    cover.className = "mp-loading";
    cover.setAttribute("role", "status");
    cover.append(...[...atom.children].map((child) => child.cloneNode(true)));
    pane.appendChild(cover);
  };

  // Gets the other conversation's page and puts its Messages panel on screen.
  // Anything unexpected (signed out, no access, offline) loads it normally.
  const show = async (href, addToHistory) => {
    if (loading) loading.abort();
    const request = loading = new AbortController();
    clearTimeout(waiting);
    waiting = setTimeout(showLoading, 150);
    let next;
    let page;
    try {
      const reply = await fetch(href, { signal: request.signal, headers: { Accept: "text/html" } });
      if (!reply.ok || reply.redirected) throw new Error("not a conversation");
      page = new DOMParser().parseFromString(await reply.text(), "text/html");
      next = page.querySelector(".mp-shell");
      if (!next) throw new Error("not a conversation");
    } catch (e) {
      if (e.name !== "AbortError") { clearTimeout(waiting); window.location.href = href; }
      return;
    }
    if (request !== loading) return; // a later click has taken over
    clearTimeout(waiting);
    const oldScroll = shell.querySelector(".mp-scroll");
    const top = oldScroll ? oldScroll.scrollTop : 0;
    const oldSearch = document.getElementById("mp-search");
    const query = oldSearch ? oldSearch.value : "";
    const typing = document.activeElement === oldSearch;

    round.abort();
    round = new AbortController();
    next.querySelectorAll("script").forEach((script) => script.remove());
    shell.replaceChildren(...[...next.childNodes].map((node) => document.adoptNode(node)));
    document.title = page.title;
    if (addToHistory) window.history.pushState(null, "", href);
    shownPath = window.location.pathname + window.location.search;
    sessionStorage.setItem("mpListScroll", top);
    setup(round.signal);
    // app.js rewires the message box, new-message checks and unread badge.
    document.dispatchEvent(new CustomEvent("bf:conversation", { detail: shell }));
    const search = document.getElementById("mp-search");
    if (search && query) {
      search.value = query;
      search.dispatchEvent(new Event("input"));
      if (typing) search.focus();
    }
  };

  // On the panel itself, so it runs before the page-wide "loading" overlay.
  shell.addEventListener("click", (e) => {
    const link = e.target.closest(".mp-row-link");
    if (!link || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    shell.querySelectorAll(".mp-row.active").forEach((row) => row.classList.remove("active"));
    link.closest(".mp-row").classList.add("active");
    show(link.href, link.href !== window.location.href);
  });
  window.addEventListener("popstate", () => {
    if (window.location.pathname + window.location.search !== shownPath) show(window.location.href, false);
  });
})();
