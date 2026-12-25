"use strict";
// Text from the TV is only ever set with textContent, so it can't become part of the page.

const $ = (id) => document.getElementById(id);
const GROUPS = {
  protected: ["Protected", "The TV needs these to start, show a home screen or be controlled. They will stay locked."],
  job: ["Has a job", "Each of these runs a feature. Turning one off is fine if you never use that feature."],
  app: ["Your apps", "Things you watch, listen to or use. The app never suggests removing these."],
  junk: ["Likely junk", "Adverts, tracking, shop demos and leftovers that most people never use."],
  unknown: ["Unknown", "There isn't enough information about these. Leave them alone unless you know what they do."],
};
const HELP = {
  timeout: ["Check the TV is fully on, not in standby.", "Check the address on the TV. It can change after a restart.",
    "Turn on USB debugging, and Network debugging if the TV has it."],
  refused: ["Turn on USB debugging in Developer options.", "If there is a Network or ADB debugging switch, turn that on too.",
    "If the TV only offers Wireless debugging with a pairing code, this version can't connect to it yet."],
  unreachable: ["Check both are on the same network.",
    "On a Mac, open System Settings, Privacy & Security, Local Network, and allow this app. Then reopen it.",
    "Check the TV is on. A TV in standby can give the same error."],
  not_allowed: ["Connect again and watch the TV for a message asking to allow debugging.",
    "Choose Allow with the remote. Tick Always allow to skip this next time."],
  protocol: ["Check the address belongs to the TV and not another device.", "Restart the TV and try again."],
  lost: ["Check the TV is still on, then try again."],
  unfinished: ["Check the TV is on, then connect to it again.", "Open Backups and choose Put it back."],
  not_connected: ["Open Connect and enter the TV's address."],
};
const PHASES = {
  backing_up: "Saving a backup…", sending: "Sending the new home screen. Nothing has changed yet…",
  applying: "Switching the home screen…", checking: "Checking the TV's home screen…",
  undoing: "That didn't work. Putting your old home screen back…",
};
const state = { tv: null, apps: [], group: null, home: null, layout: null, plan: null, images: {} };
let api;

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function showProblem(box, result) {
  const problem = el("div", undefined, "problem");
  problem.append(el("strong", result.message));
  const steps = HELP[result.code];
  if (steps) {
    const list = el("ul");
    steps.forEach((step) => list.append(el("li", step)));
    problem.append(list);
  }
  box.replaceChildren(problem);
}

async function call(name, ...args) {
  try {
    return await api[name](...args);
  } catch (error) {
    return { ok: false, code: "app", message: "Something went wrong inside the app: " + (error.message || error) };
  }
}

function show(view) {
  for (const name of ["connect", "home", "layout", "backups", "apps", "about"]) $("view-" + name).hidden = name !== view;
  document.querySelectorAll("nav button").forEach((button) => {
    if (button.dataset.view === view) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });
  if (view === "apps" && !state.tv) {
    $("apps-title").textContent = "Apps";
    showProblem($("apps-status"), { code: "not_connected", message: "No TV is connected." });
  }
  if (["home", "layout", "backups"].includes(view)) loadHome();
}

function setTv(tv) {
  state.tv = tv;
  state.apps = [];
  state.group = state.home = state.layout = null;
  $("search").value = "";
  $("state").value = $("origin").value = "all";
  $("tv-name").textContent = tv ? tv.name + ", Android " + tv.android : "No TV connected";
  $("disconnect").hidden = !tv;
  $("refresh").hidden = !tv;
  $("apps-body").hidden = true;
  $("apps-summary").textContent = "";
}

