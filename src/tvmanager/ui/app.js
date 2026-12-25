"use strict";
// Text from the TV is only ever set with textContent, so it can't become part of the page.

const $ = (id) => document.getElementById(id);
const GROUPS = {
  protected: ["Protected", "The TV needs these to start, show a home screen or be controlled. They are locked."],
  job: ["Has a job", "Each of these runs a feature. Turning one off is fine if you never use that feature."],
  app: ["Your apps", "Things you watch, listen to or use. The app never suggests removing these."],
  junk: ["Likely junk", "Adverts, tracking, shop demos and leftovers that most people never use."],
  unknown: ["Unknown", "There isn't enough information about these. Leave them alone unless you know what they do."],
};
const HELP = {
  timeout: ["Check the TV is fully on, not in standby.", "Check the address on the TV. It can change after a restart.",
    "Turn on USB debugging, and Network debugging if the TV has it."],
  refused: ["Turn on USB debugging in Developer options.", "If there is a Network or ADB debugging switch, turn that on too.",
    "If the TV only offers Wireless debugging, open My TV shows a pairing code."],
  unreachable: ["Check both are on the same network.",
    "On a Mac, open System Settings, Privacy & Security, Local Network, and allow this app. Then reopen it.",
    "Check the TV is on. A TV in standby can give the same error."],
  not_allowed: ["Connect again and watch the TV for a message asking to allow debugging.",
    "Choose Allow with the remote. Tick Always allow to skip this next time."],
  protocol: ["Check the address belongs to the TV and not another device.", "Restart the TV and try again."],
  no_adb: ["Install Google's SDK Platform-Tools using the link above, then open this app again."],
  pairing: ["Check the address, port and code. The port in the pairing window is different from the one on the main screen.",
    "The code changes each time you open that window, so use the one it shows now."],
  not_paired: ["Pair this computer first, under My TV shows a pairing code.",
    "Use the address and port from the main Wireless debugging screen. The port changes when debugging or the TV restarts."],
  lost: ["Check the TV is still on, then try again."],
  unfinished: ["Check the TV is on, then connect to it again.", "Open Backups and choose Put it back."],
  still_on: ["Check every debugging switch in Developer options is off, then check again.",
    "Some TVs only stop after a restart. Restart the TV, wait until its home screen shows, and check again."],
  no_answer: ["Check the TV is on and its address hasn't changed, then check again.",
    "You can also look in Developer options: every debugging switch should be off."],
  not_connected: ["Open Connect and enter the TV's address."],
};
const PHASES = {
  backing_up: "Saving a backup…", sending: "Sending the new home screen. Nothing has changed yet…",
  applying: "Switching the home screen…", checking: "Checking the TV's home screen…",
  installing: "Installing the new home screen…", switching_home: "It opens. Switching the TV to it…",
  undoing_launcher: "Bringing back the original home screen…",
  switching_apps: "Changing the apps…", undoing_apps: "That didn't work. Putting the apps back…",
  undoing: "That didn't work. Putting your old home screen back…",
};
const state = { tv: null, apps: [], group: null, home: null, layout: null, plan: null, planKind: "", images: {}, picked: new Set() };
let api;
let galleryRun = 0;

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
  state.picked.clear();
  $("search").value = "";
  $("state").value = $("origin").value = "all";
  $("tv-name").textContent = tv ? tv.name + ", Android " + tv.android : "No TV connected";
  $("disconnect").hidden = $("finish-open").hidden = !tv;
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
  state.picked.clear();
  const notes = [];
  if (differentTv) notes.push("This is a different TV from the one last seen at this address (" + differentTv + ").");
  if (result.unconfirmed.length) {
    notes.push("The TV didn't say which app is its " + result.unconfirmed.join(", ") + ". Every app that might be is locked.");
  }
  box.replaceChildren(...notes.map((note) => el("p", note)));
  if (result.unfinished && result.unfinished.kind === "apps") box.append(unfinishedApps(result.unfinished));
  const off = state.apps.filter((app) => !app.enabled).length;
  $("apps-summary").textContent = state.apps.length + " apps, " + off + " of them turned off. Tick apps to turn them off or on. Nothing changes until you confirm.";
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

