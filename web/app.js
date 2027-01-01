"use strict";
const $ = (s) => document.querySelector(s),
  $$ = (s) => Array.from(document.querySelectorAll(s));
const root = $("#root"),
  dialog = $("#modal"),
  demo = !!window.sandboxPBX,
  testData = window.sandboxPBX;
const esc = (x = "") =>
  String(x ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const icon = (n, size = 18) =>
  `<svg class="icon" aria-hidden="true" viewBox="0 0 24 24" width="${size}" height="${size}" stroke="currentColor" fill="none" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${IC[n] || IC.Circle}</svg>`;
const btn = (act, label, ico = "", cls = "", attrs = "") =>
  `<button type="button" class="${cls}" data-act="${esc(act)}" ${attrs}>${ico ? icon(ico, 17) : ""}${label}</button>`;
const mini = (a, i, title, cls = "") =>
  btn(
    a,
    "",
    i,
    "square " + cls,
    `aria-label="${esc(title)}" title="${esc(title)}"`,
  );
const tag = (s, color = "muted", dot = false) =>
  `<span class="tag ${color}">${dot ? "<i></i>" : ""}${esc(s)}</span>`;
const cash = (v) =>
  new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 6,
  }).format((+v || 0) / 1e6);
const dur = (s) =>
  [
    s >= 3600 ? Math.floor(s / 3600) : null,
    Math.floor(s / 60) % 60,
    Math.floor(s) % 60,
  ]
    .filter((x) => x != null)
    .map((i) => String(i).padStart(2, "0"))
    .join(":");
const stamp = (x) =>
  new Date(x * 1000).toLocaleString("en-US", {
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  });
const langs = {
  en: "English",
  es: "Spanish",
  fr: "French",
  de: "German",
  ja: "Japanese",
  pt: "Portuguese",
  it: "Italian",
  zh: "Chinese",
  hi: "Hindi",
  ko: "Korean",
  ar: "Arabic",
  ru: "Russian",
  nl: "Dutch",
  pl: "Polish",
  id: "Indonesian",
  tr: "Turkish",
  vi: "Vietnamese",
};
const nav = [
  [
    "Workspace",
    ["portal", "My workspace", "UserRound"],
    ["home", "Overview", "LayoutDashboard"],
    ["calls", "Live calls", "AudioLines"],
    ["history", "Call history", "History"],
    ["mail", "Voicemail", "Voicemail"],
  ],
  [
    "Phone system",
    ["extension", "Extensions", "Contact"],
    ["trunk", "SIP trunks", "Cable", 1],
    ["did", "Phone numbers", "Hash", 1],
    ["forward", "Forwarding", "PhoneForwarded", 1],
    ["ivr", "Call routing", "Workflow"],
  ],
  [
    "Contact center",
    ["agent", "Agent desk", "Headset"],
    ["queue", "Queues", "ListMusic"],
    ["campaign", "Campaigns", "Megaphone"],
    ["ai", "Interpreter", "Languages"],
  ],
  [
    "Management",
    ["users", "Users & access", "Users"],
    ["billing", "Billing & rates", "Wallet", 1],
    ["settings", "System", "Settings2", 1],
  ],
];
let S,
  page = location.hash.slice(1) || "home",
  tab = "",
  period = 1,
  tenant = new URLSearchParams(location.search).get("t") || "",
  search = "",
  filter = "",
  limit = 50,
  toastTimer,
  prev = "",
  currentModal = "",
  pending = false,
  scopeLead = "",
  rangeFilter = "all",
  chartKind = "all";
const admin = () => S.user === "admin";
const workspace = () => S.tenants.find((t) => t.id === S.t);
const find = (k, id) => S[k].find((x) => x.id === id);
const nameOf = (n) =>
  find("extension", n)?.name ||
  find("queue", n)?.name ||
  find("ivr", n)?.name ||
  find("room", n)?.name ||
  format(n);
function format(n) {
  return String(n || "").replace(/^\+1(\d{3})(\d{3})(\d{4})$/, "+1 ($1) $2-$3");
}
const title = (k) =>
  nav.flatMap((a) => a.slice(1)).find((i) => i[0] == k)?.[1] || k;
