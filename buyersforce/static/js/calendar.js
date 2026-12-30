// Calendar page: the add/edit form and the details pop-up. All text from
// other people goes in with textContent, never innerHTML.
(function () {
  const config = JSON.parse(document.getElementById("calData").textContent);
  const formBox = document.getElementById("calForm");
  const form = formBox.querySelector("form");
  const viewBox = document.getElementById("calView");
  const error = form.querySelector(".cal-error");
  const field = (name) => form.elements[name];
  const all = (selector) => [...form.querySelectorAll(selector)];
  const who = form.querySelector("#calWho");
  const suggest = form.querySelector("[data-suggest]");
  const guestList = form.querySelector("[data-guests]");
  const duration = form.querySelector("#calDuration");
  const roomSelect = form.querySelector("#calRoom");
  let guests = [];
  let rooms = config.rooms.slice();

  const el = (tag, text, className) => {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (className) node.className = className;
    return node;
  };
  const minutes = (value) => { const [h, m] = value.split(":").map(Number); return h * 60 + m; };
  const pad = (n) => String(n).padStart(2, "0");
  const dayNumber = (value) => Date.parse(value + "T00:00:00Z") / 86400000;
  const dayText = (n) => new Date(n * 86400000).toISOString().slice(0, 10);

  // ---- which fields show
  function refresh() {
    const task = field("kind").value === "task";
    const allDay = field("all_day").checked;
    const repeat = field("repeat").value;
    const online = field("location_type").value !== "place";
    all("[data-meeting], [data-timed], [data-place], [data-online]").forEach((node) => {
      node.hidden = (node.hasAttribute("data-meeting") && task) ||
        (node.hasAttribute("data-timed") && allDay) ||
        (node.hasAttribute("data-place") && online) ||
        (node.hasAttribute("data-online") && !online);
    });
    form.querySelector('[data-label="start"]').textContent = task ? "Due date" : "Start date";
    form.querySelector('[data-label="time"]').textContent = task ? "Due time" : "Start time";
    form.querySelector(".cal-repeat").hidden = repeat === "none";
    form.querySelector("[data-every]").hidden = repeat === "weekdays";
    form.querySelector("[data-weekly]").hidden = repeat !== "weekly";
    form.querySelector("[data-unit]").textContent =
      { daily: "day(s)", weekly: "week(s)", yearly: "year(s)" }[repeat] || "month(s)";
    all("[data-ends]").forEach((node) => { node.hidden = node.dataset.ends !== field("repeat_ends").value; });
    all("[data-kind]").forEach((b) => b.classList.toggle("on", b.dataset.kind === field("kind").value));
    refreshRooms();
    const name = task ? "task" : "meeting";
    form.querySelector("#calFormTitle").textContent = (field("id").value ? "Edit " : "New ") + name;
  }

  // the pick list for the chosen service: my saved links, then "add one"
  function refreshRooms() {
    const provider = field("location_type").value;
    const mine = rooms.filter((r) => r.provider === provider);
    const current = roomSelect.value;
    const service = roomSelect.form.elements.location_type.selectedOptions[0].text;
    roomSelect.replaceChildren(
      new Option(mine.length ? `Choose one of my ${service} links…` : `No ${service} links saved yet`, ""),
      ...mine.map((r) => new Option(r.label, r.id)),
      new Option("+ Add a link to my list…", "new"));
    // keep the choice, or show which saved link this meeting already uses
    const used = mine.find((r) => r.details === field("invite_text").value);
    if (current === "new") roomSelect.value = "new";
    else if (used) roomSelect.value = used.id;
    const adding = roomSelect.value === "new";
    form.querySelector("[data-room-add]").hidden = !adding;
    form.querySelector("[data-room-delete]").hidden = adding || !roomSelect.value;
  }

  // ---- duration keeps start and end in step
  function length() {
    if (!field("start_time").value || !field("end_time").value) return null;
    return (dayNumber(field("end_date").value) - dayNumber(field("start_date").value)) * 1440 +
      minutes(field("end_time").value) - minutes(field("start_time").value);
  }
  function showDuration() {
    const value = String(length());
    duration.value = [...duration.options].some((o) => o.value === value) ? value : "";
  }
  function setEnd(mins) {
    if (!field("start_time").value || !field("start_date").value) return;
    const total = minutes(field("start_time").value) + mins;
    field("end_date").value = dayText(dayNumber(field("start_date").value) + Math.floor(total / 1440));
    field("end_time").value = `${pad(Math.floor(total / 60) % 24)}:${pad(total % 60)}`;
  }
  let lastLength = 60;
  let lastDays = 0;
  const remember = () => {
    const now = length();
    if (now > 0) lastLength = now;
    if (field("end_date").value && field("start_date").value) {
      lastDays = Math.max(0, dayNumber(field("end_date").value) - dayNumber(field("start_date").value));
    }
    showDuration();
  };
  duration.addEventListener("change", () => { if (duration.value) { setEnd(Number(duration.value)); remember(); } });
  field("start_time").addEventListener("change", () => { setEnd(lastLength); remember(); });
  field("start_date").addEventListener("change", () => {
    if (!field("start_date").value) return;
    field("end_date").value = dayText(dayNumber(field("start_date").value) + lastDays);
    showDuration();
  });
  field("end_time").addEventListener("change", remember);
  field("end_date").addEventListener("change", remember);
  form.addEventListener("change", (e) => {
    if (!["calWho", "calRoom", "calRoomName", "calRoomLink"].includes(e.target.id)) refresh();
  });
  all("[data-kind]").forEach((b) => b.addEventListener("click", () => { field("kind").value = b.dataset.kind; refresh(); }));

  // ---- attendees
  function drawGuests() {
    guestList.replaceChildren(...guests.map((guest) => {
      const chip = el("span", guest.company ? `${guest.name} · ${guest.company}` : guest.name, "cal-guest");
      const remove = el("button", "×");
      remove.type = "button";
      remove.setAttribute("aria-label", `Remove ${guest.name}`);
      remove.addEventListener("click", () => { guests = guests.filter((x) => x !== guest); drawGuests(); });
      chip.appendChild(remove);
      return chip;
    }));
  }
  function addGuest(guest) {
    if (!guests.some((x) => x.value === guest.value)) guests.push(guest);
    who.value = "";
    suggest.hidden = true;
    drawGuests();
  }
  function addTyped() {
    const emails = who.value.split(/[,;\s]+/).filter((x) => /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(x));
    emails.forEach((email) => addGuest({ value: "e:" + email.toLowerCase(), name: email.toLowerCase() }));
    return emails.length > 0;
  }
  let timer = null;
  who.addEventListener("input", () => {
    clearTimeout(timer);
    const q = who.value.trim();
    if (q.length < 2) { suggest.hidden = true; return; }
    timer = setTimeout(async () => {
      const reply = await fetch(`${config.urls.people}?q=${encodeURIComponent(q)}`);
      if (!reply.ok || who.value.trim() !== q) return;
      const { people } = await reply.json();
      suggest.replaceChildren(...people.map((person) => {
        const button = el("button", person.company ? `${person.name} · ${person.company}` : person.name);
        button.type = "button";
        button.addEventListener("click", () => addGuest(person));
        return button;
      }));
      if (!people.length) suggest.appendChild(el("div", "No one found. Type a full email address to invite them.", "hint"));
      suggest.hidden = false;
    }, 250);
  });
  who.addEventListener("keydown", (e) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    if (!addTyped()) {
      const first = suggest.querySelector("button");
      if (first && !suggest.hidden) first.click();
    }
  });
  who.addEventListener("blur", () => { if (who.value.includes("@")) addTyped(); });

  // ---- saved meeting links
  const roomName = form.querySelector("#calRoomName");
  const roomLink = form.querySelector("#calRoomLink");
  const roomError = form.querySelector("[data-room-error]");
  roomSelect.addEventListener("change", () => {
    const room = rooms.find((r) => String(r.id) === roomSelect.value);
    if (room) field("invite_text").value = room.details;
    roomError.hidden = true;
    refreshRooms();
    if (roomSelect.value === "new") roomName.focus();
  });
  async function addRoom() {
    const body = new FormData();
    body.append("provider", field("location_type").value);
    body.append("label", roomName.value);
    body.append("details", roomLink.value);
    let result;
    try {
      result = await (await fetch(config.urls.roomAdd, { method: "POST", body })).json();
    } catch (err) {
      result = { ok: false, message: "That didn't save. Check your connection and try again." };
    }
    roomError.hidden = result.ok;
    roomError.textContent = result.ok ? "" : result.message;
    if (!result.ok) return;
    rooms.push(result.room);
    rooms.sort((a, b) => a.label.localeCompare(b.label));
    roomName.value = roomLink.value = "";
    field("invite_text").value = result.room.details;
    roomSelect.value = "";
    refreshRooms();
    roomSelect.value = result.room.id;
    refreshRooms();
  }
  form.querySelector("[data-room-save]").addEventListener("click", addRoom);
  roomName.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); addRoom(); } });
  form.querySelector("[data-room-delete]").addEventListener("click", async () => {
    const room = rooms.find((r) => String(r.id) === roomSelect.value);
    if (!room || !confirm(`Remove "${room.label}" from your list?`)) return;
    const reply = await fetch(config.urls.roomDelete.replace("/0/", `/${room.id}/`), { method: "POST" });
    if (!reply.ok) return;
    rooms = rooms.filter((r) => r !== room);
    if (field("invite_text").value === room.details) field("invite_text").value = "";
    roomSelect.value = "";
    refreshRooms();
  });

  // ---- open and save
  function openForm(values) {
    form.reset();
    roomSelect.replaceChildren();
    form.querySelector("[data-room-error]").hidden = true;
    error.hidden = true;
    suggest.hidden = true;
    guests = (values.attendees || []).slice();
    ["id", "kind", "title", "description", "start_date", "start_time", "end_date", "end_time", "timezone",
      "repeat", "repeat_interval", "location_type", "location", "invite_text"].forEach((name) => {
      field(name).value = values[name] == null ? "" : values[name];
    });
    field("all_day").checked = !!values.all_day;
    if (!field("start_time").value) field("start_time").value = "09:00";
    if (!field("end_time").value) field("end_time").value = "10:00";
    if (!field("repeat_interval").value) field("repeat_interval").value = 1;
    const days = (values.repeat_days || "").split(",");
    all('[name="repeat_days"]').forEach((box) => { box.checked = days.includes(box.value); });
    if (!values.repeat_days && field("start_date").value) {
      const monday0 = (new Date(field("start_date").value + "T00:00:00Z").getUTCDay() + 6) % 7;
      all('[name="repeat_days"]')[monday0].checked = true;
    }
    field("repeat_ends").value = values.repeat_until ? "on" : values.repeat_count ? "after" : "never";
    field("repeat_until").value = values.repeat_until || "";
    if (values.repeat_count) field("repeat_count").value = values.repeat_count;
    if (values.color) field("color").value = values.color;
    const lead = values.id ? values.reminder_minutes : 15;
    field("reminder").value = lead == null ? "" : lead;
    lastLength = 60;
    lastDays = 0;
    remember();
    drawGuests();
    refresh();
    formBox.showModal();
    formBox.scrollTop = 0;
    field("title").focus();
  }

  function openNew(kind, date, time, allDay) {
    let day = date || (config.view === "day" ? config.anchor : config.today);
    const start = time == null ? 540 : time;
    openForm({
      kind, start_date: day, end_date: day, all_day: allDay, timezone: config.timezone, repeat: "none",
      location_type: "place",
      start_time: `${pad(Math.floor(start / 60))}:${pad(start % 60)}`,
      end_time: `${pad(Math.floor((start + 60) / 60) % 24)}:${pad(start % 60)}`,
    });
    if (start >= 1380) { setEnd(60); remember(); }
  }

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    addTyped();
    // lets the alarm also show as a desktop notification
    if (field("reminder").value !== "" && window.Notification && Notification.permission === "default") {
      Notification.requestPermission();
    }
    const save = form.querySelector('[type="submit"]');
    const body = new FormData(form);
    guests.forEach((guest) => body.append("attendees", guest.value));
    save.disabled = true;
    let result;
    try {
      const reply = await fetch(config.urls.save, { method: "POST", body });
      result = await reply.json();
    } catch (err) {
      result = { ok: false, message: "That didn't save. Check your connection and try again." };
    }
    if (result.ok) {
      window.location.assign(result.url);
      return;
    }
    save.disabled = false;
    error.textContent = result.message;
    error.hidden = false;
    formBox.scrollTop = 0;
  });

  // ---- details pop-up
  function postButton(label, url, fields, className, ask) {
    const post = el("form");
    post.method = "post";
    post.action = url;
    Object.entries({ next: config.next, ...fields }).forEach(([name, value]) => {
      const input = el("input");
      input.type = "hidden";
      input.name = name;
      input.value = value;
      post.appendChild(input);
    });
    post.appendChild(el("button", label, `btn btn-sm ${className}`));
    if (ask) post.addEventListener("submit", (e) => { if (!confirm(ask)) e.preventDefault(); });
    return post;
  }
  const withId = (url, id) => url.replace("/0/", `/${id}/`);

  function reminderPicker(item) {
    const post = el("form", "", "cal-line");
    post.method = "post";
    post.action = withId(config.urls.remind, item.id);
    const next = el("input");
    next.type = "hidden";
    next.name = "next";
    next.value = config.next;
    const pick = el("select");
    pick.name = "reminder";
    pick.setAttribute("aria-label", "Remind me");
    pick.append(new Option("None", ""), ...config.reminders.map(([mins, label]) => new Option(label, mins)));
    pick.value = item.reminder == null ? "" : item.reminder;
    pick.addEventListener("change", () => post.submit());
    post.append(el("b", "Remind me"), pick, next);
    return post;
  }

  function openItem(item) {
    viewBox.querySelector("h3").textContent = item.title;
    const body = viewBox.querySelector("[data-body]");
    const actions = viewBox.querySelector(".cal-view-actions");
    body.replaceChildren();
    actions.replaceChildren();
    const line = (label, value) => {
      if (!value) return null;
      const row = el("div", "", "cal-line");
      row.appendChild(el("b", label));
      row.appendChild(el("span", value));
      body.appendChild(row);
      return row;
    };
    line("When", item.when);
    line("Repeats", item.repeat);
    if (item.mine) line("Reminder", item.reminder_text);
    else if (item.source === "event") body.appendChild(reminderPicker(item));
    if (item.kind === "meeting" && item.organizer) line("Organizer", item.organizer);
    if (item.status) line("Status", item.status === "requested" ? "Waiting for confirmation" : "Confirmed");
    line("Where", item.location || item.provider);
    if (item.join_url && /^https?:\/\//i.test(item.join_url)) {
      const link = el("a", `Join ${item.provider}`, "btn btn-primary btn-sm");
      link.href = item.join_url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      body.appendChild(link);
    }
    line("Invite", item.invite_text);
    if ((item.guests || []).length) {
      const list = line("Attendees", " ").querySelector("span");
      list.textContent = "";
      item.guests.forEach((x) => {
        const row = el("div", `${x.name} `);
        row.appendChild(el("span", `(${x.response})`, `cal-rsvp-${x.response}`));
        list.appendChild(row);
      });
    }
    line("Notes", item.description);

    if (item.source === "event") {
      if (item.response) {
        actions.appendChild(postButton("Accept", withId(config.urls.accept, item.id), {},
          item.response === "accepted" ? "btn-primary" : "btn-ghost"));
        actions.appendChild(postButton("Decline", withId(config.urls.decline, item.id), {},
          item.response === "declined" ? "btn-primary" : "btn-ghost"));
      }
      if (item.mine) {
        const gone = withId(config.urls.remove, item.id);
        if (item.repeat) {
          actions.appendChild(postButton("Delete this date", gone, { day: item.day, scope: "one" }, "btn-ghost", "Delete just this date?"));
          actions.appendChild(postButton("Delete all", gone, { day: item.day, scope: "all" }, "btn-danger", "Delete every date in this series?"));
        } else {
          actions.appendChild(postButton("Delete", gone, { day: item.day, scope: "all" }, "btn-danger", "Delete this?"));
        }
        if (item.kind === "task") {
          actions.appendChild(postButton(item.done ? "Mark not done" : "Mark done", withId(config.urls.done, item.id), { day: item.day }, "btn-success"));
        }
        const edit = el("button", item.repeat ? "Edit series" : "Edit", "btn btn-sm btn-secondary");
        edit.type = "button";
        edit.addEventListener("click", () => { viewBox.close(); openForm(item.edit); });
        actions.appendChild(edit);
      }
    } else if (item.source === "thread") {
      const url = (action) => withId(config.urls.threadAction, item.id).replace("ACTION", action);
      if (item.mine) {
        actions.appendChild(postButton("Cancel meeting", url("cancel"), {}, "btn-danger", "Cancel this meeting?"));
      } else {
        actions.appendChild(postButton("Accept", url("accepted"), {}, item.response === "accepted" ? "btn-primary" : "btn-ghost"));
        actions.appendChild(postButton("Decline", url("declined"), {}, item.response === "declined" ? "btn-primary" : "btn-ghost"));
      }
    } else if (item.source === "request" && item.can_answer) {
      const url = (action) => withId(config.urls.requestAction, item.id).replace("ACTION", action);
      actions.appendChild(postButton("Confirm", url("confirmed"), {}, "btn-primary"));
      actions.appendChild(postButton("Decline", url("declined"), {}, "btn-ghost"));
    }
    if (item.link) {
      const open = el("a", "Open conversation", "btn btn-sm btn-secondary");
      open.href = item.link;
      actions.appendChild(open);
    }
    const close = el("button", "Close", "btn btn-sm btn-ghost");
    close.type = "button";
    close.addEventListener("click", () => viewBox.close());
    actions.prepend(close);
    viewBox.showModal();
  }

  document.addEventListener("click", (e) => {
    const chip = e.target.closest(".cal-chip, .cal-block");
    if (chip) { openItem(config.items[chip.dataset.key]); return; }
    const create = e.target.closest("[data-new]");
    if (create) { openNew(create.dataset.new); return; }
    if (e.target.closest("[data-close]")) { e.target.closest("dialog").close(); return; }
    // click an empty spot to add something there
    if (e.target.classList.contains("cal-col")) {
      const box = e.target.getBoundingClientRect();
      const slot = Math.floor(((e.clientY - box.top) / box.height) * 48) * 30;
      openNew("meeting", e.target.dataset.date, Math.max(0, slot));
    } else if (e.target.classList.contains("cal-cell")) {
      openNew("meeting", e.target.dataset.date, null, !!e.target.dataset.allDay);
    }
  });
  viewBox.addEventListener("click", (e) => { if (e.target === viewBox) viewBox.close(); });

  // the private "subscribe" link for other calendar apps
  const sync = document.getElementById("calSync");
  const feedUrl = document.getElementById("calFeedUrl");
  const feedCopy = document.getElementById("calFeedCopy");
  const feedApple = document.getElementById("calFeedApple");
  async function loadFeed(reset) {
    const body = new FormData();
    if (reset) body.set("reset", "1");
    try {
      const res = await (await fetch("/app/calendar/feed", { method: "POST", body })).json();
      feedUrl.value = res.ok ? res.url : res.message;
      if (res.ok) feedApple.href = res.webcal; else feedApple.removeAttribute("href");
    } catch (err) {
      feedUrl.value = "Couldn't get your link. Please try again.";
    }
  }
  document.querySelector("[data-sync]").addEventListener("click", () => { sync.showModal(); loadFeed(false); });
  feedCopy.addEventListener("click", async () => {
    feedUrl.select();
    try { await navigator.clipboard.writeText(feedUrl.value); } catch (err) { document.execCommand("copy"); }
    feedCopy.textContent = "Copied";
    setTimeout(() => { feedCopy.textContent = "Copy link"; }, 2000);
  });
  document.getElementById("calFeedReset").addEventListener("click", () => {
    if (confirm("Get a new link? Calendars using the old one will stop updating.")) loadFeed(true);
  });

  // open week and day views at the start of the working day
  const hours = document.querySelector(".cal-hours");
  if (hours) hours.scrollTop = hours.querySelector(".cal-hour").offsetHeight * Number(hours.dataset.scrollHour) - 10;
})();
