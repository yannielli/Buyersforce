// BuyersForce — small progressive-enhancement helpers (no build step, no deps)

// ---- Global "thinking" overlay, shown while a real page load is under
// way (a link navigation, or a form/button that submits for real --
// Start project, Add/Remove a vendor, etc.) so moving around the app
// never looks like a click did nothing. Deliberately does NOT fire for
// anything that doesn't actually leave this page -- a <details> toggle,
// a plain type="button" control, a link to "#", a new-tab or external
// link, or one of the few actions that just download a file (those are
// tagged data-no-loading below rather than guessed at here).
//
// A handful of spots navigate purely from JS (window.location = ...)
// after already calling preventDefault() on the triggering click/submit
// -- those can't be caught by the listeners below, so they call
// window.BFLoading.show() themselves right before navigating: the
// compare-selection buttons here, and the "ask a teammate" /
// template-switch redirects in project_detail.html and evaluations.html.
window.BFLoading = (function () {
  var overlay = document.getElementById("bf-nav-loading");
  var showTimer = null;
  var maxTimer = null;

  function show() {
    if (!overlay || overlay.classList.contains("is-visible")) { return; }
    clearTimeout(showTimer);
    showTimer = setTimeout(function () {
      overlay.classList.add("is-visible");
    }, 150);
    // Safety net: if nothing ever hides this (a popup blocked the
    // navigation, a download that was missed above, some edge case we
    // didn't anticipate), don't leave it on screen forever.
    clearTimeout(maxTimer);
    maxTimer = setTimeout(hide, 6000);
  }

  function hide() {
    clearTimeout(showTimer);
    clearTimeout(maxTimer);
    if (overlay) { overlay.classList.remove("is-visible"); }
  }

  if (overlay) {
    document.addEventListener("click", function (e) {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) { return; }
      var link = e.target.closest("a[href]");
      if (!link || link.dataset.noLoading !== undefined) { return; }
      if (link.target && link.target !== "" && link.target !== "_self") { return; }
      if (link.hasAttribute("download")) { return; }
      var href = link.getAttribute("href") || "";
      if (!href || href.charAt(0) === "#" || /^(mailto|tel|javascript):/i.test(href)) { return; }
      var url;
      try { url = new URL(link.href, window.location.href); } catch (err) { return; }
      if (url.origin !== window.location.origin) { return; }
      if (url.href.split("#")[0] === window.location.href.split("#")[0]) { return; }
      show();
    });

    document.addEventListener("submit", function (e) {
      var form = e.target;
      if (e.defaultPrevented || !(form instanceof HTMLFormElement)) { return; }
      if (form.dataset.noLoading !== undefined) { return; }
      var submitter = e.submitter;
      if (submitter && submitter.dataset.noLoading !== undefined) { return; }
      show();
    });

    // Covers the back/forward button (including the browser restoring a
    // page from its cache, which never re-fires DOMContentLoaded) -- the
    // overlay should never still be sitting over a page that's already
    // here and ready.
    window.addEventListener("pageshow", hide);
  }

  return { show: show, hide: hide };
})();