function showSaved(tvs) {
  $("saved").hidden = tvs.length === 0;
  $("saved-list").replaceChildren(...tvs.map((tv) => {
    const row = el("li");
    const connect = el("button", "Connect");
    const forget = el("button", "Forget", "quiet");
    connect.type = forget.type = "button";
    connect.setAttribute("aria-label", "Connect to " + tv.name);
    forget.setAttribute("aria-label", "Forget " + tv.name);
    connect.onclick = () => { $("address").value = tv.address; connectTo(tv.address); };
    forget.onclick = async () => {
      const result = await call("forget_tv", tv.address);
      if (result.ok) showSaved(result.tvs); else showProblem($("connect-status"), result);
    };
    row.append(el("span", tv.name + " at " + tv.address), connect, forget);
    return row;
  }));
}

function connecting(on) {
  document.querySelectorAll("#view-connect button").forEach((button) => { button.disabled = on; });
}

async function connectTo(address) {
  const box = $("connect-status");
  const words = { connecting: "Looking for the TV…", waiting: "Look at the TV and choose Allow with the remote.",
    reading: "Connected. Reading the TV's details…" };
  box.textContent = words.connecting;
  connecting(true);
  setTv(null);
  let active = true;
  const timer = setInterval(async () => {
    const now = await call("progress");
    if (active && words[now.phase]) box.textContent = words[now.phase];
  }, 500);
  const result = await call("connect", address);
  active = false;
  clearInterval(timer);
  connecting(false);
  if (!result.ok) return showProblem(box, result);
  box.textContent = "";
  const start = await call("start");
  if (start.ok) showSaved(start.tvs);
  await opened(result);
}

async function opened(result) {
  setTv(result.tv);
  const loading = loadApps(result.different_tv);
  show("home");
  await loading;
}

async function loadApps(differentTv) {
  const box = $("apps-status");
  $("apps-title").textContent = state.tv.name;
  $("apps-body").hidden = true;
  $("refresh").disabled = true;
  box.textContent = "Reading the apps on the TV…";
  const result = await call("apps");
  $("refresh").disabled = false;
  if (!result.ok) return showProblem(box, result);
  state.apps = result.apps;
  const notes = [];
  if (differentTv) notes.push("This is a different TV from the one last seen at this address (" + differentTv + ").");
  if (result.unconfirmed.length) {
    notes.push("The TV didn't say which app is its " + result.unconfirmed.join(", ") + ". Every app that might be is locked.");
  }
  box.replaceChildren(...notes.map((note) => el("p", note)));
  const off = state.apps.filter((app) => !app.enabled).length;
  $("apps-summary").textContent = state.apps.length + " apps, " + off + " of them turned off. This page only looks. It can't turn anything off.";
  $("apps-body").hidden = false;
  drawBars();
  drawList();
}

function drawBars() {
  $("bars").classList.toggle("filtered", state.group !== null);
  $("bars").replaceChildren(...Object.entries(GROUPS).map(([group, [title]]) => {
    const count = state.apps.filter((app) => app.group === group).length;
    const button = el("button");
    button.type = "button";
    button.dataset.group = group;
    button.style.setProperty("--n", Math.max(count, 1));
    button.setAttribute("aria-pressed", String(state.group === group));
    button.append(el("b", count), el("span", title));
    button.onclick = () => {
      state.group = state.group === group ? null : group;
      drawBars();
      drawList();
      document.querySelector('.bars [data-group="' + group + '"]').focus();
    };
    return button;
  }));
  $("group-help").textContent = state.group ? GROUPS[state.group][1] : "Select a colour to see one group. Open an app to see why it is there.";
}

function drawRow(app) {
  const row = el("li");
  const details = el("details");
  const summary = el("summary");
  const who = el("span", undefined, "who");
  who.append(el("b", app.name || app.package));
  if (app.name) who.append(el("small", app.package));
  const swatch = el("span", undefined, "swatch");
  swatch.dataset.group = app.group;
  summary.append(swatch, who, el("span", app.description || "No description yet.", "what"),
    el("span", app.enabled ? "On" : "Turned off", app.enabled ? "on-off" : "on-off is-off"));
  const facts = el("dl", undefined, "detail");
  const add = (term, text) => { if (text) facts.append(el("dt", term), el("dd", text)); };
  add("Group", GROUPS[app.group][0]);
  add("Why", app.reason);
  add("Stops without it", app.stops);
  add("Origin", app.origin);
  add("Other people's TVs", app.evidence);
  details.append(summary, facts);
  row.append(details);
  return row;
}