function notify(text) {
  if (dialog.open) {
    let inline = $("#dialogNotice");
    if (!inline) {
      inline = document.createElement("p");
      inline.id = "dialogNotice";
      inline.setAttribute("role", "alert");
      inline.className = "err";
      dialog.querySelector(".fields")?.prepend(inline);
    }
    inline.textContent = text;
    return;
  }
  let t = $("#toast");
  t.textContent = text;
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.hidden = true), 3800);
}
function select(name, options, value = "", cls = "") {
  let list = Array.isArray(options)
    ? options.map((v) => (Array.isArray(v) ? v : [v, v]))
    : Object.entries(options);
  return `<select class="${cls}" name="${name}" aria-label="${name}">${list.map(([v, l]) => `<option value="${esc(v)}" ${String(v) == String(value) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
}
async function request(path, data) {
  if (demo) return testData.request(path, data, tenant);
  let wav = data instanceof File;
  let res = await fetch(
    "/api/" +
      path +
      (path.includes("?") ? "&" : "?") +
      "t=" +
      encodeURIComponent(tenant || "main"),
    data
      ? {
          method: "POST",
          body: wav ? data : JSON.stringify(data),
          headers: { "Content-Type": wav ? "audio/wav" : "application/json" },
        }
      : {},
  );
  if (res.status === 401) {
    login();
    throw new Error("Sign in to continue");
  }
  if (res.status === 403) throw Error("Permission denied for this account.");
  if (res.status === 429)
    throw new Error("Too many attempts. Try again in a minute.");
  if (!res.ok)
    throw new Error(
      (await res.json().catch(() => ({}))).error ||
        "Request failed • " + res.status,
    );
  return res.json();
}
function login() {
  S = null;
  tenant = "";
  page = location.hash.slice(1) || "home";
  disconnect();
  dialog.close();
  root.innerHTML = `<main class="auth"><form class="login card" data-form="login"><div class="brand"><img src="brand.svg" width="40" alt="">Relay <small>PBX</small></div>
 <h1>Sign in</h1><p>${isDesk ? "Connect to your WebRTC agent desk." : "Access your Relay workspace."}</p>
 <label>Workspace<input name="tenant" required value="main" autocomplete="organization"></label>
 <label>Email or admin<input name="user" required placeholder="name@company.com or admin" autocomplete="username"></label>
 <label>Password<input type="password" required name="password" autocomplete="current-password"></label>
 <button class="primary">Sign in</button><p class="err" role="alert"></p></form></main>`;
}
function shell() {
  if (isDesk) return deskShell();
  if (!visiblePage(page) || page === "agent") page = landing();
  let name = S.me.name;
  root.innerHTML = `<div class="app">
 <div class="veil" data-act="menu"></div>
 <aside><div class="brand"><img width="35" src="brand.svg" alt="">Relay <small>PBX</small></div>
 <nav>${nav
   .map(([head, ...items]) => {
     let links = items.filter((s) => visiblePage(s[0]));
     return links.length
       ? `<div class="section">${head}</div>` +
           links
             .map(([key, label, ic]) =>
               btn(
                 "go:" + key,
                 esc(label) +
                   (key === "calls"
                     ? `<span class="count">${S.calls.length}</span>`
                     : ""),
                 ic,
                 "nav",
                 'title="' + label + '"',
               ),
             )
             .join("")
       : "";
   })
   .join("")}${admin()?`<a class="nav" href="${demo?"/customer.html":"/forwarding"}?t=${encodeURIComponent(S.t)}">${icon("Users")}Forwarding setup</a>`:""}</nav>
 <div class="user"><div class="avatar">${esc(name[0])}</div><div class="grow"><b>${esc(name)}</b><small>${admin() ? "System admin" : esc(S.me.line ? "Ext. " + S.me.line : S.user)}</small></div>${!demo ? btn("logout","Sign out","","plain") : ""}${mini(demo ? "reset" : "logout", demo ? "RefreshCw" : "LogOut", demo ? "Reset preview" : "Sign out")}</div></aside>
 <main class="main"><header><div class="row">${mini("menu", "PanelLeft", "Toggle navigation")}<span class="divider"></span>${btn("workspaces", esc(workspace().name) + icon("ChevronDown", 15), "Building2", "plain ws")}</div>
 <div class="row actions">${admin() ? `<a class="setupLink" href="${demo?"/customer.html":"/forwarding"}?t=${encodeURIComponent(S.t)}">Forwarding setup</a>` : ""}${demo ? (admin() ? btn("preview", "Preview", "Info", "preview") : btn("adminview", "Admin view", "ArrowLeft", "preview")) : ""}
 <span class="status"><i></i>${demo ? "Sample data" : "Server online"}</span>
 <span class="divider"></span>${mini("global", "Search", "Search the console")}${can("phone") ? btn("phone", "<span>Agent desk</span>", "Headset", "primary dial") : ""}</div></header>
 <div id="body"></div></main></div>`;
}
function go(k, sub = "") {
  if (!visiblePage(k)) return notify("You don’t have access to this section.");
  if (k === "agent") return dial();
  if (sub && !canTab(sub)) return;
  if (!isDesk) history.replaceState(null, "", "#" + k);
  page = k;
  tab = sub;
  limit = 50;
  search = filter = "";
  rangeFilter = "all";
  prev = "";
  $(".app")?.classList.remove("open");
  dialog.close();
  render();
  window.scrollTo(0, 0);
}
async function refresh(force = false) {
  if (pending) return;
  pending = true;
  try {
    const data = await request(
      "state" +
        (!demo && S && S.t === tenant
          ? "?after=" + encodeURIComponent(S.watermark)
          : ""),
    );
    if(data.customer || (data.forwarding_pending && !new URLSearchParams(location.search).has("legacy"))){
      location.replace((demo?"/customer.html":"/forwarding")+"?t="+encodeURIComponent(data.t));return;
    }
    if (data.cdr === null && S) data.cdr = S.cdr;
    let reset = !S || !$("#body") || data.t !== S.t || S.user !== data.user;
    S = data;
    tenant = S.t;
    if (reset) {
      dialog.close();
      shell();
      prev = "";
    } else if ($(".ws"))
      $(".ws").innerHTML =
        icon("Building2", 17) + esc(workspace().name) + icon("ChevronDown", 15);
    if (S && !demo && $(".status"))
      $(".status").innerHTML = "<i></i>Server online";
    if (
      force ||
      reset ||
      (!dialog.open && !$("#body")?.contains(document.activeElement))
    )
      render();
    if (dialog.open && currentModal.startsWith("call:")) updateControl();
  } catch (e) {
    if (S) {
      if ($(".status")) $(".status").textContent = "Disconnected";
      notify(e.message);
    } else if (!$(".login")) {
      login();
      notify(e.message);
    }
  } finally {
    pending = false;
  }
}
function head(label, tools = "", subtitle = "") {
  return `<div class="pagehead"><div><h1>${esc(label)}</h1>${subtitle ? `<p>${esc(subtitle)}</p>` : ""}</div><div class="row tools">${tools}</div></div>`;
}
function render() {
  if (!S) return;
  if (isDesk) return renderDesk();
  $$(".nav").forEach((n) => {
    n.classList.toggle("active", n.dataset.act === "go:" + page);
    if (n.classList.contains("active")) n.setAttribute("aria-current", "page");
    else n.removeAttribute("aria-current");
  });
  if ($(".count")) $(".count").textContent = S.calls.length;
  if (tab && !canTab(tab)) tab="";
  let html =
    page === "users"
      ? usersPanel()
      : page === "forward"
        ? (tab === "fcd" ? forwardingHistory() : ["froute","fgroup","ingress"].includes(tab) ? listPage() : forwardingPanel())
        : page === "portal"
          ? personalPanel()
          : page === "home"
            ? home()
            : page === "calls"
              ? live()
              : page === "history" || page === "mail"
                ? logs()
                : page === "ai"
                  ? interpreter()
                  : page === "settings"
                    ? settings()
                    : listPage();
  if (prev !== html) {
    $("#body").innerHTML = html;
    prev = html;
  }
}
function historySeries() {
  let end = new Date(S.now * 1000);
  if (period !== 1) end.setHours(23, 59, 59, 999);
  let count = period === 1 ? 24 : period,
    step = period === 1 ? 3600 : 86400,
    last = Math.ceil(+end / 1000),
    start = last - count * step;
  let bins = Array.from({ length: count }, (_, i) => ({
    at: start + step * i,
    in: 0,
    out: 0,
    internal: 0,
    answered: 0,
    dur: 0,
  }));
  let all = S.cdr.filter((x) => x.start >= start && x.start < last);
  all.forEach((x) => {
    let b = bins[Math.floor((x.start - start) / step)];
    if (["outbound", "forwarded"].includes(x.direction)) b.out++;
    else if (x.direction === "inbound") b.in++;
    else b.internal++;
    if (["Voicemail", "Answered"].includes(x.state)) {
      b.answered++;
      b.dur += x.seconds;
    }
  });
  return {
    bins,
    all,
    answered: bins.reduce((s, b) => s + b.answered, 0),
    seconds: bins.reduce((s, b) => s + b.dur, 0),
  };
}
function smooth(points) {
  return points
    .map(([x, y], i) => {
      if (!i) return "M" + x + " " + y;
      let [px, py] = points[i - 1],
        mid = (px + x) / 2;
      return `C${mid} ${py} ${mid} ${y} ${x} ${y}`;
    })
    .join(" ");
}
function spark(series, color, id) {
  let low = Math.min(...series) * 0.92,
    hi = Math.max(...series, 1) - low,
    p = series.map((v, i) => [
      (i * 100) / (series.length - 1),
      33 - (29 * (v - low)) / hi,
    ]),
    d = smooth(p);
  return `<svg class="spark" viewBox="0 0 100 38" preserveAspectRatio="none" aria-hidden="true"><defs><linearGradient x1="0" y1="0" x2="0" y2="1" id="s${id}"><stop stop-color="${color}" stop-opacity=".19"/><stop offset="1" stop-color="${color}" stop-opacity="0"/></linearGradient></defs><path d="${d} L100 38 H0Z" fill="url(#s${id})"/><path d="${d}" fill="none" stroke-width="2" stroke="${color}" stroke-linecap="round"/></svg>`;
}
function volume(bins) {
  let max = Math.max(...bins.map((b) => Math.max(b.in + b.internal, b.out)), 4);
  let size = 10 ** Math.floor(Math.log10(max / 4)),
    step = (Math.ceil((max / 4 / size) * 2) * size) / 2,
    peak = 4 * step;
  let n = bins.length,
    w = 640,
    h = 178;
  let x = (i) => (w * i) / (n - 1),
    y = (v) => h * (1 - v / peak);
  let label = (b) =>
    new Date(b.at * 1000).toLocaleString(
      "en-US",
      period === 1 ? { hour: "numeric" } : { day: "numeric", month: "short" },
    );
  let plot = (k, c) => {
    let d = smooth(
      bins.map((b, i) => [x(i), y(b[k] + (k === "in" ? b.internal : 0))]),
    );
    return `<defs><linearGradient id="g${k}" x1="0" y1="0" x2="0" y2="1"><stop stop-color="${c}" stop-opacity=".2"/><stop offset="1" stop-color="${c}" stop-opacity=".015"/></linearGradient></defs><path d="${d} L${w} ${h}H0Z" fill="url(#g${k})"/><path d="${d}" stroke="${c}" stroke-linecap="round" fill="none" vector-effect="non-scaling-stroke" stroke-width="2.5"/>`;
  };
  let ticks = Array.from({ length: 7 }, (_, i) =>
    Math.round((i * (n - 1)) / 6),
  );
  return `<section class="card chart"><div class="row between"><h2>Call volume</h2><div class="row legend">${[["in", bins.some((b) => b.internal) ? "In + local" : "Inbound"], "out"].map((v, i) => btn("chart:" + (i ? "out" : "in"), `<i class="d${i}"></i>${i ? "Outbound" : v[1]}`, "", "plain " + (chartKind === "all" || chartKind === (i ? "out" : "in") ? "" : "fade"))).join("")}</div></div>
 <div class="plot"><div class="scale">${[4, 3, 2, 1, 0].map((i) => `<span>${i * step}</span>`).join("")}</div>
 <div class="graph">${[0, 1, 2, 3, 4].map((i) => `<div class="gridline" style="top:${25 * i}%"></div>`).join("")}
 <svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="Calls per interval">${chartKind !== "out" ? plot("in", "#119a72") : ""}${chartKind !== "in" ? plot("out", "#8270e5") : ""}</svg>
 ${bins.map((b, i) => `<div class="hoverbar" style="left:${(100 * i) / (n - 1)}%;width:${100 / (n - 1)}%"><div class="tip ${i > n * 0.65 ? "right" : ""}"><b>${label(b)}</b><br>Inbound &nbsp; ${b.in}<br>Internal &nbsp; ${b.internal}<br>Outbound &nbsp; ${b.out}</div></div>`).join("")}
 <div class="axis">${ticks.map((i) => `<span style="left:${(100 * i) / (n - 1)}%">${label(bins[i])}</span>`).join("")}</div></div></div></section>`;
}
function agents() {
  const cats = [
    ["Available", "#17a57c"],
    ["On call", "#8874e7"],
    ["Paused", "#f4b34b"],
    ["Offline", "#e1e6e5"],
  ];
  let total = S.extension.length,
    pos = 0,
    parts = "",
    legend = "";
  cats.forEach(([key, c]) => {
    let count = S.extension.filter(
      (x) =>
        (({ "Do not disturb": "Paused", Disabled: "Offline" })[x.status] ||
          x.status) === key,
    ).length;
    let pct = total ? (count * 100) / total : 0;
    if (count)
      parts += `<circle cx="70" cy="70" r="59" pathLength="100" stroke="${c}" stroke-dasharray="${Math.max(0.5, pct - (pct === 100 ? 0 : 1.25))} 100" stroke-dashoffset="${-pos}"/>`;
    pos += pct;
    legend += `<div><i style="background:${c}"></i>${key}<b>${count}</b></div>`;
  });
  return `<section class="card availability"><div class="row between"><h2>Agent status</h2>${btn("go:extension", "View all", "", "link")}</div>
 <div class="agentbody"><div class="donut"><svg viewBox="0 0 140 140" fill="none" stroke-width="17">${parts || '<circle cx="70" cy="70" r="59" stroke="#eef1f1"/>'}</svg><strong>${total}<small>Agents</small></strong></div><div class="agentlist">${legend}</div></div></section>`;
}
function home() {
  const { bins, all, answered, seconds } = historySeries();
  const metrics = [
    [
      "Total calls",
      "Phone",
      all.length.toLocaleString(),
      bins.map((b) => b.in + b.out + b.internal),
      "#119a72",
      "history",
    ],
    [
      "Live calls",
      "AudioLines",
      S.calls.length,
      bins
        .map(
          (b, i) =>
            S.cdr.filter((c) => c.start <= b.at && c.start + c.seconds >= b.at)
              .length,
        )
        .slice(0, -1)
        .concat([S.calls.length]),
      "#8270e5",
      "calls",
    ],
    [
      "Answer rate",
      "PhoneIncoming",
      (all.length ? +((answered * 100) / all.length).toFixed(1) : 0) + "%",
      bins.map((b) => b.answered / Math.max(1, b.in + b.out + b.internal)),
      "#3486d8",
      "history",
    ],
    [
      "Avg. duration",
      "Clock3",
      dur(answered ? Math.round(seconds / answered) : 0),
      bins.map((b) => b.dur / Math.max(b.answered, 1)),
      "#e49b34",
      "history",
    ],
  ];
  let tools =
    `<div class="selector">${icon("CalendarDays", 16)}${select(
      "period",
      [
        [1, "Last 24 hours"],
        [7, "Last 7 days"],
        [30, "Last 30 days"],
      ],
      period,
    )}</div>` + (can("export") ? btn("export", "Export", "Download") : "");
  return (
    head("Overview", tools) +
    (!S.extension.length && admin()
      ? `<div class="intro"><div><h2>Connect your first two phones</h2><p>Create two extensions, then assign each to an account in Users & access.</p></div>${btn("add:extension", "Add extension", "Plus", "primary")}</div>`
      : "") +
    `<div class="metrics">${metrics.map(([name, ic, num, series, c, key], i) => `<button class="metric card" data-act="go:${key}"><div class="row"><span class="tile" style="--accent:${c}">${icon(ic, 17)}</span>${name}</div><div class="metricnum">${num}${spark(series, c, i)}</div></button>`).join("")}</div>
 <div class="analytics">${volume(bins)}${agents()}</div>
 <section class="card"><div class="cardhead row between"><h2>Live calls <span class="num">${S.calls.length}</span></h2>${btn("go:calls", "View all calls", "", "link")}</div>${callTable(S.calls.slice(0, 6))}</section>`
  );
}
function table(cols, rows, empty = "No entries yet", ico = "Inbox") {
  return rows.length
    ? `<div class="scroll"><table><thead><tr>${cols.map((t) => `<th>${esc(t)}</th>`).join("")}</tr></thead><tbody>${rows.map((row) => "<tr>" + row.map((c) => `<td>${c}</td>`).join("") + "</tr>").join("")}</tbody></table></div>`
    : `<div class="empty">${icon(ico, 26)}<span>${esc(empty)}</span></div>`;
}
const callColor = (s) =>
  ["Answered", "Available", "Connected", "Conference"].includes(s)
    ? "green"
    : ["On call", "Voicemail", "Menu"].includes(s)
      ? "purple"
      : ["Ringing", "Waiting", "Paused", "On hold"].includes(s)
        ? "orange"
        : s === "Offline"
          ? "muted"
          : "red";
function person(n, dir) {
  const ic = {
    inbound: "PhoneIncoming",
    outbound: "PhoneOutgoing",
    internal: "ArrowRightLeft",
    forwarded: "PhoneForwarded",
  };
  return `<div class="row person">${dir ? `<span class="direction ${dir === "outbound" ? "purple" : dir === "internal" ? "blue" : "green"}" title="${esc(dir)}">${icon(ic[dir] || "Phone", 16)}</span>` : ""}<div><b>${esc(nameOf(n))}</b>${nameOf(n) !== format(n) ? `<small>Ext. ${esc(n)}</small>` : ""}</div></div>`;
}
function callTable(rows) {
  return table(
    ["Caller", "Destination", "Status", "Duration", "Interpreter", ""],
    rows.map((c) => [
      person(c.src, c.direction),
      person(c.target),
      tag(c.state, callColor(c.state), true),
      `<span class="timer" data-start="${c.start}">${dur(S.now - c.start)}</span>`,
      c.interpreting?.length
        ? `<span class="row lang">${icon("Languages", 16)} ${c.interpreting.map(esc).join(" ↔ ").toUpperCase()}</span>`
        : `<span class="sub">Off</span>`,
      mini("call:" + c.id, "Ellipsis", "Control call"),
    ]),
    "No live calls. Incoming and outgoing calls appear here.",
    "Phone",
  );
}
function bar(choices = []) {
  return `<div class="toolbar row"><div class="search">${icon("Search", 17)}<input id="search" aria-label="Search" type="search" placeholder="Search…" value="${esc(search)}"></div>${choices.length ? select("filter", [["", "All statuses"], ...choices], filter) : ""}</div>`;
}
function matches(x) {
  return (
    (!search ||
      Object.values(x)
        .join(" ")
        .toLowerCase()
        .includes(search.toLowerCase())) &&
    (!filter || [x.status, x.state, x.direction, x.campaign].includes(filter))
  );
}
function live() {
  return (
    head(
      "Live calls",
      can("phone") ? btn("phone", "Agent desk", "Headset", "primary") : "",
    ) +
    agentRoster() +
    `<section class="card">${bar(["Connected", "Ringing", "Waiting", "On hold", "Conference"])}${callTable(S.calls.filter(matches))}</section>`
  );
}
function logs() {
  let mail = page === "mail",
    items = S.cdr.filter((c) => (!mail || c.mailbox) && matches(c));
  return (
    head(
      title(page),
      can("export") ? btn("export", "Export CDR", "Download") : "",
    ) +
    `<section class="card">${bar(mail ? [] : ["Answered", "Busy", "No answer", "Rejected", "Voicemail", "Unregistered", "Cancelled"])}${table(
      [
        "Started",
        "Caller",
        mail ? "Mailbox" : "Destination",
        "Result",
        "Duration",
        ...(can("billing") && !mail ? ["Charge"] : []),
        "",
      ],
      items
        .slice(0, limit)
        .map((c) => [
          stamp(c.start),
          person(c.src, c.direction),
          person(mail ? c.mailbox : c.target),
          tag(c.state, callColor(c.state)),
          dur(c.seconds),
          ...(can("billing") && !mail ? [cash(c.amount)] : []),
          mini("details:" + c.id, mail ? "Play" : "Ellipsis", "View details"),
        ]),
      mail ? "Your inbox is empty" : "No matching calls",
      mail ? "Voicemail" : "History",
    )}${more(items)}</section>`
  );
}
function more(items) {
  return items.length > limit ? btn("more", "Load more", "", "more") : "";
}

const configs = {
  extension: [
    "Extension",
    "Manage SIP accounts and browser phones.",
    ["Number", "Name", "Status", "Device", "Language", "Outbound"],
    (x) => [
      esc(x.id),
      esc(x.name),
      tag(x.status, callColor(x.status), true),
      esc(x.device || "—"),
      langs[x.lang],
      yn(x.outbound),
    ],
    [
      "id|Extension number",
      "name|Display name",
      "password|Password|password",
      "lang|Preferred language|languages|en",
      "timeout|Ring time (seconds)|number|22",
      "mailbox|Voicemail|check|1",
      "outbound|Allow paid outbound calls|check",
      "record|Record connected calls with consent|check",
      "dnd|Do not disturb|check",
    ],
  ],
  trunk: [
    "SIP trunk",
    "IP-authenticated IPv4 peers. The signaling IP and port must match the carrier.",
    ["Trunk", "Peer", "Caller ID", "Inbound", "Outbound"],
    (x) => [
      pair(x),
      esc(x.host) + ":" + x.port,
      esc(x.caller),
      yn(x.inbound),
      yn(x.outbound),
    ],
    [
      "id|Trunk ID",
      "name|Name",
      "host|IPv4 address",
      "port|SIP port|number|5060",
      "caller|Verified caller ID (+E.164)",
      "inbound|Accept calls to assigned DIDs|check",
      "outbound|Route outbound traffic|check",
    ],
  ],
  did: [
    "Phone number",
    "Map inbound DIDs to an extension, conference, queue, IVR or forwarding rule.",
    ["Number", "Label", "Trunk", "Destination"],
    (x) => [esc(format(x.id)), esc(x.name), esc(x.trunk), person(x.target)],
    [
      "id|DID (+E.164)",
      "name|Label",
      "trunk|Inbound trunk|@trunk",
      "target|Destination number or approved route/group|destination",
    ],
  ],
  froute: [
    "Forwarding route",
    "Direct IP-authenticated SIP egress. Allowlist the destination in RELAY_FORWARD_NETWORKS; enable RELAY_IP_FORWARD.",
    ["Route", "Gateway", "SIP user", "Caller ID", "Active / limit", "Health", "USD / min"],
    (x) => [pair(x), esc(x.host) + ":" + x.port, esc(x.user || "Original DID"), esc(x.caller || "Preserve"), x.active + " / " + x.limit, tag(x.health || "Unknown", x.health === "Up" ? "green" : x.health === "Down" ? "orange" : "muted"), cash(x.price * 1e6)],
    ["id|Route ID", "name|Name", "host|Destination IPv4", "port|SIP port|number|5060",
     "user|SIP user override (blank preserves original DID)|optional", "caller|Verified caller ID override (blank preserves caller)|optional",
     "limit|Maximum concurrent calls|number|10", "timeout|Ring timeout in seconds|number|30",
     "price|USD per minute (0 for unmetered private routing)|number|0", "block|Billing increment (seconds)|number|60", "probe|Monitor SIP OPTIONS (skip Down routes)|check"]
  ],
  fgroup: [
    "Forwarding route group",
    "Ordered failover or round-robin start. Only one remote destination is attempted at a time.",
    ["Group", "Routes in priority order", "Strategy", "Active / limit"],
    (x) => [pair(x), esc(x.members), esc(x.strategy), x.active + " / " + x.limit],
    ["id|Group ID", "name|Name", "members|Route IDs, comma separated in priority order", "strategy|Strategy|priority,round-robin", "limit|Maximum concurrent calls|number|20"]
  ],
  ingress: [
    "IP-to-IP ingress",
    "Trust only the exact sender IP and source port plus a number prefix. Explicit DID mappings always take precedence. Admin only.",
    ["Rule", "Source IP and port", "Prefix", "Forward to", "Limit"],
    (x) => [pair(x), esc(x.host) + ":" + x.port, esc(x.prefix), destinationLabel(x.target), x.limit],
    ["id|Ingress ID", "name|Name", "host|Authorized source IPv4", "port|Authorized source port|number|5060", "prefix|Required number prefix (e.g. +1202)", "target|Forwarding route or group|destination", "limit|Maximum concurrent calls|number|20"]
  ],
  forward: [
    "Forwarding rule",
    "Forward an extension or short code to a different destination. One condition per source.",
    ["Source", "Label", "Condition", "Destination", "Time zone"],
    (x) => [
      esc(x.id),
      esc(x.name),
      esc(x.when),
      person(x.target),
      x.when === "schedule" ? esc(x.zone) : "—",
    ],
    [
      "id|Source extension or code",
      "name|Label",
      "when|Condition|always,busy,noanswer,offline,schedule",
      "target|Destination number",
      "zone|IANA time zone|text|Asia/Kolkata",
      "days|Weekdays (1 Mon – 7 Sun)|text|12345",
      "start|Start hour (0–23)|number|9",
      "end|End hour (1–24)|number|18",
    ],
  ],
  ivr: [
    "IVR menu",
    "Callers press a digit to choose a route. Upload a 16-bit PCM WAV after creating a menu.",
    ["Menu", "Routes", "No input", "Greeting"],
    (x) => [
      pair(x),
      esc(x.options),
      esc(x.fallback || "Hang up"),
      x.prompt ? "WAV" : "Beep",
    ],
    [
      "id|Menu number",
      "name|Name",
      "options|Digit routes|text|1=101,2=102",
      "fallback|No input destination|optional",
    ],
  ],
  room: [
    "Conference",
    "Each room mixes up to eight participants. Anyone able to reach this code can join.",
    ["Room", "Name", "Participants"],
    (x) => [
      esc(x.id),
      esc(x.name),
      S.calls.filter((c) => c.target === x.id && c.state === "Conference")
        .length + "/8",
    ],
    ["id|Room number", "name|Name"],
  ],
  queue: [
    "Queue",
    "Distribute callers to available extensions and route unanswered calls to a fallback.",
    ["Queue", "Strategy", "Members", "Waiting", "Timeout"],
    (x) => [
      pair(x),
      esc(x.mode),
      esc(x.members),
      x.waiting || 0,
      x.timeout + " s",
    ],
    [
      "id|Queue number",
      "name|Name",
      "mode|Distribution|round-robin,ordered,simultaneous,longest-idle",
      "members|Extensions separated by commas",
      "timeout|Queue timeout (seconds)|number|45",
      "fallback|Fallback destination|optional",
    ],
  ],
  campaign: [
    "Campaign",
    "Set dialing mode, calling hours and follow-up policy. Agents join a campaign on the separate WebRTC page.",
    ["Campaign", "Mode", "Contacts", "Open", "Script"],
    (x) => [
      pair(x),
      tag(x.mode || "preview", "green"),
      can("lead") ? S.lead.filter((l) => l.campaign === x.id).length : "—",
      S.lead.filter(
        (l) => l.campaign === x.id && ["New", "Callback"].includes(l.status),
      ).length,
      `<span class="clip">${esc(x.notes || "—")}</span>`,
    ],
    [
      "id|Campaign ID",
      "name|Name",
      "mode|Dialing mode|preview,manual,progressive,inbound",
      "notes|Agent script|area",
      "wrap|Wrap-up after disposition (seconds)|number|10",
      "retry|Busy or no-answer retry (minutes, 0 disables)|number|0",
      "attempts|Attempt limit for retries|number|3",
    ],
  ],
  lead: [
    "Contact",
    "Review consent, suppression and callbacks before calling.",
    ["Name", "Number", "Campaign", "Outcome", "Permission", "Callback"],
    (x) => [
      esc(x.name),
      esc(format(x.number)),
      esc(x.campaign),
      tag(x.status),
      x.blocked ? tag("Blocked", "red") : yn(x.consent),
      esc(x.due?.replace("T", " ") || "—"),
    ],
    [
      "name|Contact name",
      "number|Number (+E.164 or extension)",
      "campaign|Campaign|@campaign",
      "consent|Permission to call confirmed|check",
      "notes|Notes|area",
    ],
  ],
  dnc: [
    "Suppression",
    "Suppressed numbers are blocked on outbound carrier calls and campaign calls.",
    ["Number", "Reason"],
    (x) => [esc(x.id), esc(x.name)],
    ["id|Number", "name|Reason"],
  ],
  rate: [
    "Rate",
    "Longest matching prefix wins. Prices are in USD per minute.",
    ["Prefix", "Destination", "Trunk", "USD / min", "Increment"],
    (x) => [
      esc(x.id),
      esc(x.name),
      esc(x.trunk),
      cash(x.price * 1e6),
      x.block + " s",
    ],
    [
      "id|Prefix (e.g. +1)",
      "name|Destination",
      "trunk|Outbound trunk|@trunk",
      "price|USD per minute|number",
      "block|Billing increment (seconds)|number|60",
    ],
  ],
};
const yn = (v) => tag(v ? "Yes" : "No", v ? "green" : "muted");
const pair = (x) => `<b>${esc(x.name)}</b><small>${esc(x.id)}</small>`;
const subnav = {
  forward: [["forward", "Number forwarding"], ["froute", "Routes"], ["fgroup", "Route groups"], ["ingress", "IP-to-IP"], ["fcd", "Forwarding CDR"]],
  ivr: [
    ["ivr", "IVR menus"],
    ["room", "Conferences"],
  ],
  campaign: [
    ["campaign", "Campaigns"],
    ["lead", "Contacts"],
    ["dnc", "Do not call"],
  ],
  billing: [
    ["rate", "Rate cards"],
    ["ledger", "Transactions"],
  ],
};
function tabs() {
  return subnav[page]
    ? `<div class="tabs">${subnav[page]
        .filter(([k]) => canTab(k))
        .map(([key, label]) =>
          btn(
            "tab:" + key,
            label,
            "",
            key === (tab || firstTab()) ? "selected" : "",
          ),
        )
        .join("")}</div>`
    : "";
}
function credits() {
  let w = workspace();
  return `<div class="balances card">${[
    ["Balance", w.balance],
    ["Credit limit", w.credit],
    ["Reserved", w.held],
    ["Available", w.balance + w.credit - w.held],
  ]
    .map(([a, b]) => `<div><small>${a}</small><h2>${cash(b)}</h2></div>`)
    .join(
      "",
    )}${can("billing.write") ? btn("adjust", "Adjust balance", "Coins") : ""}</div>`;
}
function listPage() {
  let k = tab || firstTab() || page;
  if (k === "ledger")
    return (
      head("Billing & rates") +
      credits() +
      tabs() +
      `<div class="card">${table(
        ["Time", "Reference", "Change", "Balance"],
        S.ledger.map((x) => [
          stamp(x.ts),
          esc(x.note),
          cash(x.amount),
          cash(x.balance),
        ]),
        "No transactions",
      )}</div>`
    );
  let [label, desc, cols, values] = configs[k];
  let tools = can(k + ".create")
    ? (k === "lead" ? btn("import", "Import CSV", "Upload") : "") +
      btn("add:" + k, "Add " + label.toLowerCase(), "Plus", "primary")
    : "";
  if (page === "did" && admin()) tools += btn("bulkDids","Bulk import","Upload");
  if (page === "forward" && tab === "fgroup" && admin()) tools += btn("assignRoutes","Assign to users","Users");
  if (page === "campaign" && can("dialer"))
    tools = btn("phone", "Open agent desk", "Headset") + tools;
  let items = S[k].filter(
    (x) =>
      matches(x) && (!scopeLead || k !== "lead" || x.campaign === scopeLead),
  );
  return (
    head(title(page), tools) +
    (page === "billing" && can("billing") ? credits() : "") +
    tabs() +
    `<p class="desc">${desc}</p>
 <section class="card">${bar(k === "extension" ? ["Available", "On call", "Offline", "Paused", "Do not disturb"] : [])}${k === "lead" && scopeLead ? btn("clearlead", esc(scopeLead), "X", "scope") : ""}
 ${table(
   [...cols, ""],
   items.slice(0, limit).map((x) => {
     let ops = "";
     if (k === "ivr" && can("ivr.write"))
       ops += mini("prompt:" + x.id, "Upload", "Upload greeting");
     if (can("manual") && ["extension", "ivr", "room", "queue"].includes(k))
       ops += mini("dial:" + x.id, "Phone", "Call");
     if (k === "campaign" && can("lead"))
       ops += btn("contacts:" + x.id, "Contacts", "", "link");
     if (k === "lead" && can("lead.write"))
       ops += btn("lead:" + x.id, "Review", "", "link");
     if (can(k + ".write"))
       ops += mini("edit:" + k + ":" + x.id, "Pencil", "Edit " + label);
     if (can(k + ".delete") && !can(k + ".write"))
       ops += mini(
         "remove:" + k + ":" + x.id,
         "Trash2",
         "Delete " + label,
         "danger",
       );
     let row = values(x);
     if (!x.enabled) row[0] += " " + tag("Disabled");
     return [...row, `<div class="ops">${ops}</div>`];
   }),
   S[k].length
     ? "No matching entries"
     : "No " + label.toLowerCase() + " entries yet",
 )}${more(items)}</section>`
  );
}
function interpreter() {
  return (
    head(
      "Live interpreter",
      tag(
        S.ai ? "Provider configured" : "Provider offline",
        S.ai ? "green" : "orange",
        true,
      ) + (admin() && !demo ? btn("interpreterSettings", "AI provider", "Languages") : ""),
    ) +
    `<div class="card explain"><span class="tile">${icon("Languages", 24)}</span><div><h2>Two-way speech translation</h2>
 <p>Choose a connected call, confirm both participants agree and select their languages. Each person hears the other person’s translated voice. Captions are temporary.</p><p>${demo ? "The preview simulates controls with sample calls. No audio leaves this page." : S.ai ? "Check that your provider supports both languages. Two streams are billed separately." : "Ask the administrator to configure the interpreter provider in System. No audio is sent until someone starts interpreting."}</p></div></div>
 <section class="card"><div class="cardhead"><h2>Connected calls</h2></div>${callTable(S.calls.filter((x) => x.state === "Connected"))}</section>`
  );
}
function settings() {
  return (
    head("System", btn("workspaces", "Workspaces", "Layers3") + (admin() ? btn("interpreterSettings","AI provider","Languages") : "")) +
    `<div class="balances card"><div><small>SIP / UDP</small><b>${esc(S.sip)}</b></div><div><small>Digest realm</small><b>${esc(S.realm)}</b></div><div><small>Paid calls</small>${yn(S.pstn)}</div><div><small>Interpreter configured</small>${yn(S.ai)}</div></div><div class="card"><div class="cardhead"><h2>Activity log</h2></div>${table(
      ["When", "Operator", "Action", "Record"],
      [
        ...S.audit,
        ...(S.agentlog || []).map((row) => ({
          ...row,
          event: [row.event, row.reason, row.campaign]
            .filter(Boolean)
            .join(" · "),
        })),
      ]
        .sort((a, b) => b.ts - a.ts)
        .map((x) => [
          stamp(x.ts),
          esc(x.actor || "System"),
          esc(x.event),
          esc(x.id),
        ]),
    )}</div>`
  );
}
function field(desc, x = {}) {
  let [name, label, type = "text", def = ""] = desc.split("|");
  let val = x[name] ?? def,
    existing = !!x.id;
  if (name === "password" && existing)
    label = "New password (blank keeps current)";
  let schedule = ["start", "end", "days", "zone"].includes(name);
  if (type === "check")
    return `<label class="check"><input type="checkbox" name="${name}" ${val ? "checked" : ""}>${esc(label)}</label>`;
  let input;
  if (type === "destination") return destinationField(name,label,val);
  if (type.startsWith("@") || type === "languages" || type.includes(",")) {
    let opts =
      type === "languages"
        ? langs
        : type.startsWith("@")
          ? S[type.slice(1)].map((v) => [v.id, v.name + " · " + v.id])
          : type.split(",");
    input =
      opts.length === 0
        ? `<input required placeholder="Create a ${type.slice(1)} first" name="${name}">`
        : select(name, opts, val);
  } else if (type === "area")
    input = `<textarea name="${name}" maxlength="500" rows="4">${esc(val)}</textarea>`;
  else
    input = `<input type="${type === "optional" ? "text" : type}" name="${name}" value="${esc(val)}" ${type === "number" ? 'step="any"' : ""} ${name === "id" && existing ? "readonly" : ""} ${type === "password" ? 'minlength="12" autocomplete="new-password"' : ""} ${type === "optional" || (type === "password" && existing) || type === "datetime-local" ? "" : "required"}>`;
  return `<label ${schedule ? 'class="schedule"' : ""}>${esc(label)}${input}</label>`;
}
function modal(label, body, key = "", form = "", save = "Save", extra = "") {
  currentModal = key;
  dialog.className =
    key.split(":")[0] === "member"
      ? "memberModal"
      : key.startsWith("forward:")
        ? "forwardModal"
        : "";
  dialog.innerHTML =
    `<div class="mhead row between"><h2 id="dialogtitle">${esc(label)}</h2>${mini("close", "X", "Close")}</div>` +
    (form
      ? `<form data-form="${form}"><div class="fields">${body}<div class="err" role="alert"></div></div><footer>${extra}<span class="grow"></span>${btn("close", "Cancel")}<button class="primary">${save}</button></footer></form>`
      : `<div class="fields">${body}</div>`);
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
  dialog.querySelector("input:not([readonly]):not([type=checkbox])")?.focus();
  scheduleVisibility();
}
function scheduleVisibility() {
  let ctrl = dialog.querySelector("select[name=when]");
  if (ctrl)
    $$(".schedule").forEach((row) => (row.hidden = ctrl.value !== "schedule"));
}
function edit(kind, id) {
  if (kind === "forward") return editForward(id);
  let [label, desc, , , fields] = configs[kind];
  let item = find(kind, id) || {};
  let x = { ...item };
  if (!id && kind === "lead" && scopeLead) x.campaign = scopeLead;
  let body =
    `<p>${desc}</p>` +
    fields.map((d) => field(d, x)).join("") +
    field("enabled|Enabled|check|1", x);
  if (kind === "campaign") body += workingHours(x, true);
  if (kind === "fgroup") body += "<p>Available route IDs: " + (S.froute || []).map(r=>esc(r.id)).join(", ") + "</p>";
  if (kind === "extension")
    body += `<p>Use a unique password of 12 or more printable ASCII characters. Use a separate email account in Users & access for the agent desk.</p>`;
  modal(
    (id ? "Edit " : "Add ") + label.toLowerCase(),
    body,
    [kind, id || ""].join(":"),
    "save",
    id ? "Save changes" : "Create",
    id && can(kind + ".delete")
      ? mini("remove:" + kind + ":" + id, "Trash2", "Delete", "danger")
      : "",
  );
}
function showControl(id) {
  let c = find("calls", id);
  if (!c) {
    notify("Call ended");
    return;
  }
  let connected = ["Connected", "On hold"].includes(c.state),
    can = windowAllowed("control") || c.mine || phone.id === id;
  let lang = (n) => find("extension", n)?.lang;
  let a = lang(c.src) || "en",
    b = lang(c.target) || "es";
  if (a === b) b = a === "en" ? "es" : "en";
  modal(
    "Call controls",
    `<div class="row between party">${person(c.src, c.direction)}${icon("ArrowRightLeft")}${person(c.target)}</div>
 <div class="row between">${tag(c.state, callColor(c.state), true)}<span class="timer" data-start="${c.start}">${dur(S.now - c.start)}</span></div>
 <p id="notice">${esc(c.notice)}</p><div class="row">${can && connected ? btn("control:hold", c.state === "On hold" ? "Resume" : "Hold", c.state === "On hold" ? "Play" : "Pause") + btn("transfer", "Transfer", "PhoneForwarded") : ""}${can ? btn("control:end", "End call", "PhoneOff", "danger") : ""}</div>
 ${connected && can && windowAllowed("interpret") ? `<hr><h3>${icon("Languages")} Live interpreter</h3>${c.interpreting.length ? `<div id="captions"></div>${btn("control:translate", "Stop interpreting", "CircleStop")}` : S.ai ? `<div class="duo"><label>Caller${select("from", langs, a)}</label><label>Recipient${select("to", langs, b)}</label></div><label class="check"><input type="checkbox" name="consent">Both participants consent to audio processing by the configured provider.</label>${btn("control:translate", "Start interpreting", "Languages", "primary")}` : "<p>Configure an interpreter provider under System to enable interpretation.</p>"}` : ""}`,
    "call:" + id,
  );
  updateControl();
}
function updateControl() {
  let c = find("calls", currentModal.split(":")[1]);
  if (!c) {
    dialog.close();
    return;
  }
  if ($("#notice")) $("#notice").textContent = c.notice;
  if ($("#captions"))
    $("#captions").innerHTML =
      `<p>${c.ready ? "Interpreting" : "Connecting…"}</p>` +
      c.interpreting
        .map(
          (v, i) =>
            `<div class="caption"><b>${langs[v]}</b> ${esc(c.captions?.[1 - i] || "…")}</div>`,
        )
        .join("");
}
function details(id) {
  let c = find("cdr", id);
  let audio = (name) =>
    demo
      ? "<p>Playback is available on your PBX.</p>"
      : `<audio controls src="/api/audio/${esc(name)}?t=${S.t}"></audio>`;
  modal(
    "Call details",
    `<div class="row between">${person(c.src, c.direction)}${icon("ArrowRightLeft")}${person(c.target)}</div><p>${stamp(c.start)} · ${dur(c.seconds)} · ${esc(c.direction)}</p>${tag(c.state, callColor(c.state))}<p>${esc(c.reason)} · ${cash(c.amount)}</p>${c.recording ? "<h3>Recording</h3>" + audio(c.recording) : ""}${c.mailbox ? "<h3>Voicemail</h3>" + audio(c.id + "-mail.wav") : ""}${btn("dial:" + c.src, "Call back", "Phone")}`,
  );
}
function review(id) {
  const x = { ...find("lead", id) };
  if (x.due) {
    let v = new Date(x.due);
    if (!isNaN(v))
      x.due = new Date(v.getTime() - v.getTimezoneOffset() * 60000)
        .toISOString()
        .slice(0, 16);
  }
  let blocked =
    !x.consent ||
    x.blocked ||
    ["Do not call", "Closed"].includes(x.status) ||
    !find("campaign", x.campaign)?.enabled ||
    !x.enabled;
  modal(
    x.name,
    `<b>${esc(format(x.number))}</b><p>${esc(find("campaign", x.campaign)?.notes)}</p>${blocked ? tag("Blocked or missing consent", "orange") : can("dialer") ? btn("diallead:" + id, "Open in agent desk", "Headset", "primary") : ""}${field("status|Outcome|New,Callback,Connected,No answer,Busy,Sale,Answering machine,Wrong number,Not interested,Do not call,Closed", x)}${field("due|Callback (local time)|datetime-local", x)}${field("notes|Notes|area", x)}`,
    "lead:" + id,
    "disposition",
    "Save outcome",
  );
}
function workspaces() {
  modal(
    "Workspaces",
    S.tenants
      .map(
        (w) =>
          `<div class="row between">${btn("workspace:" + w.id, esc(w.name) + (w.id === S.t ? " ✓" : ""), "Building2", "plain")}${admin() ? mini("tenant:" + w.id, "Pencil", "Edit workspace") : ""}</div>`,
      )
      .join("") +
      (admin() ? btn("tenant", "Add workspace", "Plus", "primary") : ""),
  );
}
function searchAll(q = "") {
  let targets = nav
    .flatMap((g) => g.slice(1))
    .filter((v) => visiblePage(v[0]))
    .map(([k, n, i]) => [n, "go:" + k, i]);
  let ext = (can("manual") ? S.extension : []).map((x) => [
    x.name + " · " + x.id,
    "dial:" + x.id,
    "Phone",
  ]);
  $("#results").innerHTML =
    [...targets, ...ext]
      .filter((x) => x[0].toLowerCase().includes(q.toLowerCase()))
      .slice(0, 12)
      .map(([n, a, i]) => btn(a, esc(n), i, "plain"))
      .join("") || "<p>No results</p>";
}

let bell, toneInterval;
function stopRinging() {
  clearInterval(toneInterval);
  toneInterval = null;
}
function startRinging() {
  stopRinging();
  const ping = () => {
    if (!bell || bell.state !== "running") return;
    for (const hz of [440, 480]) {
      const osc = bell.createOscillator(),
        gain = bell.createGain();
      osc.frequency.value = hz;
      gain.gain.value = 0.038;
      osc.connect(gain);
      gain.connect(bell.destination);
      osc.start();
      osc.stop(bell.currentTime + 0.8);
    }
  };
  ping();
  toneInterval = setInterval(ping, 3600);
}
let phone = { digits: "" },
  client,
  pc,
  stream,
  opened = false,
  picked = "",
  clockAt = Date.now();
function disconnect() {
  stopRinging();
  let old = client;
  client = null;
  old?.close();
  pc?.close();
  stream?.getTracks().forEach((tr) => tr.stop());
  stream = pc = null;
  phone = { digits: "" };
  opened = false;
  if (isDesk && S) resetDesk();
}
function updatePhone() {
  if (isDesk && S) renderDesk();
}
function dial(n = "", lead = "") {
  if (!can("phone")) return notify("Phone access is not assigned");
  const args = new URLSearchParams({ t: S.t });
  const contact = lead && find("lead", lead);
  if (contact) {
    args.set("campaign", contact.campaign);
    args.set("lead", lead);
  }
  if (n && !lead) args.set("number", n);
  if (isDesk) {
    phone.digits = n;
    updatePhone();
    return;
  }
  location.assign("agent.html?" + args);
}
function sendPhone(type, data = {}) {
  if (demo) return simulateDesk(type, data);
  if (client?.readyState === WebSocket.OPEN)
    client.send(JSON.stringify({ type, ...data }));
  else notify("Connect your browser phone first.");
}
async function register() {
  phone.ext =
    $("#lineSelect select")?.value ||
    (admin() ? S.extension.find((x) => x.enabled)?.id : S.me.line);
  if (!phone.ext) return notify("Select a line");
  if (demo) {
    phone.ready = true;
    joinDesk();
    updatePhone();
    return;
  }
  try {
    phone.connecting = true;
    updatePhone();
    if (window.AudioContext) {
      bell = bell || new AudioContext();
      bell.resume().catch(() => {});
    }
    if (!navigator.mediaDevices)
      throw new Error("Open on localhost or use HTTPS to allow a microphone");
    stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true },
      video: false,
    });
    pc = new RTCPeerConnection();
    pc.ontrack = (e) => {
      let audio = $("#remote");
      audio.srcObject = new MediaStream([e.track]);
      audio.play().catch(() => notify("Tap the dialpad to enable audio"));
    };
    pc.onconnectionstatechange = () => {
      if (pc?.connectionState === "connected") {
        phone.ready = true;
        phone.connecting = false;
        sendPhone("sync");
        updatePhone();
      }
      if (pc?.connectionState === "failed") {
        disconnect();
        notify("Media connection failed");
      }
    };
    pc.addTrack(stream.getAudioTracks()[0], stream);
    let ws = (client = new WebSocket(
      (location.protocol === "https:" ? "wss" : "ws") +
        "://" +
        location.host +
        "/api/phone?t=" +
        S.t +
        "&ext=" +
        phone.ext,
    ));
    ws.onclose = () => {
      if (client === ws) {
        disconnect();
        notify("Phone disconnected. Check the line and network.");
      }
    };
    ws.onopen = async () => {
      try {
        await pc.setLocalDescription(await pc.createOffer());
        if (pc.iceGatheringState !== "complete")
          await new Promise((done) => {
            let timer = setTimeout(done, 3000);
            pc.onicegatheringstatechange = () => {
              if (pc?.iceGatheringState === "complete") {
                clearTimeout(timer);
                done();
              }
            };
          });
        if (client === ws) sendPhone("offer", { sdp: pc.localDescription.sdp });
      } catch (e) {
        disconnect();
        notify(e.message);
      }
    };
    ws.onmessage = async (ev) => {
      let m = JSON.parse(ev.data);
      if (m.type === "answer") {
        await pc.setRemoteDescription({ type: "answer", sdp: m.sdp });
        return;
      }
      if (m.type === "desk") {
        deskMessage(m);
        return;
      }
      if (m.type === "error") {
        notify(m.message);
        return;
      }
      if (m.type === "incoming" || m.type === "outgoing") {
        if (m.type === "incoming") {
          phone.lead = "";
          dialog.close();
        }
        phone.incoming = m.type === "incoming";
        phone.digits = m.number;
        phone.id = m.id;
        opened = true;
        startRinging();
      }
      if (m.type === "connected") {
        stopRinging();
        phone.incoming = false;
        phone.connected = true;
        phone.id = m.id;
      }
      if (m.type === "ended") {
        stopRinging();
        notify(m.reason);
        Object.assign(phone, {
          digits: "",
          incoming: false,
          id: "",
          connected: false,
          caption: "",
          lead: "",
          muted: false,
        });
      }
      if (m.type === "muted") phone.muted = m.muted;
      if (m.type === "paused") phone.paused = m.paused;
      if (m.type === "caption") phone.caption = m.text.slice(-180);
      if (m.type === "digit") notify("Key " + m.number);
      updatePhone();
      if (m.type !== "caption") refresh(true);
    };
  } catch (e) {
    disconnect();
    notify(e.message);
  }
}
function exportCsv() {
  if (!demo) {
    location.href = "/api/export?t=" + S.t;
    return;
  }
  let blob = new Blob(
    [
      "Time,From,To,Seconds,Result\n" +
        S.cdr
          .map((c) =>
            [
              new Date(c.start * 1000).toISOString(),
              "'" + c.src,
              "'" + c.dest,
              c.seconds,
              c.state,
            ].join(","),
          )
          .join("\n"),
    ],
    { type: "text/csv" },
  );
  let a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "relay-sample.csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
async function mutate(action, data, success = "Saved") {
  await request(action, data);
  dialog.close();
  await refresh(true);
  notify(success);
}
document.addEventListener("click", async (e) => {
  let el = e.target.closest("[data-act]");
  if (!el) return;
  let [a, k, i] = el.dataset.act.split(":");
  try {
    if (await portalAction(a, k, i, el)) return;
    if (isDesk && (await deskAction(a, k, i))) return;
    switch (a) {
      case "go":
        scopeLead = "";
        go(k);
        break;
      case "tab":
        scopeLead = "";
        go(page, k);
        break;
      case "menu":
        $(".app").classList.toggle("open");
        break;
      case "preview":
        modal(
          "Console preview",
          "<p>This workspace uses sample records stored in this tab. Calls, payments, credentials and interpretation are simulated. Use fictional data only.</p>" +
            btn("reset", "Reset preview", "RefreshCw"),
        );
        break;
      case "reset":
        testData?.reset();
        location.reload();
        break;
      case "close":
        dialog.close();
        break;
      case "more":
        limit += 50;
        render();
        break;
      case "export":
        exportCsv();
        break;
      case "chart":
        chartKind = chartKind === k ? "all" : k;
        render();
        break;
      case "logout":
        await request("logout", {});
        login();
        break;
      case "global":
        modal(
          "Find a page or extension",
          '<input id="quick" type="search" placeholder="Search pages and extensions"><div id="results"></div>',
        );
        searchAll();
        break;
      case "workspaces":
        workspaces();
        break;
      case "tenant": {
        let x = S.tenants.find((w) => w.id === k);
        modal(
          k ? "Edit workspace" : "New workspace",
          field("id|Workspace ID", x) +
            field("name|Display name", x) +
            field("credit|Credit limit (USD)|number|0", {
              credit: x ? x.credit / 1e6 : 0,
            }),
          "tenant",
          "tenant",
        );
        break;
      }
      case "workspace":
        if (phone.id) throw Error("End your call before switching");
        disconnect();
        picked = "";
        tenant = k;
        dialog.close();
        scopeLead = "";
        page = "home";
        history.replaceState(null, "", "?t=" + encodeURIComponent(k) + "#home");
        tab = "";
        await refresh(true);
        break;
      case "adjust":
        modal(
          "Adjust balance",
          "<p>Positive amounts add funds. A negative amount creates a debit. Changes are written to the ledger.</p>" +
            field("amount|Amount (USD)|number") +
            field("note|Reference"),
          "adjust",
          "adjust",
          "Post entry",
        );
        break;
      case "contacts":
        scopeLead = k;
        go("campaign", "lead");
        break;
      case "clearlead":
        scopeLead = "";
        render();
        break;
      case "add":
      case "edit":
        edit(k, i);
        break;
      case "remove":
        modal(
          "Delete " + configs[k][0].toLowerCase() + "?",
          `<p>Delete ${esc(i)} and its configuration? Check any routes that use it first.</p>`,
          k + ":" + i,
          "delete",
          "Delete",
        );
        break;
      case "lead":
        review(k);
        break;
      case "prompt":
        modal(
          "Upload greeting",
          '<p>Use a mono or stereo 16-bit PCM WAV of up to 60 seconds.</p><input name="file" type="file" required accept="audio/wav,.wav">',
          "prompt:" + k,
          "prompt",
          "Upload",
        );
        break;
      case "import":
        modal(
          "Import contacts",
          field("campaign|Campaign|@campaign", { campaign: scopeLead }) +
            '<p>Upload up to 1,000 rows. Use the header <b>name,number,consent</b> and a simple comma-separated file without embedded commas. Use <b>yes</b> for verified permission.</p><input type="file" name="file" accept=".csv" required>',
          "import",
          "import",
          "Import",
        );
        break;
      case "details":
        details(k);
        break;
      case "call":
        showControl(k);
        break;
      case "transfer":
        modal(
          "Transfer caller",
          "<p>The original caller will be connected to this extension.</p>" +
            field("target|Destination extension"),
          "transfer:" + currentModal.split(":")[1],
          "transfer",
          "Transfer",
        );
        break;
      case "control": {
        let id = currentModal.split(":")[1],
          data = { id, control: k };
        if (k === "translate" && dialog.querySelector("select"))
          Object.assign(data, {
            from: dialog.querySelector("[name=from]").value,
            to: dialog.querySelector("[name=to]").value,
            consent: dialog.querySelector("[name=consent]").checked,
          });
        await request("control", data);
        dialog.close();
        if (k === "end" && demo && phone.id === id) simulateDesk("end");
        await refresh(true);
        if (k !== "end") showControl(id);
        break;
      }
      case "diallead":
        if (phone.id) throw Error("Finish the active call first");
        dial(find("lead", k).number, k);
        break;
      case "dial":
        dial(k);
        break;
      case "phone":
        dial();
        break;
      case "hidephone":
        opened = false;
        updatePhone();
        break;
      case "register":
        await register();
        break;
      case "unregister":
        if (phone.id) throw Error("End your call before disconnecting");
        disconnect();
        break;
      case "key":
        if (phone.id) sendPhone("digit", { digit: k });
        else {
          phone.digits += k;
          updatePhone();
        }
        break;
      case "erase":
        phone.digits = phone.digits.slice(0, -1);
        if (!phone.digits) phone.lead = "";
        updatePhone();
        break;
      case "place":
        if (phone.lead && find("lead", phone.lead)?.number !== phone.digits)
          throw Error("Return to the campaign and select a contact");
        if (!/^\+?\d{2,16}$/.test(phone.digits))
          throw Error("Enter an extension or a +E.164 number");
        sendPhone("call", { number: phone.digits, lead: phone.lead || "" });
        break;
      case "accept":
        $("#remote")
          .play()
          .catch(() => {});
        sendPhone("accept");
        break;
      case "endphone":
        sendPhone("end");
        break;
      case "mute":
        sendPhone("mute");
        break;
      case "pausephone":
        sendPhone("pause");
        break;
    }
  } catch (err) {
    notify(err.message);
  }
});
document.addEventListener("change", (e) => {
  let { name, value } = e.target;
  if (name === "period") {
    period = Number(value);
    render();
  }
  if (name === "filter") {
    filter = value;
    render();
  }
  if (name === "line") picked = value;
  if (name === "when") scheduleVisibility();
});
document.addEventListener("input", (e) => {
  let { id, value } = e.target;
  if (id === "quick") searchAll(value);
  if (id === "digits") {
    phone.digits = value;
  }
  if (id === "search") {
    let pos = e.target.selectionStart;
    search = value;
    limit = 50;
    render();
    $("#search").focus();
    $("#search").setSelectionRange(pos, pos);
  }
});
document.addEventListener("submit", async (e) => {
  e.preventDefault();
  let f = e.target,
    kind = f.dataset.form,
    d = Object.fromEntries(new FormData(f)),
    [k, id] = currentModal.split(":");
  f.querySelectorAll("input[type=checkbox]").forEach(
    (c) => (d[c.name] = c.checked),
  );
  let submit = e.submitter || f.querySelector("button.primary");
  submit.disabled = true;
  try {
    if (kind === "login") {
      if (!(await signIn(d))) return;
      tenant = d.user === "admin" ? "main" : d.tenant || "";
      await refresh(true);
      return;
    }
    if (kind === "password") {
      if (d.password !== d.confirm) throw Error("Passwords do not match");
      await request("password", d);
      login();
      notify("Password changed. Sign in again.");
      return;
    }
    if (kind === "member") {
      await saveUser(f);
      return;
    }
    if (kind === "outcome") {
      submitDisposition(f);
      return;
    }
    if (kind === "bulk_forward") {
      d.ids = new FormData(f).getAll("ids");
      d.when = "always";
    }
    if (kind === "bulk_did") d.ids = d.ids.trim().split(/[\s,]+/).filter(Boolean);
    if (kind === "assign_routes") {
      const values = new FormData(f);
      d = {users:values.getAll("users"), routes:values.getAll("routes"), route_groups:values.getAll("route_groups")};
    }
    if (kind === "save") {
      if (k === "campaign" || k === "forward") serializeSchedule(f, d, k);
      if (k === "lead" && id)
        Object.assign(d, {
          status: find(k, id).status,
          due: find(k, id).due,
          owner: find(k, id).owner || "",
        });
      Object.assign(d, { kind: k, edit: !!id, ...(id ? { id } : {}) });
    }
    if (kind === "delete") d = { kind: k, id };
    if (kind === "transfer") {
      d.id = id;
      d.control = "transfer";
      kind = "control";
    }
    if (kind === "disposition") {
      d.id = id;
      if (d.due) d.due = new Date(d.due).toISOString();
    }
    if (kind === "prompt") {
      kind = "prompt?id=" + id;
      d = d.file;
    }
    if (kind === "import") {
      let lines = (await d.file.text()).trim().split(/\r?\n/);
      if (lines.shift().trim().toLowerCase() !== "name,number,consent")
        throw Error("Expected name,number,consent");
      d.rows = lines.map((line) => {
        let values = line.split(",").map((v) => v.trim());
        if (values.length !== 3) throw Error("Each row needs 3 columns");
        return {
          name: values[0],
          number: values[1],
          consent: values[2].toLowerCase() === "yes",
        };
      });
      delete d.file;
    }
    await mutate(kind, d, kind === "delete" ? "Deleted" : "Saved");
  } catch (err) {
    f.querySelector(".err").textContent = err.message;
  } finally {
    submit.disabled = false;
  }
});
document.addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key === "k" && S) {
    e.preventDefault();
    $("[data-act=global]")?.click();
  }
  if (e.key === "Escape" && !dialog.open) {
    opened = false;
    updatePhone();
    $(".app")?.classList.remove("open");
  }
  if (e.key === "Enter" && e.target.id === "digits")
    $("[data-act=place]")?.click();
});
setInterval(() => {
  if (!S) return;
  $$("[data-start]").forEach(
    (d) =>
      (d.textContent = dur(
        Math.max(
          0,
          (demo
            ? S.now + Math.floor((Date.now() - clockAt) / 1000)
            : Math.floor(Date.now() / 1000)) - Number(d.dataset.start),
        ),
      )),
  );
}, 1000);
refresh(true);
if (!demo)
  setInterval(() => {
    if (S && (!document.hidden || phone.id)) refresh();
  }, 3000);
