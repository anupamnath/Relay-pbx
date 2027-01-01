"use strict";
const query = new URLSearchParams(location.search);
const resultLabels = {
  SALE: "Sale",
  CONTACT: "Connected",
  CALLBK: "Callback",
  NA: "No answer",
  B: "Busy",
  A: "Answering machine",
  DEC: "Not interested",
  DC: "Wrong number",
  DNC: "Do not call",
  COMP: "Closed",
};
const activeMode = {
  preview: "Preview",
  manual: "Manual",
  progressive: "Progressive",
  inbound: "Inbound only",
};
const pausedDesk = () => ({
  phase: "Offline",
  groups: [],
  reason: "",
  campaign: "",
  lead: null,
  completed: 0,
  auto: false,
  until: 0,
});
let desk = pausedDesk(),
  connectingDesk = false,
  selectedCampaign = "",
  chosenGroups = [],
  selectedLead = query.get("lead") || "",
  resultNotes = "",
  activeCallId = "",
  lastDeskRender = "",
  demoClock = 0;
function deskShell() {
  if (!can("phone")) {
    root.innerHTML = `<main class="auth"><div id="body" class="card login"><h1>Phone access required</h1><p>Your administrator can assign WebRTC and a line in Users & access.</p>${btn("console", "Return to workspace", "ArrowLeft")}</div></main>`;
    return;
  }
  phone.digits = query.get("number") || "";
  picked =
    S.me.line ||
    S.extension.find((x) => x.enabled && x.status === "Available")?.id ||
    S.extension.find((x) => x.enabled)?.id ||
    "";
  const list = S.campaign.filter((x) => x.enabled && can("dialer"));
  selectedCampaign =
    list.find((x) => x.id === query.get("campaign"))?.id || list[0]?.id || "";
  chosenGroups = (S.groups?.[picked] || []).map((g) => g.id);
  root.innerHTML = `<header class="deskHeader"><div class="brand"><img src="brand.svg" width="34" alt="">Relay <small>PBX</small><span>Agent desk</span></div><div class="row">${demo ? tag("Simulation", "muted") : tag(workspace().name, "muted")}${btn("console", "Workspace", "ArrowLeft", "returnBtn")}${!demo ? mini("logout", "LogOut", "Sign out") : ""}</div></header><main id="body" class="deskBody"></main>`;
}
function resetDesk() {
  clearTimeout(demoClock);
  desk = pausedDesk();
  connectingDesk = false;
  resultNotes = "";
  lastDeskRender = "";
  activeCallId = "";
  renderDesk();
}
function joinDesk() {
  sendPhone("join", { campaign: selectedCampaign, groups: chosenGroups });
}
function deskMessage(m) {
  if (connectingDesk) {
    connectingDesk = false;
    if (!["Disposition", "Wrap-up"].includes(m.phase)) {
      joinDesk();
      return;
    }
  }
  desk = m;
  selectedCampaign = m.campaign || "";
  chosenGroups = m.groups;
  if (desk.phase === "Disposition" && activeCallId !== desk.lead.id) {
    resultNotes = desk.lead.notes || "";
    activeCallId = desk.lead.id;
  }
  if (desk.phase === "Wrap-up") {
    activeCallId = "";
    resultNotes = "";
    dialog.close();
  }
  renderDesk();
}
function deskStep(iconName, label, text) {
  return `<div class="step"><div>${icon(iconName, 18)}</div><section><b>${esc(label)}</b><p>${esc(text)}</p></section></div>`;
}
function renderDesk() {
  if (!S || !can("phone") || !$("#body")) return;
  const { lead, phase, reason, auto } = desk,
    ready = ["Ready", "Waiting"].includes(phase),
    line = phone.ext || picked,
    live = !!phone.id,
    c = selectedCampaign && find("campaign", selectedCampaign),
    mode = c?.mode || "preview",
    connected = phone.ready,
    locked = live || !!lead || phase === "Wrap-up" || phone.connecting,
    call = find("calls", phone.id);
  const stateKey = JSON.stringify([
    phone,
    desk,
    selectedCampaign,
    chosenGroups,
    picked,
    call?.state,
    call?.interpreting,
    S.campaign,
    S.groups,
    S.me.id,
    S.extension.map((x) => [x.id, x.enabled]),
  ]);
  if (stateKey === lastDeskRender) return;
  lastDeskRender = stateKey;
  let form = $('[data-form="outcome"]'),
    notes = form?.querySelector("textarea")?.value || resultNotes,
    code = form?.querySelector("select")?.value || "CONTACT",
    due = form?.querySelector('[name="due"]')?.value || "",
    personal = form?.querySelector('[name="personal"]')?.checked ?? true;
  let inputFocus = document.activeElement?.name;
  let blocked = locked || ready;
  let quick = connected
    ? ready || live
      ? btn(
          "pauseAgent",
          reason && live ? "Pause set" : "Pause",
          "Pause",
          "",
          reason && live ? "disabled" : "",
        )
      : btn(
          "available",
          mode === "progressive" && c ? "Start progressive" : "Go ready",
          "Play",
          "primary",
          locked ? "disabled" : "",
        )
    : btn(
        "register",
        phone.connecting
          ? "Connecting…"
          : demo
            ? "Connect demo"
            : "Connect phone",
        "Headset",
        "primary",
        phone.connecting || !line ? "disabled" : "",
      );
  const numbers = "1 2 3 4 5 6 7 8 9 * 0 #".split(" "),
    letters = [
      "",
      "ABC",
      "DEF",
      "GHI",
      "JKL",
      "MNO",
      "PQRS",
      "TUV",
      "WXYZ",
      "",
      "+",
      "",
    ];
  const lineOptions = S.extension
    .filter((x) => x.enabled && (!S.me.line || x.id === S.me.line))
    .map((x) => [x.id, x.id + " · " + x.name]);
  const inGroups = S.groups[line] || [];
  const campaigns = [
    ["", "Direct calls"],
    ...S.campaign
      .filter((x) => can("dialer") && x.enabled)
      .map((x) => [x.id, x.name]),
  ];
  const canCall = connected && ready && !auto && can("manual");
  const outcome = phase === "Disposition";
  const until =
    desk.until && ["Preview", "Wrap-up"].includes(phase)
      ? `<span class="timer" data-until="${desk.until}">${dur(Math.max(0, Math.ceil(desk.until - Date.now() / 1000)))}</span>`
      : "";
  let primary = `<div class="dialnumber"><input id="digits" aria-label="Phone number" type="tel" placeholder="Number or extension" value="${esc(phone.digits)}" ${live ? "readonly" : ""}>${!live ? mini("erase", "Delete", "Backspace", "plain") : ""}</div>
 <div class="pad">${numbers.map((n, i) => btn("key:" + n, `${n}<small>${letters[i]}</small>`)).join("")}</div>`;
  let callButtons = live
    ? `<div class="row controls">${phone.incoming ? btn("accept", "Answer", "Phone", "primary") : mini("mute", phone.muted ? "MicOff" : "Mic", phone.muted ? "Unmute" : "Mute", phone.muted ? "orange" : "")}${phone.connected ? mini("call:" + phone.id, "SlidersHorizontal", "Hold, transfer and interpreter") : ""}${btn("endphone", phone.incoming ? "Decline" : "End", "PhoneOff", "danger")}</div>`
    : btn("place", "Call", "Phone", "primary wide", canCall ? "" : "disabled");
  let contact = lead
    ? `<div class="contactHero"><span class="avatar">${esc(lead.name[0].toUpperCase())}</span><div><h2>${esc(lead.name)}</h2><p>${esc(format(lead.number))}</p></div>${tag(lead.consent ? "Consented" : "Restricted", lead.consent ? "green" : "orange")}</div>${lead.notes && !outcome ? `<p class="lastNotes">${esc(lead.notes)}</p>` : ""}`
    : live
      ? `<div class="contactHero"><span class="avatar">${icon("Phone")}</span><div><h2>${esc(nameOf(phone.digits))}</h2><p>${esc(call?.state || phase)}</p></div></div>`
      : `<div class="deskWelcome"><div class="waveDesk">${[8, 17, 30, 14, 45, 65, 29, 51, 22, 34, 56, 18, 40, 19, 9].map((v, i) => `<i style="height:${v}px;opacity:${1 - Math.abs(i - 7) * 0.09}"></i>`).join("")}</div><h2>${!connected ? "Start your session" : phase === "Wrap-up" ? "Outcome saved" : ready ? (phase === "Waiting" ? "Waiting for an eligible contact" : "Ready for calls") : "Your line is paused"}</h2><p>${!line ? "Create an extension and assign a phone first." : !connected ? (demo ? "Connect the demo to walk through a call without a microphone." : "Connect your microphone to join the selected campaign.") : phase === "Wrap-up" ? "Your next contact will be available after wrap-up." : !ready ? "Go ready to accept calls from your selected groups." : c && mode !== "inbound" ? (auto ? "The next eligible contact will dial automatically." : "Request the next contact when you’re ready.") : "Waiting for an incoming call."}</p></div>`;
  let action = "";
  if (phase === "Preview")
    action =
      btn("skip", "Skip", "ArrowUpRight") +
      btn("placeLead", "Call contact", "Phone", "primary");
  else if (ready && !live && c && mode !== "inbound" && !auto)
    action = btn(
      "nextLead",
      selectedLead
        ? "Open selected contact"
        : mode === "manual"
          ? "Dial next"
          : "Next contact",
      "ArrowUpRight",
      "primary",
    );
  const disposition = outcome
    ? `<form data-form="outcome" class="outcome"><label>Disposition${select("code", resultLabels, code)}</label><div id="callback" ${code === "CALLBK" ? "" : "hidden"}><label>Callback in your local time<input type="datetime-local" name="due" value="${esc(due)}"></label>${checkbox("personal", "1", "Assign callback to me only", personal)}</div><label>Notes<textarea name="notes" maxlength="500" rows="3" placeholder="Add a short call summary">${esc(notes)}</textarea></label><div class="err" role="alert"></div><button class="primary">Save disposition</button></form>`
    : "";
  $("#body").innerHTML =
    `<div class="deskTop"><div><small>${esc(workspace().name)} &nbsp; / &nbsp; WebRTC</small><h1>${esc(S.me.name)}</h1></div><div class="row">${tag(phone.connecting ? "Connecting" : phase, ready || live ? "green" : connected ? "orange" : "muted", true)}${quick}${connected && !live ? mini("unregister", "HeadphoneOff", "Disconnect phone") : ""}</div></div>
 <div class="deskGrid">
 <section class="card keypad"><div class="row between"><h2>Phone</h2>${tag(line ? "Ext. " + line : "No line", "muted")}</div>${primary}${callButtons}${live ? `<p>${phone.incoming ? "Incoming call" : phone.connected ? "Connected" : "Dialing"} ${call ? `<span data-start="${call.start}">${dur(Math.max(0, S.now - call.start))}</span>` : ""}</p>` : `<p>${can("manual") ? "Use + and the country code for external calls." : "Manual dialing is not assigned."}</p>`}</section>
 <section class="card contactPane"><div class="row between"><h2>${outcome ? "Call outcome" : "Contact"}</h2>${until || tag(c ? activeMode[mode] : "Direct", "muted")}</div>
 ${contact}${disposition}${action ? `<div class="row nextRow">${action}</div>` : ""}
 ${phone.caption ? `<div class="caption">${esc(phone.caption)}</div>` : ""}
 ${phone.connected ? btn("call:" + phone.id, can("interpret") ? "Call controls & interpreter" : "Call controls", "SlidersHorizontal", "wide") : ""}
 ${c ? `<div class="scriptBox"><h3>${icon("BookOpenText")} Agent script</h3><p>${esc(c.notes || "No script assigned.")}</p></div>` : ""}
 </section>
 <section class="deskSide"><div class="card"><h2>Session</h2>
 <label id="lineSelect">Extension${select("line", lineOptions, line)}</label>
 <label>Campaign${select("campaignChoice", campaigns, selectedCampaign)}</label>
 <div class="groups"><b>Inbound groups</b>${inGroups.map((g) => checkbox("groupChoice", g.id, g.name, chosenGroups.includes(g.id), blocked)).join("") || "<p>No assigned groups</p>"}</div>
 <div class="row between tally"><span>Dispositions</span><b>${desk.completed}</b></div>
 </div>
 ${demo ? `<div class="noteBox">${icon("Info", 20)}<p>Preview only. Calls, browser audio and outcomes are simulated.</p></div>` : `<div class="noteBox">${icon("Info", 20)}<p>${esc(reason || "Pause before changing campaign or groups.")}</p></div>`}
 </section></div>`;
  $("#lineSelect select").disabled = connected || phone.connecting || !admin();
  $('[name="campaignChoice"]').disabled = blocked || !can("dialer");
  if (inputFocus === "notes") $('[name="notes"]')?.focus();
}
document.addEventListener("change", (e) => {
  const { name, value } = e.target;
  if (name === "line") {
    picked = value;
    chosenGroups = (S.groups[picked] || []).map((g) => g.id);
    renderDesk();
  }
  if (name === "code" && $("#callback"))
    $("#callback").hidden = value !== "CALLBK";
  if (["campaignChoice", "groupChoice"].includes(name)) {
    selectedCampaign = $('[name="campaignChoice"]').value;
    selectedLead = "";
    chosenGroups = $$('[name="groupChoice"]:checked').map((x) => x.value);
    if (phone.ready) joinDesk();
    else renderDesk();
  }
});
setInterval(() => {
  $$("[data-until]").forEach(
    (e) =>
      (e.textContent = dur(
        Math.max(0, Math.ceil(e.dataset.until - Date.now() / 1000)),
      )),
  );
}, 500);
async function deskAction(a, k) {
  switch (a) {
    case "console":
      if (phone.id) throw Error("End your call before leaving the agent desk.");
      location.assign("index.html?t=" + encodeURIComponent(S.t));
      break;
    case "register":
      connectingDesk = !demo;
      await register();
      break;
    case "available":
      sendPhone("ready", {
        auto: find("campaign", selectedCampaign)?.mode === "progressive",
      });
      break;
    case "pauseAgent":
      modal(
        "Pause agent",
        `<p>${phone.id ? "Pause after this call." : "Choose a pause reason."}</p><div class="chips">${Object.entries(
          {
            BREAK: "Break",
            LUNCH: "Lunch",
            TRAIN: "Training",
            ADMIN: "Admin",
            OTHER: "Other",
          },
        )
          .map(([v, n]) => btn("pauseReason:" + v, n))
          .join("")}</div>`,
      );
      break;
    case "pauseReason":
      dialog.close();
      sendPhone("pause", { reason: k });
      break;
    case "nextLead":
      sendPhone("next", { id: selectedLead });
      selectedLead = "";
      break;
    case "placeLead":
      sendPhone("call");
      break;
    case "skip":
      sendPhone("skip");
      break;
    default:
      return false;
  }
  return true;
}
function submitDisposition(f) {
  const d = Object.fromEntries(new FormData(f));
  if (d.code === "CALLBK") {
    if (!d.due || new Date(d.due).getTime() <= Date.now())
      throw Error("Choose a future callback time.");
    d.due = new Date(d.due).toISOString();
  } else d.due = "";
  sendPhone("dispose", { ...d, personal: !!d.personal, id: desk.lead.id });
}
window.addEventListener("beforeunload", (e) => {
  if (phone.id) {
    e.preventDefault();
    e.returnValue = "";
  }
});