function drawList() {
  const words = $("search").value.trim().toLowerCase();
  const found = state.apps.filter((app) =>
    (!state.group || app.group === state.group) &&
    ($("state").value === "all" || app.enabled === ($("state").value === "on")) &&
    ($("origin").value === "all" || app.preinstalled === ($("origin").value === "tv")) &&
    (app.name + " " + app.package + " " + app.description).toLowerCase().includes(words));
  $("shown").textContent = found.length === 1 ? "1 app" : found.length + " apps";
  $("list").replaceChildren(...(found.length ? found.map(drawRow) : [el("li", "No apps match. Clear the search or choose another group.", "empty")]));
}

// ---- home screens, layout and backups ------------------------------------------------------------

async function loadHome() {
  const boxes = ["home", "layout", "backups"].map((name) => $(name + "-status"));
  $("home-body").hidden = $("layout-form").hidden = !state.home || Boolean(state.home.unsupported);
  if (state.home) return;
  $("points").replaceChildren();
  $("backups-folder").textContent = "";
  if (!state.tv) return boxes.forEach((box) => showProblem(box, { code: "not_connected", message: "No TV is connected." }));
  boxes.forEach((box) => { box.textContent = "Reading the TV's home screen…"; });
  const tv = state.tv;
  const result = await call("home");
  if (state.tv !== tv) return;
  if (!result.ok) return boxes.forEach((box) => showProblem(box, result));
  state.home = result;
  boxes.forEach((box) => { box.textContent = ""; });
  if (result.unfinished) {
    boxes.forEach((box) => {
      showProblem(box, { message: "The last change to this TV didn't finish." });
      const button = el("button", "Put the old home screen back");
      button.type = "button";
      button.onclick = () => preview("preview_undo", result.unfinished);
      box.append(button);
    });
  }
  drawPoints();
  if (result.unsupported) {
    for (const name of ["home", "layout"]) showProblem($(name + "-status"), { message: result.unsupported });
    return;
  }
  $("home-body").hidden = $("layout-form").hidden = false;
  drawGallery();
  resetLayout();
}

async function imageFor(id) {
  if (!state.images[id]) {
    const result = await call("theme_image", id);
    if (result.ok) state.images[id] = result.image;
  }
  return state.images[id] || "";
}

function drawGallery() {
  const themes = [...state.home.themes].sort((a, b) => (b.id === state.home.current) - (a.id === state.home.current));
  $("gallery").replaceChildren(...themes.map((theme) => {
    const row = el("li");
    const button = el("button");
    const image = el("img");
    button.type = "button";
    button.dataset.theme = theme.id;
    image.alt = "";
    button.append(image, el("b", theme.title));
    if (theme.id === state.home.current) button.append(el("span", "On your TV now"));
    button.onclick = () => preview("preview_theme", theme.id, $("keep").checked);
    row.append(button);
    return row;
  }));
  (async () => {
    for (const image of $("gallery").querySelectorAll("img")) image.src = await imageFor(image.parentNode.dataset.theme);
  })();
}

function resetLayout() {
  const saved = state.home.layout;
  state.layout = { ...saved, dock_apps: [...saved.dock_apps], hidden_apps: [...saved.hidden_apps] };
  $("columns").value = saved.columns;
  $("rows").value = saved.rows_below_dock;
  $("clock").value = saved.clock_format;
  $("fill").checked = saved.fill_dock;
  drawLayout();
}