document.addEventListener("DOMContentLoaded", () => {
  // Role toggle on signup page
  document.querySelectorAll(".role-option").forEach((opt) => {
    opt.addEventListener("click", () => {
      const input = opt.querySelector("input");
      if (!input) return;
      document.querySelectorAll(".role-option").forEach((o) => o.classList.remove("selected"));
      opt.classList.add("selected");
      input.checked = true;
    });
  });

  // Score dot pickers on evaluation scorecards
  document.querySelectorAll(".score-pill-group").forEach((group) => {
    group.querySelectorAll(".score-dot").forEach((dot) => {
      dot.addEventListener("click", () => {
        const input = dot.querySelector("input");
        if (!input) return;
        group.querySelectorAll(".score-dot").forEach((d) => d.classList.remove("selected"));
        dot.classList.add("selected");
        input.checked = true;
      });
    });
  });

  // Vendor comparison selection for Discover + "Ask Frankie" results:
  // persisted in localStorage, not just read off whatever's checked on
  // the page right now. Discover's letter-jump/search/filter controls are
  // plain GET reloads, so without this, checking "Compare" on one vendor,
  // jumping to a different letter, and checking another used to lose the
  // first pick entirely. A separate, smaller cap (3) applies to Compare's
  // own "Short List" checkboxes, handled inline on compare.html since that
  // page's form controls live outside the <form> element itself
  // (form="shortlist-form") -- unrelated to this selection.
  const BF_COMPARE_KEY = "bf_compare_selection";
  function readCompareSelection() {
    try {
      const raw = window.localStorage.getItem(BF_COMPARE_KEY);
      const parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed : [];
    } catch (e) {
      return [];
    }
  }
  function writeCompareSelection(list) {
    try {
      window.localStorage.setItem(BF_COMPARE_KEY, JSON.stringify(list));
    } catch (e) {
      // storage unavailable (private browsing, quota, etc.) -- the
      // selection just won't survive a reload; nothing else to do.
    }
  }
  const compareChangeListeners = [];
  function notifyCompareChange() {
    const sel = readCompareSelection();
    compareChangeListeners.forEach((fn) => fn(sel));
  }
  // Exposed so discover.html's "Ask Frankie" chat script can read/add/
  // remove vendors found via chat into this very same cross-page
  // selection, without either file needing to know about the other's
  // markup.
  window.BFCompare = {
    getSelection: readCompareSelection,
    isSelected: (id) => readCompareSelection().some((v) => String(v.id) === String(id)),
    add: (vendor, max) => {
      const sel = readCompareSelection();
      if (sel.some((v) => String(v.id) === String(vendor.id))) return sel;
      if (max && sel.length >= max) return sel;
      sel.push(vendor);
      writeCompareSelection(sel);
      notifyCompareChange();
      return sel;
    },
    remove: (id) => {
      const sel = readCompareSelection().filter((v) => String(v.id) !== String(id));
      writeCompareSelection(sel);
      notifyCompareChange();
      return sel;
    },
    clear: () => {
      writeCompareSelection([]);
      notifyCompareChange();
    },
    onChange: (fn) => { compareChangeListeners.push(fn); },
  };

  const compareForm = document.getElementById("compare-form");
  if (compareForm) {
    const compareMax = parseInt(compareForm.dataset.compareMax, 10) || 5;
    const compareTray = document.getElementById("compare-tray");
    const compareTrayChips = document.getElementById("compare-tray-chips");
    const compareTrayCount = document.getElementById("compare-tray-count");
    const compareTrayClear = document.getElementById("compare-tray-clear");
    const compareTrayButton = document.getElementById("compare-tray-button");
    const compareSubmitBtn = document.getElementById("compare-submit");

    const boxes = () => Array.from(compareForm.querySelectorAll('input[type="checkbox"]'));

    const vendorFromCheckbox = (box) => ({
      id: box.value,
      company_name: box.dataset.companyName || "",
      accent: box.dataset.accent || "",
      initials: box.dataset.initials || "",
      logo_url: box.dataset.logoUrl || "",
    });

    const buildCompareUrl = (sel) => {
      const ids = sel.map((v) => v.id).join(",");
      return compareForm.getAttribute("action") + (ids ? "?ids=" + encodeURIComponent(ids) : "");
    };

    function renderCompareChip(vendor) {
      const chip = document.createElement("span");
      chip.className = "compare-chip";
      const logo = document.createElement("span");
      logo.className = "vendor-logo";
      logo.style.cssText = "width:18px;height:18px;font-size:8px;";
      logo.style.background = vendor.accent || "var(--brand)";
      if (vendor.logo_url) {
        const img = document.createElement("img");
        img.src = vendor.logo_url;
        img.alt = "";
        img.onerror = () => { img.remove(); logo.textContent = vendor.initials || ""; };
        logo.appendChild(img);
      } else {
        logo.textContent = vendor.initials || "";
      }
      const name = document.createElement("span");
      name.textContent = vendor.company_name || ("Vendor #" + vendor.id);
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "compare-chip-remove";
      remove.setAttribute("aria-label", "Remove " + (vendor.company_name || "vendor") + " from comparison");
      remove.textContent = "×";
      remove.addEventListener("click", () => window.BFCompare.remove(vendor.id));
      chip.appendChild(logo);
      chip.appendChild(name);
      chip.appendChild(remove);
      return chip;
    }

    function renderCompareUI() {
      const sel = readCompareSelection();
      const selIds = sel.map((v) => String(v.id));

      // Sync this page's own checkboxes to the stored selection -- a
      // vendor checked on a previous letter/search page shows checked
      // here too if it's also on this page, and the cap disables the
      // rest once the selection (not just this page) is full.
      boxes().forEach((box) => {
        box.checked = selIds.indexOf(box.value) !== -1;
        box.disabled = !box.checked && sel.length >= compareMax;
      });

      // Any "+ Compare" buttons Ask Frankie has rendered into the chat so
      // far -- querySelectorAll just finds nothing until Frankie has.
      document.querySelectorAll(".ai-vendor-mini-compare-btn").forEach((btn) => {
        const added = selIds.indexOf(String(btn.dataset.vendorId)) !== -1;
        btn.classList.toggle("is-added", added);
        btn.textContent = added ? "✓ Added" : "+ Compare";
        btn.disabled = !added && sel.length >= compareMax;
      });

      if (compareTray) {
        compareTray.hidden = sel.length === 0;
        if (compareTrayChips) {
          compareTrayChips.innerHTML = "";
          sel.forEach((vendor) => compareTrayChips.appendChild(renderCompareChip(vendor)));
        }
        if (compareTrayCount) compareTrayCount.textContent = sel.length;
        if (compareTrayButton) {
          compareTrayButton.disabled = sel.length < 2;
          compareTrayButton.dataset.href = buildCompareUrl(sel);
        }
      }
      if (compareSubmitBtn) compareSubmitBtn.disabled = sel.length < 2;
    }

    compareForm.addEventListener("change", (e) => {
      if (!e.target || e.target.type !== "checkbox") return;
      const box = e.target;
      if (box.checked) {
        window.BFCompare.add(vendorFromCheckbox(box), compareMax);
      } else {
        window.BFCompare.remove(box.value);
      }
    });

    // Progressive enhancement: with JS, "Compare selected vendors" (and
    // the tray's own button) always compares the full cross-page
    // selection, not just whatever happens to be checked on the page in
    // view right now. Without JS, the form still submits normally with
    // just this page's checked boxes -- a smaller but working compare.
    compareForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const sel = readCompareSelection();
      if (sel.length < 2) return;
      window.BFLoading.show();
      window.location.href = buildCompareUrl(sel);
    });

    if (compareTrayButton) {
      compareTrayButton.addEventListener("click", () => {
        if (compareTrayButton.disabled) return;
        window.BFLoading.show();
        window.location.href = compareTrayButton.dataset.href || buildCompareUrl(readCompareSelection());
      });
    }
    if (compareTrayClear) {
      compareTrayClear.addEventListener("click", () => window.BFCompare.clear());
    }

    // "+ Compare" buttons inside Ask Frankie's chat results are added long
    // after this script runs, so this listens on a stable ancestor
    // instead of each button -- delegation picks up every one Frankie
    // ever renders, this turn or a later one.
    document.addEventListener("click", (e) => {
      const btn = e.target.closest && e.target.closest(".ai-vendor-mini-compare-btn");
      if (!btn) return;
      if (btn.classList.contains("is-added")) {
        window.BFCompare.remove(btn.dataset.vendorId);
      } else {
        window.BFCompare.add({
          id: btn.dataset.vendorId,
          company_name: btn.dataset.companyName || "",
          accent: btn.dataset.accent || "",
          initials: btn.dataset.initials || "",
          logo_url: btn.dataset.logoUrl || "",
        }, compareMax);
      }
    });

    window.BFCompare.onChange(renderCompareUI);
    renderCompareUI();
  }

  // "Open to Outreach" sub-options on the profile form: shown only
  // while the parent toggle is on, and "Not seeking outreach" is
  // mutually exclusive with the other three sub-options (checking it
  // clears them, and vice versa) since it says the opposite thing. The
  // server enforces the same exclusivity independently, in case this
  // JS never runs.
  const outreachEnabled = document.getElementById("outreach_enabled");
  const outreachSuboptions = document.getElementById("outreach-suboptions");
  if (outreachEnabled && outreachSuboptions) {
    outreachEnabled.addEventListener("change", () => {
      outreachSuboptions.style.display = outreachEnabled.checked ? "flex" : "none";
    });
    const noneBox = document.getElementById("outreach_none");
    const otherBoxes = Array.from(outreachSuboptions.querySelectorAll(".outreach-option"));
    if (noneBox) {
      noneBox.addEventListener("change", () => {
        if (noneBox.checked) otherBoxes.forEach((b) => { b.checked = false; });
      });
      otherBoxes.forEach((box) => {
        box.addEventListener("change", () => {
          if (box.checked) noneBox.checked = false;
        });
      });
    }
  }

  // Evaluation-template builder: success criteria start at 5 rows (each
  // defaulting to a 20% weight so they already sum to 100) and a buyer can
  // add one row at a time with "+ Add criterion" instead of being capped
  // at 5 -- up to the same MAX_EVAL_CRITERIA cap app.py enforces server-side
  // (read off data-max so the two never drift apart). The live "Total
  // weight" readout mirrors that same 100% check so a buyer sees a mismatch
  // before they submit, not after.
  const criteriaRows = document.getElementById("criteria-rows");
  const addCriterionBtn = document.getElementById("add-criterion-btn");
  const criteriaTotalValue = document.getElementById("criteria-total-value");
  if (criteriaRows && criteriaTotalValue) {
    const maxCriteria = parseInt(criteriaRows.dataset.max, 10) || 50;
    const criterionRows = () => Array.from(criteriaRows.querySelectorAll(".criterion-input-row"));
    const updateCriteriaTotal = () => {
      const rows = criterionRows();
      const total = rows.reduce((sum, row) => {
        const label = row.querySelector('input[name="criterion_label"]');
        const weight = row.querySelector('input[name="criterion_weight"]');
        if (!label || !weight || !label.value.trim()) return sum;
        return sum + (parseInt(weight.value, 10) || 0);
      }, 0);
      criteriaTotalValue.textContent = total;
      criteriaTotalValue.classList.toggle("total-mismatch", total !== 100);
      if (addCriterionBtn) addCriterionBtn.disabled = rows.length >= maxCriteria;
    };
    criteriaRows.addEventListener("input", updateCriteriaTotal);
    if (addCriterionBtn) {
      addCriterionBtn.addEventListener("click", () => {
        const rows = criterionRows();
        if (rows.length >= maxCriteria) return;
        const newRow = rows[0].cloneNode(true);
        const label = newRow.querySelector('input[name="criterion_label"]');
        const weight = newRow.querySelector('input[name="criterion_weight"]');
        // On the "edit template" page, rows[0] may be an existing
        // criterion carrying a hidden criterion_id -- a cloned row is
        // always a brand-new criterion, never a copy of that one, so
        // this must come back empty (evaluation_new.html has no such
        // field at all, so this is always a no-op there).
        const criterionId = newRow.querySelector('input[name="criterion_id"]');
        if (criterionId) criterionId.value = "";
        if (label) {
          label.value = "";
          label.placeholder = `Criterion ${rows.length + 1} (e.g. Ease of integration)`;
        }
        if (weight) weight.value = "0";
        criteriaRows.appendChild(newRow);
        updateCriteriaTotal();
        if (label) label.focus();
      });
    }
    updateCriteriaTotal();
  }

  // "Start project" form on the Evaluations tab: the project-name field is
  // pre-filled with a suggestion built from whichever "ready to evaluate"
  // vendors are checked, and keeps re-suggesting as the buyer (un)checks
  // vendors -- but only until they've actually typed their own name, so a
  // deliberate edit is never silently overwritten.
  const startProjectForm = document.getElementById("start-project-form");
  const projectNameInput = document.getElementById("project-name");
  if (startProjectForm && projectNameInput) {
    let nameEdited = false;
    const suggestProjectName = () => {
      if (nameEdited) return;
      const names = Array.from(startProjectForm.querySelectorAll(".ready-vendor-checkbox:checked"))
        .map((box) => {
          const row = box.closest(".ready-vendor-row");
          const label = row && row.querySelector("strong");
          return label ? label.textContent.trim() : "";
        })
        .filter(Boolean);
      projectNameInput.value = names.join(" vs. ");
    };
    projectNameInput.addEventListener("input", () => { nameEdited = true; });
    startProjectForm.querySelectorAll(".ready-vendor-checkbox").forEach((box) => {
      box.addEventListener("change", suggestProjectName);
    });
    suggestProjectName();
  }

  // "Close this evaluation" form on project_detail.html: show either the
  // winning-vendor radio list or the no-award reasons, never both, based
  // on which outcome radio is picked. Defaults to the "selected vendor"
  // fields showing (that radio starts checked), so this just handles
  // switching to "no vendor" and back.
  const outcomeSelected = document.getElementById("outcome-selected");
  const outcomeNoAward = document.getElementById("outcome-no-award");
  const outcomeSelectedFields = document.getElementById("outcome-selected-fields");
  const outcomeNoAwardFields = document.getElementById("outcome-no-award-fields");
  if (outcomeSelected && outcomeNoAward && outcomeSelectedFields && outcomeNoAwardFields) {
    const syncOutcomeFields = () => {
      outcomeSelectedFields.style.display = outcomeSelected.checked ? "block" : "none";
      outcomeNoAwardFields.style.display = outcomeNoAward.checked ? "block" : "none";
    };
    outcomeSelected.addEventListener("change", syncOutcomeFields);
    outcomeNoAward.addEventListener("change", syncOutcomeFields);
    syncOutcomeFields();
  }

  // "Rename or change scorecard" form on project_detail.html: only warn
  // before submitting if the template is actually being changed AND this
  // project already has scores recorded -- renaming alone, or switching
  // on a project nobody has scored yet, needs no confirmation.
  const editProjectTemplateSelect = document.getElementById("edit-project-template");
  const editProjectForm = editProjectTemplateSelect && editProjectTemplateSelect.closest("form");
  if (editProjectForm && editProjectTemplateSelect) {
    const originalTemplateId = editProjectTemplateSelect.dataset.current;
    const hasScores = editProjectTemplateSelect.dataset.hasScores === "1";
    editProjectForm.addEventListener("submit", (e) => {
      const changingTemplate = editProjectTemplateSelect.value !== originalTemplateId;
      if (changingTemplate && hasScores) {
        const ok = confirm(
          "Switching scorecards hides scores tied to criteria the new one doesn't have. " +
          "Nothing is deleted -- they'll come back if you switch back. Continue?"
        );
        if (!ok) e.preventDefault();
      }
    });
  }

  // Message threads list newest-first now (see app.py's thread queries),
  // so the latest message is already the first thing in view at the top
  // -- no auto-scroll needed (this used to scroll to the bottom, back
  // when oldest-first put the latest message there instead).

  // Time zone picker: a search box layered over the real <select> (built
  // server-side in _timezone_field.html, with optgroups and GMT-offset
  // labels -- "United States" pinned first, then the rest alphabetically).
  // The <select> still carries the value the form submits and works fine
  // with no JS at all; this just swaps in a filterable text box on top of
  // it so narrowing ~430 zones doesn't mean scrolling a giant dropdown.
  document.querySelectorAll("select[data-tz-picker]").forEach((select) => {
    const wrap = select.nextElementSibling;
    if (!wrap || !wrap.matches("[data-tz-picker-wrap]")) return;
    const input = wrap.querySelector(".tz-picker-input");
    const list = wrap.querySelector("[data-tz-picker-list]");
    const empty = wrap.querySelector("[data-tz-picker-empty]");
    const options = Array.from(wrap.querySelectorAll(".tz-picker-option"));
    const groups = Array.from(wrap.querySelectorAll(".tz-picker-group"));
    let highlighted = null;

    if (select.selectedIndex > 0) input.value = select.options[select.selectedIndex].text;
    select.style.display = "none";
    wrap.style.display = "block";

    const visibleOptions = () => options.filter((o) => o.style.display !== "none");

    const setHighlight = (option) => {
      if (highlighted) highlighted.classList.remove("highlighted");
      highlighted = option;
      if (highlighted) {
        highlighted.classList.add("highlighted");
        highlighted.scrollIntoView({ block: "nearest" });
      }
    };

    const filter = () => {
      const q = input.value.trim().toLowerCase();
      let anyVisible = false;
      options.forEach((o) => {
        const match = !q || o.textContent.toLowerCase().indexOf(q) !== -1;
        o.style.display = match ? "" : "none";
        if (match) anyVisible = true;
      });
      groups.forEach((g) => {
        let next = g.nextElementSibling;
        let hasVisible = false;
        while (next && !next.classList.contains("tz-picker-group")) {
          if (next.classList.contains("tz-picker-option") && next.style.display !== "none") hasVisible = true;
          next = next.nextElementSibling;
        }
        g.style.display = hasVisible ? "" : "none";
      });
      empty.style.display = anyVisible ? "none" : "block";
      setHighlight(null);
    };

    const open = () => { list.style.display = "block"; filter(); };
    const close = () => { list.style.display = "none"; setHighlight(null); };
    const choose = (option) => {
      select.value = option.dataset.value;
      input.value = option.textContent;
      close();
      // Picking from the search list sets .value directly, which (unlike
      // a real <select> the user clicked through) never fires a native
      // "change" event on its own. Dispatch one so anything listening
      // for this field to change -- the Country field's phone-country-
      // code auto-sync below, in particular -- actually hears it.
      select.dispatchEvent(new Event("change", { bubbles: true }));
    };

    input.addEventListener("focus", open);
    input.addEventListener("input", () => {
      select.value = ""; // typing without picking a result must not silently submit the old value
      open();
    });
    input.addEventListener("keydown", (e) => {
      if (list.style.display === "none") return;
      const vis = visibleOptions();
      if (e.key === "ArrowDown") {
        e.preventDefault();
        const idx = vis.indexOf(highlighted);
        setHighlight(idx < vis.length - 1 ? vis[idx + 1] : vis[0]);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        const idx = vis.indexOf(highlighted);
        setHighlight(idx > 0 ? vis[idx - 1] : vis[vis.length - 1]);
      } else if (e.key === "Enter") {
        if (highlighted) { e.preventDefault(); choose(highlighted); }
      } else if (e.key === "Escape") {
        close();
      }
    });
    options.forEach((o) => {
      o.addEventListener("mousedown", (e) => e.preventDefault());
      o.addEventListener("click", () => choose(o));
      o.addEventListener("mouseenter", () => setHighlight(o));
    });
    document.addEventListener("click", (e) => {
      if (!wrap.contains(e.target)) close();
    });
  });

  // Country field -> phone country-code auto-sync (signup.html,
  // _profile_form.html -- Kj's ask, 2026-11-08: "once the country is
  // set, the phone number defaults to the applicable country code
  // automatically"). Country and the phone field's own little country-
  // code <select> (phone-format.js's BFPhone.wire) share the same
  // 2-letter code space (app.py's WORLD_COUNTRIES and PHONE_COUNTRIES
  // are both ISO 3166-1), so this is just "copy the value over" --
  // except PHONE_COUNTRIES only lists ~70 common dial codes plus an
  // "XX -- Other / not listed" catch-all, so a country outside that
  // shortlist (WORLD_COUNTRIES has the full ~249) falls back to XX
  // rather than leaving the phone code showing a stale, wrong country.
  // Sets a DEFAULT only -- phone country-code stays a normal, separately
  // editable field afterward, for the (uncommon) case of someone whose
  // phone is registered in a different country than they live in.
  const countryField = document.getElementById("country");
  const phoneCountryField = document.getElementById("phone_country");
  if (countryField && phoneCountryField) {
    countryField.addEventListener("change", () => {
      if (!countryField.value) return;
      const hasMatch = Array.prototype.some.call(
        phoneCountryField.options, (o) => o.value === countryField.value
      );
      phoneCountryField.value = hasMatch ? countryField.value : "XX";
      phoneCountryField.dispatchEvent(new Event("change"));
    });
  }

  // Password visibility toggles: a "Show"/"Hide" button next to any
  // password field wrapped in .password-field (login, signup, accept
  // invite, and account's three password fields on the Change password
  // tab). One generic data-attribute handler instead of per-page wiring.
  document.querySelectorAll("[data-password-toggle]").forEach((btn) => {
    const input = document.getElementById(btn.dataset.passwordToggle);
    if (!input) return;
    btn.addEventListener("click", () => {
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      btn.textContent = show ? "Hide" : "Show";
      btn.setAttribute("aria-label", show ? "Hide password" : "Show password");
    });
  });

  // Bulk-action toolbars on messaging pages (admin/buyer/seller
  // Messages -- Kj's 2026-11-08 "select multiple messages" request).
  // Each row's checkbox lives inside the row list but isn't a
  // descendant of the toolbar's <form> -- it's tied to it purely via
  // its own form="<id>" attribute (see _thread_row.html's bulk_bar() /
  // thread_row()), so "select all" and the submit guard below have to
  // look it up by that attribute across the whole document rather than
  // querying inside the form.
  document.querySelectorAll("[data-bulk-select-all]").forEach((selectAll) => {
    const formId = selectAll.dataset.bulkSelectAll;
    selectAll.addEventListener("change", () => {
      document.querySelectorAll(`input[type="checkbox"][form="${formId}"]`).forEach((box) => {
        box.checked = selectAll.checked;
      });
    });
  });
  document.querySelectorAll("form.bulk-bar").forEach((form) => {
    form.addEventListener("submit", (e) => {
      const checked = document.querySelectorAll(`input[type="checkbox"][form="${form.id}"]:checked`);
      if (checked.length === 0) {
        e.preventDefault();
        alert("Select at least one conversation first.");
        return;
      }
      const button = e.submitter;
      const confirmLabel = button && button.dataset.bulkConfirm;
      if (confirmLabel && !confirm(`${confirmLabel} ${checked.length} conversation${checked.length === 1 ? "" : "s"}?`)) {
        e.preventDefault();
      }
    });
  });

  // Quiet background refresh (Kj's 2026-11-08 request): nav badges and
  // an open thread's own message list pick up new messages/support
  // requests every 30-45s without ever doing a full page reload -- a
  // reload would wipe out an in-progress reply draft, a chosen file
  // attachment (browsers can never restore a file input across a
  // reload), an open "+ New team thread" box, or scroll position,
  // anywhere in the app. This only ever swaps small, isolated pieces of
  // the page (a badge's text, or new bubbles prepended into one open
  // thread's own message list) and never touches a <form>.
  if (document.body.dataset.loggedIn) {
    const navMessagesLink = document.getElementById("nav-messages-link");
    const navSupportQueueLink = document.getElementById("nav-support-queue-link");
    const navEngineeringQueueLink = document.getElementById("nav-engineering-queue-link");

    const setNavBadge = (anchor, count) => {
      if (!anchor) return;
      let badge = anchor.querySelector(".nav-badge");
      if (count > 0) {
        if (!badge) {
          badge = document.createElement("span");
          badge.className = "nav-badge";
          anchor.appendChild(badge);
        }
        badge.textContent = count;
      } else if (badge) {
        badge.remove();
      }
    };

    const pollBadges = () => {
      if (document.visibilityState !== "visible") return;
      fetch("/app/poll/badges", { headers: { Accept: "application/json" } })
        .then((r) => (r.ok ? r.json() : null))
        .then((data) => {
          if (!data) return;
          setNavBadge(navMessagesLink, data.unread_count);
          setNavBadge(navSupportQueueLink, data.support_queue_count);
          setNavBadge(navEngineeringQueueLink, data.engineering_queue_count);
        })
        .catch(() => {});
    };

    const buildMessageBubble = (m) => {
      const bubble = document.createElement("div");
      bubble.className = "msg-bubble" + (m.is_mine ? " mine" : "");
      const meta = document.createElement("div");
      meta.className = "msg-meta";
      meta.textContent = `${m.sender_name} · ${m.created_at_display}`;
      if (m.sender_logo_url) {
        const logo = document.createElement("img");
        logo.className = "mp-mini-logo";
        logo.alt = "";
        logo.src = m.sender_logo_url;
        logo.onerror = () => logo.remove();
        meta.prepend(logo);
      }
      bubble.appendChild(meta);
      if (m.body_html) {
        const body = document.createElement("div");
        body.className = "msg-body";
        body.innerHTML = m.body_html; // rebuilt and escaped by the server (richtext.py)
        bubble.appendChild(body);
      } else if (m.body) {
        const body = document.createElement("div");
        body.className = "msg-body";
        body.textContent = m.body; // textContent, never innerHTML -- m.body is untrusted user text
        bubble.appendChild(body);
      }
      if (m.share) {
        const a = document.createElement("a");
        a.href = m.share.url;
        a.setAttribute("data-no-loading", "");
        a.className = "btn btn-secondary btn-sm";
        a.style.marginTop = "8px";
        a.style.display = "inline-block";
        a.textContent = `⬇ Download ${m.share.filename}`;
        bubble.appendChild(a);
      }
      if (m.attachment) {
        const wrap = document.createElement("div");
        wrap.style.marginTop = "8px";
        const a = document.createElement("a");
        a.href = m.attachment.url;
        if (m.attachment.is_image) {
          a.target = "_blank";
          const img = document.createElement("img");
          img.src = m.attachment.url;
          img.alt = "Attached image";
          img.style.maxWidth = "280px";
          img.style.maxHeight = "200px";
          img.style.borderRadius = "8px";
          img.style.border = "1px solid var(--border)";
          img.style.display = "block";
          a.appendChild(img);
        } else {
          a.className = "btn btn-ghost btn-sm";
          a.textContent = `📎 ${m.attachment.filename}`;
        }
        wrap.appendChild(a);
        bubble.appendChild(wrap);
      }
      return bubble;
    };

    const pollThread = (list) => {
      if (document.visibilityState !== "visible") return;
      const threadId = list.dataset.threadId;
      const after = list.dataset.latestId || "0";
      fetch(`/app/messages/${threadId}/poll?after=${after}`, { headers: { Accept: "application/json" } })
        .then((r) => (r.ok ? r.json() : null))
        .then((data) => {
          if (!data || !data.messages || !data.messages.length) return;
          // The Messages pane reads oldest-to-newest (newest at the bottom);
          // the support ticket page still lists newest first.
          const oldestFirst = list.dataset.order === "oldest-first";
          const wasAtTop = list.scrollTop <= 4;
          const wasAtBottom = list.scrollHeight - list.scrollTop - list.clientHeight <= 40;
          const previousScrollTop = list.scrollTop;
          const previousScrollHeight = list.scrollHeight;
          const emptyState = list.querySelector(".empty-state");
          if (emptyState) emptyState.remove();
          // The batch arrives oldest-first.
          data.messages.forEach((m) => {
            const bubble = buildMessageBubble(m);
            if (oldestFirst) list.appendChild(bubble);
            else list.insertBefore(bubble, list.firstChild);
            list.dataset.latestId = m.id;
          });
          if (oldestFirst) {
            // Follow along only if the viewer was already at the newest.
            if (wasAtBottom) list.scrollTop = list.scrollHeight;
          } else if (wasAtTop) {
            list.scrollTop = 0;
          } else {
            // Keep what was being read in place under the new bubbles.
            list.scrollTop = previousScrollTop + (list.scrollHeight - previousScrollHeight);
          }
          // Someone else's message just landed while this thread was
          // open -- the server already marked it read, so refresh the
          // nav badge right away instead of waiting for the next tick.
          pollBadges();
        })
        .catch(() => {});
    };

    pollBadges();
    setInterval(pollBadges, 40000);

    // Looked up each time: Messages swaps conversations without reloading.
    setInterval(() => {
      const openThreadList = document.querySelector(".msg-list[data-thread-id]");
      if (openThreadList) pollThread(openThreadList);
    }, 30000);
    document.addEventListener("bf:conversation", pollBadges);
  }
});

