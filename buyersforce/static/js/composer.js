// Message box: formatting, + attach, emoji and voice to text. The server
// rebuilds whatever this sends (richtext.py), so nothing here is trusted.
(function () {
  const EMOJI = "😀 😄 😁 😂 🙂 😉 😊 😍 😎 🤔 😅 😬 😢 😮 🙄 😴 👍 👎 👏 🙌 🙏 🤝 👋 💪 ✅ ❌ ❓ ❗ ⭐ 🔥 🎉 💡 📅 ⏰ 📎 📞 📧 💰 📈 🚀".split(" ");
  const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;

  let round = null;

  // Runs at page load, and again when Messages swaps in another conversation.
  function wire(root) {
    if (round) round.abort();
    round = new AbortController();
    const signal = round.signal;
    root.querySelectorAll("[data-composer]").forEach(function (box) {
    const area = box.querySelector("textarea");
    const hidden = box.querySelector('input[name="body_html"]');
    const file = box.querySelector(".composer-file");
    const fileNote = box.querySelector("[data-file-note]");
    const voiceNote = box.querySelector("[data-voice-note]");
    const mic = box.querySelector("[data-voice]");

    const editor = document.createElement("div");
    editor.className = "composer-input";
    editor.contentEditable = "true";
    editor.setAttribute("role", "textbox");
    editor.setAttribute("aria-multiline", "true");
    editor.setAttribute("aria-label", "Message");
    editor.dataset.placeholder = area.placeholder;
    area.hidden = true;
    area.after(editor);
    box.querySelectorAll(".composer-btn[hidden]").forEach((b) => { if (b !== mic || Speech) b.hidden = false; });
    if (area.autofocus) editor.focus();

    // Remember the cursor, so a menu or the microphone types in the right place.
    let saved = null;
    document.addEventListener("selectionchange", function () {
      const sel = window.getSelection();
      if (!sel.rangeCount || !editor.contains(sel.anchorNode)) return;
      saved = sel.getRangeAt(0).cloneRange();
      box.querySelectorAll("[data-cmd]").forEach((b) => b.setAttribute("aria-pressed", document.queryCommandState(b.dataset.cmd)));
    }, { signal });
    function restore() {
      const sel = window.getSelection();
      // Already in the message: leave it, or a "bold off" just chosen is lost.
      if (document.activeElement === editor && editor.contains(sel.anchorNode)) return;
      editor.focus();
      if (saved) { sel.removeAllRanges(); sel.addRange(saved); }
    }
    function run(command, value) {
      restore();
      document.execCommand(command, false, value);
      tidy();
    }
    function tidy() {
      if (!editor.textContent && !editor.querySelector("li")) editor.innerHTML = "";
    }
    editor.addEventListener("input", tidy);

    // A half-typed reply waits for you if you look at another conversation.
    const thread = box.closest("[data-thread-id]");
    const draftKey = thread && `mpDraft:${thread.dataset.threadId}`;
    if (draftKey) {
      editor.innerHTML = sessionStorage.getItem(draftKey) || "";
      editor.addEventListener("input", () => {
        if (editor.innerHTML) sessionStorage.setItem(draftKey, editor.innerHTML);
        else sessionStorage.removeItem(draftKey);
      });
    }
    editor.addEventListener("paste", function (e) {
      e.preventDefault();
      document.execCommand("insertText", false, e.clipboardData.getData("text/plain"));
    });
    editor.addEventListener("drop", (e) => e.preventDefault());

    function closeMenus(except) {
      box.querySelectorAll("[data-menu]").forEach(function (menu) {
        if (menu === except) return;
        menu.hidden = true;
        box.querySelector(`[data-pop="${menu.dataset.menu}"]`).setAttribute("aria-expanded", "false");
      });
    }
    const emojiMenu = box.querySelector('[data-menu="emoji"]');
    EMOJI.forEach(function (face) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "composer-btn";
      b.textContent = face;
      b.addEventListener("click", () => { run("insertText", face); closeMenus(); });
      emojiMenu.appendChild(b);
    });

    // Buttons must not take the cursor out of the message.
    box.querySelector(".composer-bar").addEventListener("mousedown", function (e) {
      if (e.target.closest("button:not([type=submit])")) e.preventDefault();
    });
    box.querySelectorAll("[data-cmd]").forEach((b) => b.addEventListener("click", function () {
      run(b.dataset.cmd);
      b.setAttribute("aria-pressed", document.queryCommandState(b.dataset.cmd));
    }));
    box.querySelectorAll("[data-pop]").forEach((b) => b.addEventListener("click", function () {
      const menu = box.querySelector(`[data-menu="${b.dataset.pop}"]`);
      closeMenus(menu);
      menu.hidden = !menu.hidden;
      b.setAttribute("aria-expanded", !menu.hidden);
    }));
    box.querySelectorAll("[data-font]").forEach((b) => b.addEventListener("click", function () {
      run("fontName", b.dataset.font);
      closeMenus();
    }));
    document.addEventListener("click", (e) => { if (!box.querySelector(".composer-bar").contains(e.target)) closeMenus(); }, { signal });
    box.addEventListener("keydown", (e) => { if (e.key === "Escape") closeMenus(); });

    // + attach
    function showFile() {
      const chosen = file.files[0];
      fileNote.hidden = !chosen;
      fileNote.querySelector("span").textContent = chosen ? `📎 ${chosen.name}` : "";
    }
    file.addEventListener("change", showFile);
    file.parentNode.addEventListener("keydown", function (e) {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); file.click(); }
    });
    fileNote.querySelector("button").addEventListener("click", () => { file.value = ""; showFile(); });

    // Voice to text: the browser does the listening and writes the words.
    let listener = null;
    function stopped() {
      listener = null;
      mic.classList.remove("listening");
      mic.setAttribute("aria-pressed", "false");
    }
    function say(text) {
      voiceNote.textContent = text;
      voiceNote.hidden = !text;
    }
    if (Speech) {
      mic.addEventListener("click", function () {
        if (listener) { listener.stop(); return; }
        const current = new Speech();
        current.continuous = true;
        current.lang = navigator.language || "en-US";
        current.onresult = function (e) {
          for (let i = e.resultIndex; i < e.results.length; i++) {
            if (!e.results[i].isFinal) continue;
            const words = e.results[i][0].transcript.trim();
            if (words) run("insertText", (editor.textContent && !/\s$/.test(editor.textContent) ? " " : "") + words);
          }
        };
        let problem = "";
        current.onerror = function (e) {
          if (e.error === "not-allowed" || e.error === "service-not-allowed") problem = "Microphone is blocked. Allow it in your browser settings to use voice to text.";
          else if (e.error !== "aborted" && e.error !== "no-speech") problem = "Voice to text isn't available right now.";
        };
        current.onend = function () { stopped(); say(problem); };
        listener = current;
        mic.classList.add("listening");
        mic.setAttribute("aria-pressed", "true");
        say("Listening… click the microphone again to stop.");
        current.start();
      });
    }

    // Stop listening if this conversation leaves the screen.
    signal.addEventListener("abort", () => { if (listener) listener.abort(); });

    // Send
    box.closest("form").addEventListener("submit", function () {
      if (listener) listener.abort();
      hidden.value = editor.innerHTML;
      area.value = editor.innerText;
      if (draftKey) sessionStorage.removeItem(draftKey);
    });
    });
  }

  wire(document);
  document.addEventListener("bf:conversation", (e) => wire(e.detail));
  // Signed out: drop any drafts left in this tab.
  if (!document.body.dataset.loggedIn) {
    Object.keys(sessionStorage).filter((k) => k.startsWith("mpDraft:")).forEach((k) => sessionStorage.removeItem(k));
  }
})();