function drawLayout(focus) {
  const { dock_apps: dock, hidden_apps: hidden } = state.layout;
  const about = Object.fromEntries(state.home.choices.map((choice) => [choice.package, choice]));
  const act = (label, name, id, run, disabled) => {
    const button = el("button", label);
    button.type = "button";
    button.disabled = Boolean(disabled);
    button.dataset.act = id;
    button.setAttribute("aria-label", name);
    button.onclick = () => { run(); drawLayout(id); };
    return button;
  };
  const swap = (from, to) => { [dock[from], dock[to]] = [dock[to], dock[from]]; };
  $("dock").replaceChildren(...dock.map((app, index) => {
    const { name, here } = about[app];
    const row = el("li");
    row.classList.toggle("absent", !here);
    row.append(el("b", name));
    if (!here) row.append(el("small", "Not on this TV"));
    const buttons = el("div");
    buttons.append(
      act("◀", "Move " + name + " left", "left " + app, () => swap(index, index - 1), index === 0),
      act("▶", "Move " + name + " right", "right " + app, () => swap(index, index + 1), index === dock.length - 1),
      act("Remove", "Remove " + name + " from the dock", "remove " + app, () => dock.splice(index, 1)));
    row.append(buttons);
    return row;
  }));
  $("dock-help").textContent = dock.length ? "Apps that aren't on this TV are skipped. If you arranged tiles with the remote, the TV shows that order instead, until you change this dock."
    : "The dock is empty. Add apps to it from the list below.";
  $("choices").replaceChildren(...state.home.choices.map(({ package: app, name, here }) => {
    const row = el("li");
    const who = el("span", undefined, "who");
    who.append(el("b", name), el("small", here ? app : app + " (not on this TV)"));
    const isHidden = hidden.includes(app);
    row.append(who,
      act(dock.includes(app) ? "In the dock" : "Add to dock", "Add " + name + " to the dock", "add " + app, () => {
        dock.push(app);
        if (isHidden) hidden.splice(hidden.indexOf(app), 1);
      }, dock.includes(app)),
      act(isHidden ? "Show" : "Hide", (isHidden ? "Show " : "Hide ") + name, "hide " + app, () => {
        if (isHidden) hidden.splice(hidden.indexOf(app), 1);
        else {
          hidden.push(app);
          if (dock.includes(app)) dock.splice(dock.indexOf(app), 1);
        }
      }));
    row.classList.toggle("is-hidden", isHidden);
    return row;
  }));
  if (!focus) return;
  const next = [...document.querySelectorAll("#layout-form [data-act]")].find((button) => button.dataset.act === focus && !button.disabled);
  if (next) next.focus();
}

function drawPoints() {
  const words = { done: "", reverted: "The change after this didn't work and was undone.", applying: "The change after this didn't finish." };
  const rows = state.home.points.map((point) => {
    const row = el("li");
    const what = el("span", undefined, "who");
    what.append(el("b", point.reason), el("small", new Date(point.created).toLocaleString() + (point.first ? ". The first backup, always kept." : "")));
    if (words[point.status]) what.append(el("small", words[point.status]));
    const button = el("button", "Put it back");
    button.type = "button";
    button.setAttribute("aria-label", "Put back the home screen from " + new Date(point.created).toLocaleString());
    button.onclick = () => preview("preview_undo", point.id);
    row.append(what, button);
    return row;
  });
  $("points").replaceChildren(...(rows.length ? rows : [el("li", "No backups yet. The first is made just before your first change.", "empty")]));
  $("backups-folder").textContent = "Saved in " + state.home.folder + (state.home.damaged ? ". Backups that can't be read: " + state.home.damaged + "." : "");
}