// "Choose number of days" shows its number box (Manage page reminders).
document.querySelectorAll("select[data-reveal]").forEach(function (select) {
  select.addEventListener("change", function () {
    var box = select.closest(".form-row").querySelector("[data-revealed]");
    if (box) box.hidden = select.value !== select.dataset.reveal;
  });
});

// Drop-down menus (profile, evaluation settings) close on an outside click or Escape.
document.querySelectorAll(".profile-menu, .eval-menu").forEach(function (menu) {
  document.addEventListener("click", function (e) { if (!menu.contains(e.target)) menu.open = false; });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") menu.open = false; });
});

// Add-vendor / add-deal forms: offer only the people at the company chosen.
document.querySelectorAll("[data-company-source]").forEach(function (source) {
  var form = source.closest("form");
  function refresh() {
    var company = source.value.trim().toLowerCase();
    var shown = 0;
    form.querySelectorAll("[data-company]").forEach(function (el) {
      var match = el.dataset.company === company;
      el.hidden = !match;
      var box = el.querySelector("input");
      if (box) box.disabled = !match;
      if (match) shown += 1;
      else if (box) box.checked = false;
    });
    var group = form.querySelector("[data-company-group]");
    if (group) group.hidden = !shown;
  }
  source.addEventListener("input", refresh);
  source.addEventListener("change", refresh);
  refresh();
});