function simulateDesk(type, data = {}) {
  let change = (extra) => deskMessage({ ...desk, ...extra });
  if (type === "join")
    change({
      phase: "Paused",
      reason: "LOGIN",
      campaign: data.campaign,
      groups: data.groups,
      auto: false,
    });
  if (type === "ready") {
    change({ phase: "Ready", auto: data.auto, reason: "" });
    if (data.auto) simulateDesk("next");
  }
  if (type === "pause")
    change({
      phase: phone.id ? desk.phase : "Paused",
      reason: data.reason,
      auto: false,
      lead: phone.id ? desk.lead : null,
    });
  if (type === "next") {
    let rows = testData
      .eligible(S.t, desk.campaign)
      .filter((x) => !data.id || data.id === x.id);
    let item = rows.find((x) => x.id !== desk.skipped) || rows[0];
    if (!item)
      return change({ phase: "Waiting", reason: "No eligible contacts" });
    change({
      phase: "Preview",
      lead: item,
      until: Math.floor(Date.now() / 1000) + 120,
    });
    if (
      ["progressive", "manual"].includes(find("campaign", desk.campaign)?.mode)
    )
      simulateDesk("call");
  }
  if (type === "skip")
    change({ phase: "Ready", skipped: desk.lead.id, lead: null });
  if (type === "call") {
    if (
      !phone.ready ||
      phone.id ||
      !["Ready", "Preview", "Waiting"].includes(desk.phase)
    )
      return;
    let n = desk.lead ? desk.lead.number : data.number;
    if (n.startsWith("+") && !can("external"))
      return notify("External numbers are not assigned");
    let c = testData.place(S, phone.ext, n);
    Object.assign(phone, { digits: n, id: c.id, connected: true });
    change({ phase: "On call", reason: "" });
  }
  if (type === "mute") {
    phone.muted = !phone.muted;
    renderDesk();
  }
  if (type === "digit") notify("Key " + data.digit);
  if (type === "end") {
    testData.stop(S, phone.id);
    Object.assign(phone, {
      id: "",
      connected: false,
      digits: "",
      muted: false,
    });
    change({
      phase: desk.lead ? "Disposition" : desk.reason ? "Paused" : "Ready",
    });
  }
  if (type === "dispose") {
    testData.outcome(S.t, desk.lead.id, {
      status: resultLabels[data.code],
      notes: data.notes,
      due: data.due,
    });
    change({
      phase: "Wrap-up",
      lead: null,
      completed: desk.completed + 1,
      until: Math.floor(Date.now() / 1000) + 2,
    });
    demoClock = setTimeout(() => {
      change({ phase: desk.reason ? "Paused" : "Ready" });
      if (desk.auto) simulateDesk("next");
    }, 2000);
  }
}
