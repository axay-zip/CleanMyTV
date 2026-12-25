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
  not_connected: ["Open Connect and enter the TV's address."],
};
const state = { tv: null, apps: [], group: null };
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
  for (const name of ["connect", "apps", "about"]) $("view-" + name).hidden = name !== view;
  document.querySelectorAll("nav button").forEach((button) => {
    if (button.dataset.view === view) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });
  if (view === "apps" && !state.tv) {
    $("apps-title").textContent = "Apps";
    showProblem($("apps-status"), { code: "not_connected", message: "No TV is connected." });
  }
}

function setTv(tv) {
  state.tv = tv;
  state.apps = [];
  state.group = null;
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
  show("apps");
  await loadApps(result.different_tv);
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
  $("apps-summary").textContent = state.apps.length + " apps, " + off + " of them turned off. This version only looks. It can't change your TV.";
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
  add("Origin", app.preinstalled ? "Came with the TV" : "Installed later");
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
  setTv(null);
  show("connect");
  const result = await call("start");
  if (result.ok) { $("version").textContent = result.version; showSaved(result.tvs); }
  else showProblem($("connect-status"), result);
  document.body.dataset.ready = "true";
}

if (window.pywebview && window.pywebview.api) begin();
else window.addEventListener("pywebviewready", begin, { once: true });