// "Add another person" repeats the contact row.
document.querySelectorAll("[data-add-row]").forEach(function (button) {
  button.addEventListener("click", function () {
    var rows = button.parentNode.querySelector(".contact-rows");
    var copy = rows.lastElementChild.cloneNode(true);
    copy.querySelectorAll("input").forEach(function (i) { i.value = ""; });
    rows.appendChild(copy);
  });
});

// Calendar reminder alarms, on every page while signed in. Dismiss and snooze
// are remembered on this device.
(function () {
  if (!document.body.dataset.loggedIn) return;
  const read = () => { try { return JSON.parse(localStorage.getItem("bfAlarms")) || {}; } catch (e) { return {}; } };
  const hide = (key, until) => {
    const state = read();
    const now = Date.now();
    Object.keys(state).forEach((k) => { if (state[k] < now) delete state[k]; });
    state[key] = until;
    try { localStorage.setItem("bfAlarms", JSON.stringify(state)); } catch (e) { /* private window */ }
  };
  const announced = new Set();
  let stack = null;

  function chime() {
    try {
      const audio = new (window.AudioContext || window.webkitAudioContext)();
      [0, 0.25, 0.5].forEach((at) => {
        const tone = audio.createOscillator();
        const volume = audio.createGain();
        tone.frequency.value = 880;
        volume.gain.setValueAtTime(0.15, audio.currentTime + at);
        volume.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + at + 0.2);
        tone.connect(volume).connect(audio.destination);
        tone.start(audio.currentTime + at);
        tone.stop(audio.currentTime + at + 0.2);
      });
    } catch (e) { /* sound blocked until the page has been clicked */ }
  }

  function show(alarm) {
    if (!stack) {
      stack = document.createElement("div");
      stack.className = "alarm-stack";
      document.body.appendChild(stack);
    }
    const card = document.createElement("div");
    card.className = "alarm-card";
    card.setAttribute("role", "alert");
    card.dataset.key = alarm.key;
    const title = document.createElement("strong");
    title.textContent = "⏰ " + alarm.title;
    const when = document.createElement("div");
    when.textContent = alarm.when;
    const row = document.createElement("div");
    row.className = "alarm-actions";
    const action = (tag, label, style) => {
      const node = document.createElement(tag);
      node.textContent = label;
      node.className = "btn btn-sm " + style;
      if (tag === "button") node.type = "button";
      row.appendChild(node);
      return node;
    };
    if (/^https?:\/\//i.test(alarm.join_url || "")) {
      const join = action("a", "Join", "btn-primary");
      join.href = alarm.join_url;
      join.target = "_blank";
      join.rel = "noopener noreferrer";
    }
    action("a", "View", "btn-secondary").href = alarm.url;
    action("button", "Snooze 5 min", "btn-ghost").addEventListener("click", () => {
      hide(alarm.key, Date.now() + 5 * 60000);
      announced.delete(alarm.key);
      card.remove();
    });
    action("button", "Dismiss", "btn-ghost").addEventListener("click", () => {
      hide(alarm.key, Date.now() + 40 * 86400000);
      card.remove();
    });
    card.append(title, when, row);
    stack.appendChild(card);
  }

  async function check() {
    let due;
    try {
      const reply = await fetch("/app/calendar/reminders", { headers: { Accept: "application/json" } });
      if (!reply.ok) return;
      due = (await reply.json()).due;
    } catch (e) { return; }
    const state = read();
    const live = due.filter((a) => !(state[a.key] > Date.now()));
    const keys = new Set(live.map((a) => a.key));
    if (stack) [...stack.children].forEach((card) => { if (!keys.has(card.dataset.key)) card.remove(); });
    let ring = false;
    live.forEach((alarm) => {
      if (stack && [...stack.children].some((card) => card.dataset.key === alarm.key)) return;
      show(alarm);
      if (announced.has(alarm.key)) return;
      announced.add(alarm.key);
      ring = true;
      if (window.Notification && Notification.permission === "granted") {
        new Notification(alarm.title, { body: alarm.when, tag: alarm.key });
      }
    });
    if (ring) chime();
  }
  check();
  // runs in background tabs too, or the alarm would be missed
  setInterval(check, 30000);
})();

// "Edit" beside a typed-in contact opens its row.
document.querySelectorAll("[data-edit-contact]").forEach(function (button) {
  button.addEventListener("click", function () {
    var row = document.getElementById(button.dataset.editContact);
    row.hidden = !row.hidden;
  });
});

// Anything that deletes, removes or archives asks first: put data-confirm="..."
// on the button or its form. Runs before every other submit handler, so
// saying Cancel stops all of them.
window.addEventListener("submit", function (e) {
  var asker = e.submitter && e.submitter.dataset.confirm ? e.submitter : e.target;
  var question = asker.dataset.confirm;
  if (question && !window.confirm(question)) {
    e.preventDefault();
    e.stopImmediatePropagation();
  }
}, true);