async function preview(name, ...args) {
  const dialog = $("plan");
  if (dialog.open) return;
  state.plan = null;
  $("plan-title").textContent = "Working out the changes…";
  $("plan-details").hidden = $("plan-apply").hidden = $("plan-image").hidden = true;
  $("plan-description").textContent = $("plan-status").textContent = "";
  $("plan-close").disabled = false;
  $("plan-close").textContent = "Cancel";
  dialog.showModal();
  const result = await call(name, ...args);
  if (!dialog.open) return;
  if (!result.ok) {
    $("plan-title").textContent = "This can't be used now";
    return showProblem($("plan-status"), result);
  }
  state.plan = result.plan;
  $("plan-title").textContent = result.title;
  $("plan-description").textContent = result.description;
  if (name === "preview_theme") {
    $("plan-image").src = await imageFor(args[0]);
    $("plan-image").hidden = false;
  }
  const [before, after] = result.pictures;
  const count = (number) => number === 0 ? "no wallpapers" : number === 1 ? "1 wallpaper" : number + " wallpapers";
  $("plan-pictures").textContent = result.unchanged ? "Nothing. This is already on your TV."
    : "The TV has " + count(before) + " now and " + count(after) + " afterwards.";
  $("plan-settings").hidden = !result.settings.length;
  $("plan-settings").tBodies[0].replaceChildren(...result.settings.map((setting) => {
    const row = el("tr");
    const head = el("th", setting.name);
    head.scope = "row";
    row.append(head, el("td", setting.before), el("td", setting.after));
    return row;
  }));
  $("plan-notes").replaceChildren(...result.notes.map((note) => el("li", note)));
  $("plan-credits").hidden = !result.credits;
  $("plan-credits").querySelector("pre").textContent = result.credits;
  $("plan-details").hidden = false;
  $("plan-apply").hidden = result.unchanged;
  $("plan-apply").textContent = { preview_theme: "Use this home screen", preview_layout: "Use this layout", preview_undo: "Put it back" }[name];
}

async function applyPlan() {
  const box = $("plan-status");
  $("plan-details").hidden = $("plan-apply").hidden = true;
  $("plan-close").disabled = true;
  box.textContent = PHASES.backing_up;
  let active = true;
  const timer = setInterval(async () => {
    const now = await call("progress");
    if (active && PHASES[now.phase]) box.textContent = PHASES[now.phase];
  }, 400);
  const result = await call("apply", state.plan);
  active = false;
  clearInterval(timer);
  state.plan = state.home = null;
  $("plan-close").disabled = false;
  $("plan-close").textContent = "Close";
  if (result.ok) box.textContent = "Done. Your TV has the new home screen, and the old one is under Backups.";
  else showProblem(box, result);
  $("plan-close").focus();
  await loadHome();
}

async function begin() {
  api = window.pywebview.api;
  document.querySelectorAll("nav button").forEach((button) => { button.onclick = () => show(button.dataset.view); });
  document.querySelectorAll("[data-link]").forEach((button) => { button.onclick = () => call("open_link", button.dataset.link); });
  $("connect-form").onsubmit = (event) => { event.preventDefault(); connectTo($("address").value); };
  $("simulated").onclick = async () => {
    const result = await call("connect_simulated");
    if (result.ok) await opened(result); else showProblem($("connect-status"), result);
  };
  $("disconnect").onclick = async () => { await call("disconnect"); setTv(null); $("apps-status").textContent = ""; show("connect"); };
  $("refresh").onclick = () => loadApps("");
  $("search").oninput = $("state").onchange = $("origin").onchange = drawList;
  $("forget-key").onclick = async () => {
    const result = await call("forget_key");
    if (result.ok) { setTv(null); $("key-status").textContent = result.existed ? "Key forgotten. Your TV will ask again next time." : "There was no key to forget."; }
    else showProblem($("key-status"), result);
  };
  $("layout-form").onsubmit = (event) => {
    event.preventDefault();
    preview("preview_layout", { ...state.layout, columns: Number($("columns").value), rows_below_dock: Number($("rows").value),
      clock_format: $("clock").value, fill_dock: $("fill").checked });
  };
  $("layout-reset").onclick = resetLayout;
  $("plan-apply").onclick = applyPlan;
  $("plan-close").onclick = () => $("plan").close();
  $("plan").oncancel = (event) => { if ($("plan-close").disabled) event.preventDefault(); };
  setTv(null);
  show("connect");
  const result = await call("start");
  if (result.ok) { $("version").textContent = result.version; showSaved(result.tvs); }
  else showProblem($("connect-status"), result);
  document.body.dataset.ready = "true";
}

if (window.pywebview && window.pywebview.api) begin();
else window.addEventListener("pywebviewready", begin, { once: true });