function button(text, run, label) {
  const node = el("button", text);
  node.type = "button";
  node.onclick = run;
  if (label) node.setAttribute("aria-label", label);
  return node;
}

function unfinishedApps(point) {
  const box = el("div", undefined, "problem");
  const redo = { off: "Finish turning off", on: "Finish turning on" }[point.action];
  box.append(el("strong", "The last change to apps didn't finish: " + point.apps.join(", ") + "."));
  const actions = el("div", undefined, "actions");
  if (redo) {
    actions.append(button(redo, () => preview("preview_apps", point.action, point.packages)),
      button("Undo it", () => preview("preview_undo", point.id)));
  }
  actions.append(button("Keep it as it is now", async () => {
    const result = await call("keep_as_it_is", point.id);
    if (!result.ok) return showProblem($("apps-status"), result);
    state.home = null;
    await loadApps("");
  }));
  box.append(actions);
  return box;
}

const suggested = () => state.apps.filter((app) => app.group === "junk" && app.enabled);

function drawPicked() {
  const picked = state.apps.filter((app) => state.picked.has(app.package));
  const on = picked.filter((app) => app.enabled).length;
  $("picked").hidden = !picked.length;
  $("picked-count").textContent = picked.length + " selected";
  $("turn-off").hidden = !on;
  $("turn-off").textContent = "Turn off " + on;
  $("turn-on").hidden = on === picked.length;
  $("turn-on").textContent = "Turn on " + (picked.length - on);
  const count = suggested().length;
  $("suggest").hidden = !count;
  $("suggest").textContent = "Select suggested (" + count + ")";
  $("suggest-help").textContent = count ? "Ticks the likely junk that is still on, for you to review." : "No likely junk is on.";
}

function previewPicked(action) {
  const wanted = state.apps.filter((app) => state.picked.has(app.package) && app.enabled === (action === "off"));
  preview("preview_apps", action, wanted.map((app) => app.package));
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
  if (!app.preinstalled && app.group !== "protected") {
    const remove = button("Uninstall…", () => preview("preview_apps", "uninstall", [app.package]), "Uninstall " + (app.name || app.package));
    const cell = el("dd");
    cell.append(remove);
    facts.append(el("dt", "Remove for good"), cell);
  }
  const pick = el("label", undefined, "pick");
  if (app.group === "protected" && app.enabled) pick.title = "Locked. " + app.reason;
  else {
    const tick = el("input");
    tick.type = "checkbox";
    tick.dataset.pick = app.package;
    tick.checked = state.picked.has(app.package);
    tick.setAttribute("aria-label", "Select " + (app.name || app.package));
    tick.onchange = () => { state.picked[tick.checked ? "add" : "delete"](app.package); drawPicked(); };
    pick.append(tick);
  }
  row.append(pick, details);
  return row;
}

function drawList() {
  drawPicked();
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
  if (result.unfinished && result.unfinished.kind !== "apps") {
    boxes.forEach((box) => {
      showProblem(box, { message: "The last change to this TV didn't finish." });
      const button = el("button", "Put the old home screen back");
      button.type = "button";
      button.onclick = () => preview("preview_undo", result.unfinished.id);
      box.append(button);
    });
  }
  drawPoints();
  if (result.unsupported) {
    for (const name of ["home", "layout"]) {
      const box = $(name + "-status");
      if (!result.installable) { showProblem(box, { message: result.unsupported }); continue; }
      box.replaceChildren(el("p", "This TV has its original home screen. Install the cleanyourtv launcher to use these looks. You can go back at any time."),
        button("See what it does", () => preview("preview_launcher")));
    }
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
  const run = ++galleryRun;
  (async () => {
    for (const image of $("gallery").querySelectorAll("img")) {
      if (run !== galleryRun) return;
      image.src = await imageFor(image.parentNode.dataset.theme);
    }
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
    what.append(el("b", point.reason), el("small", new Date(point.created).toLocaleString() + (point.first ? ". Always kept." : "")));
    if (point.apps.length) what.append(el("small", point.apps.join(", ")));
    if (point.kind === "launcher" && point.status === "reverted") what.append(el("small", "The original home screen is back."));
    else if (words[point.status]) what.append(el("small", words[point.status]));
    const button = el("button", "Put it back");
    button.type = "button";
    const undoLabel = {
      home: "Put back the home screen from ",
      apps: "Put back the apps from ",
      launcher: "Go back to the original home screen from ",
    }[point.kind] || "Put back the backup from ";
    button.setAttribute("aria-label", undoLabel + new Date(point.created).toLocaleString());
    button.onclick = () => preview("preview_undo", point.id);
    row.append(what);
    if (point.action !== "uninstall" && !(point.kind === "launcher" && point.status === "reverted")) row.append(button);
    return row;
  });
  $("records").replaceChildren(...state.home.records.map((record) => {
    const box = el("div", undefined, "record");
    const add = el("button", "Add to backups");
    add.type = "button";
    add.onclick = async () => {
      const result = await call("import_record", record.name);
      if (!result.ok) return showProblem($("backups-status"), result);
      state.home = null;
      await loadHome();
    };
    box.append(el("p", "cleanyourtv's own scripts left a record on this computer from " + new Date(record.created).toLocaleString()
      + ", for a TV at " + record.host + ". " + record.off_now + " apps that were on then are off on this TV now. Add it if it was this TV, and you can turn them on again together."), add);
    return box;
  }));
  $("points").replaceChildren(...(rows.length ? rows : [el("li", "No backups yet. The first is made just before your first change.", "empty")]));
  $("backups-folder").textContent = "Saved in " + state.home.folder + (state.home.damaged ? ". Backups that can't be read: " + state.home.damaged + "." : "");
}

async function preview(name, ...args) {
  const dialog = $("plan");
  if (dialog.open) return;
  state.plan = null;
  $("plan-title").textContent = "Working out the changes…";
  $("plan-details").hidden = $("plan-apply").hidden = $("plan-image").hidden = $("plan-sure").hidden = true;
  $("sure").checked = $("plan-apply").disabled = false;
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
  state.planKind = name;
  $("plan-title").textContent = result.title;
  const forApps = Boolean(result.items);
  state.action = result.action;
  $("plan-heading").hidden = $("plan-pictures").hidden = forApps;
  $("plan-apps").replaceChildren(...(result.items || []).map((item) => {
    const row = el("li");
    row.dataset.group = item.group;
    row.append(el("b", item.name));
    if (item.name !== item.package) row.append(el("small", item.package));
    if (item.warning) row.append(el("span", item.warning));
    return row;
  }));
  $("plan-notes").replaceChildren(...result.notes.map((note) => el("li", note)));
  if (forApps) {
    $("plan-description").textContent = "";
    $("plan-settings").hidden = $("plan-credits").hidden = true;
    $("plan-details").hidden = $("plan-apply").hidden = false;
    $("plan-apply").textContent = name === "preview_undo" ? "Put it back" : name === "preview_launcher" ? "Install" : result.title;
    $("plan-sure").hidden = result.action !== "uninstall";
    $("plan-apply").disabled = result.action === "uninstall";
    return;
  }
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
  $("plan-credits").hidden = !result.credits;
  $("plan-credits").querySelector("pre").textContent = result.credits;
  $("plan-details").hidden = false;
  $("plan-apply").hidden = result.unchanged;
  $("plan-apply").textContent = { preview_theme: "Use this home screen", preview_layout: "Use this layout", preview_undo: "Put it back" }[name];
}

async function applyPlan() {
  const box = $("plan-status");
  const forApps = $("plan-heading").hidden;
  $("plan-details").hidden = $("plan-apply").hidden = $("plan-sure").hidden = true;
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
  if (result.ok && state.action === "launcher") {
    box.textContent = state.planKind === "preview_undo"
      ? "Done. Your original home screen is back."
      : "Done. The TV passed its checks. You can go back to how it was from Backups.";
  } else if (result.ok && forApps) {
    box.textContent = "Done. The TV passed its checks. This change is listed under Backups."
      + (result.refused.length ? " The TV refused to change: " + result.refused.join(", ") + "." : "");
  } else if (result.ok) box.textContent = "Done. Your TV has the new home screen, and the old one is under Backups.";
  else showProblem(box, result);
  $("plan-close").focus();
  await loadHome();
  if (forApps && state.tv) await loadApps("");
}

async function begin() {
  api = window.pywebview.api;
  document.querySelectorAll("nav button").forEach((button) => { button.onclick = () => show(button.dataset.view); });
  document.querySelectorAll("[data-link]").forEach((button) => { button.onclick = () => call("open_link", button.dataset.link); });
  $("connect-form").onsubmit = (event) => { event.preventDefault(); connectTo($("address").value); };
  $("pair-form").onsubmit = async (event) => {
    event.preventDefault();
    const box = $("pair-status");
    box.textContent = "Pairing…";
    connecting(true);
    const result = await call("pair", $("pair-address").value, $("pair-code").value);
    connecting(false);
    $("pair-code").value = "";
    if (!result.ok) return showProblem(box, result);
    box.textContent = "Paired. Close that window on the TV, then type the address and port from the main Wireless debugging screen above and choose Connect.";
    $("address").value = $("pair-address").value.split(":")[0] + ":";
    $("address").focus();
  };
  $("simulated").onclick = async () => {
    const result = await call("connect_simulated");
    if (result.ok) await opened(result); else showProblem($("connect-status"), result);
  };
  $("finish-open").onclick = () => {
    $("finish-status").textContent = "";
    $("finish-close").textContent = "Close";
    $("finish").showModal();
  };
  $("finish-close").onclick = () => $("finish").close();
  $("finish-check").onclick = async () => {
    const box = $("finish-status");
    box.textContent = "Asking the TV…";
    $("finish-check").disabled = true;
    const simulated = state.tv && state.tv.address === "simulated";
    const result = await call("check_off");
    $("finish-check").disabled = false;
    if (!result.ok) return showProblem(box, result);
    setTv(null);
    show("connect");
    if (result.state === "off") {
      box.textContent = simulated
        ? "This was the simulated TV, so there is no real connection to check."
        : "Debugging is off. The TV refused a new connection.";
      $("finish-close").textContent = "Done";
    } else if (result.state === "on") {
      showProblem(box, { code: "still_on", message: "The TV still accepts debugging connections." });
    } else {
      showProblem(box, { code: "no_answer", message: "The TV didn't answer, so this can't tell whether debugging is off." });
    }
  };
  $("licences").ontoggle = async () => {
    const box = $("licences").querySelector("pre");
    if (!$("licences").open || box.textContent) return;
    const result = await call("licences");
    box.textContent = result.ok ? result.text : result.message;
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
  $("suggest").onclick = () => {
    suggested().forEach((app) => state.picked.add(app.package));
    state.group = "junk";
    $("search").value = "";
    $("state").value = "on";
    $("origin").value = "all";
    drawBars();
    drawList();
  };
  $("turn-off").onclick = () => previewPicked("off");
  $("turn-on").onclick = () => previewPicked("on");
  $("clear").onclick = () => { state.picked.clear(); drawList(); };
  $("sure").onchange = () => { $("plan-apply").disabled = !$("sure").checked; };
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
