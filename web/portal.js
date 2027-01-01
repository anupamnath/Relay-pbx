"use strict";
const isDesk = document.body.classList.contains("deskPage");
const can = (k) => S?.user === "admin" || S?.me?.grants.includes(k);
const windowAllowed = can;
const canTab = (k) => k === "fcd" ? can("forward") && can("history") : ["froute","fgroup","ingress"].includes(k) ? admin() : can(k === "ledger" ? "billing" : k);
const firstTab = () => subnav[page]?.find(([k]) => canTab(k))?.[0];
const visiblePage = (k) =>
  Object.prototype.hasOwnProperty.call(
    {
      portal: 1,
      home: 1,
      calls: 1,
      mail: 1,
      agent: 1,
      campaign: 1,
      ai: 1,
      settings: 1,
      billing: 1,
      ivr: 1,
    },
    k,
  )
    ? {
        portal: !admin(),
        home: can("overview"),
        calls: can("live"),
        mail: can("history") && can("recordings"),
        agent: can("phone"),
        campaign: can("campaign") || can("lead") || can("dnc"),
        ai: can("interpret"),
        settings: can("audit"),
        billing: can("rate") || can("billing"),
        ivr: can("ivr") || can("room"),
      }[k] === true
    : [
        "users",
        "extension",
        "trunk",
        "did",
        "forward",
        "queue",
        "history",
      ].includes(k) && can(k);
const landing = () => (admin() ? "home" : "portal");
const modules = {
  extension: "Extensions",
  trunk: "SIP trunks",
  did: "Phone numbers",
  forward: "Forwarding",
  ivr: "IVR menus",
  room: "Conferences",
  queue: "Queues",
  campaign: "Campaigns",
  lead: "Contacts",
  dnc: "Do not call",
  rate: "Rate cards",
  billing: "Balance & ledger",
  users: "Users & access",
};
const unique = {
  phone: "WebRTC phone",
  manual: "Manual calls",
  dialer: "Campaign dialing",
  external: "External numbers",
  interpret: "Interpreter",
  overview: "Overview",
  live: "Live calls",
  history: "Call history",
  recordings: "Audio & voicemail",
  export: "Export calls",
  allcalls: "All calls in workspace",
  control: "Control all calls",
  audit: "System & audit",
};
const presets = {
  Agent: "phone manual dialer history live interpret",
  Forwarding: "forward forward.create forward.write",
  Supervisor:
    "phone manual dialer interpret history live allcalls control campaign lead queue lead.create lead.write campaign.create campaign.write dnc extension",
  Billing: "billing rate history allcalls export",
  "Read only": "extension campaign queue live history",
  Custom: "",
};
let signTicket = "";
async function signIn(d) {
  if (d.code) d.ticket = signTicket;
  let v = await request("login", d);
  if (!v?.ticket) {
    signTicket = "";
    return true;
  }
  signTicket = v.ticket;
  $(".login").innerHTML =
    `<div class="brand"><img src="brand.svg" width="40" alt="">Relay <small>PBX</small></div><h1>Check your email</h1><p>Enter the six-digit code within five minutes.</p><label>Sign-in code<input name="code" inputmode="numeric" pattern="[0-9]{6}" maxlength="6" required autocomplete="one-time-code"></label><button class="primary">Verify & sign in</button>${btn("restart", "Back to sign in", "ArrowLeft", "plain")}<div class="err" role="alert"></div>`;
  $('[name="code"]').focus();
  return false;
}
function personalPanel() {
  return (
    head(
      "My workspace",
      demo ? "" : btn("myPass", "Change password", "KeyRound"),
      S.me.name + " · " + S.user,
    ) +
    `<section class="quicklinks">${
      nav
        .flatMap((g) => g.slice(1))
        .filter(([k]) => k !== "portal" && visiblePage(k))
        .map(([k, name, ic]) =>
          btn("go:" + k, esc(name) + icon("ArrowUpRight"), ic, "card"),
        )
        .join("") || "<p>No modules assigned. Contact your administrator.</p>"
    }</section>`
  );
}
function agentRoster() {
  return !S.agents?.length
    ? ""
    : `<section class="card roster"><div class="cardhead"><h2>Agent sessions</h2></div>${table(
        ["Line", "Campaign", "State", "Reason"],
        S.agents.map((v) => [
          esc(v.line),
          esc(v.campaign || "Direct"),
          tag(v.phase, v.phase === "Ready" ? "green" : "muted"),
          esc(v.reason || "—"),
        ]),
      )}</section>`;
}
function usersPanel() {
  const list = S.members || [],
    write = can("users.write");
  const rows = list.filter(matches);
  return (
    head(
      "Users & access",
      (admin() ? `<a href="${demo?"/customer.html":"/forwarding"}?t=${encodeURIComponent(S.t)}">Customer accounts</a> ` : "") + (write ? btn("newuser", "Add user", "UserPlus", "primary") : ""),
      "Manage sign-in, permissions and assigned phone numbers for each person.",
    ) +
    `<div class="accessStats card">${[
      ["Users", list.length, "Users"],
      ["Active", list.filter((x) => x.enabled).length, "UserRoundCheck"],
      ["Email codes", list.filter((x) => x.otp).length, "KeyRound"],
    ]
      .map(
        ([n, v, i]) =>
          `<div>${icon(i, 20)}<div><small>${n}</small><b>${v}</b></div></div>`,
      )
      .join(
        "",
      )}${btn("emailinfo", `<span><small>Email delivery</small>${S.smtp ? "SMTP configured" : "Set up SMTP"}</span>${icon("ChevronRight")}`, "Send", "plain")}</div>
  <section class="card userTable">${bar()}${table(
    ["User", "Access", "Assigned numbers", "Sign-in", "Status", ""],
    rows.slice(0, limit).map((x) => {
      const grants = x.grants.filter((k) => !k.includes("."));
      return [
        `<div class="identity"><span class="avatar">${esc(x.name.slice(0, 1))}</span><div><b>${esc(x.name)}</b><small>${esc(x.id)}</small></div></div>`,
        `<div class="row grantTags">${grants
          .slice(0, 1)
          .map((k) => tag(modules[k] || unique[k] || k))
          .join(
            "",
          )}${grants.length > 1 ? tag("+" + (grants.length - 1)) : ""}</div>`,
        x.numbers.includes("*")
          ? "All"
          : x.numbers.slice(0, 2).map(esc).join("<br>") +
              (x.numbers.length > 2 ? " +" + (x.numbers.length - 2) : "") ||
            "—",
        x.otp
          ? tag(x.verified ? "Email verified" : "Email code", "green")
          : "Password",
        tag(
          x.enabled ? "Active" : "Disabled",
          x.enabled ? "green" : "muted",
          true,
        ),
        `<div class="ops">${demo && x.enabled && admin() ? mini("viewas:" + x.id, "Eye", "Preview as " + x.name) : ""}${btn("member:" + x.id, write ? "Edit access" : "View access", write ? "SlidersHorizontal" : "Eye")}</div>`,
      ];
    }),
    "Add a user to assign access",
    "Users",
  )}${more(rows)}</section>`
  );
}
function checkbox(name, value, label, on, disabled = false) {
  return `<label class="check"><input type="checkbox" aria-label="${esc(label)}" name="${name}" value="${esc(value)}" ${on ? "checked" : ""} ${disabled ? "disabled" : ""}><span>${esc(label)}</span></label>`;
}
function editUser(email = "") {
  const readOnly = !can("users.write"),
    existing = !!email;
  const x = S.members.find((x) => x.id === email) || {
    enabled: true,
    numbers: [],
    queues: [],
    campaigns: [],
    routes: [],
    route_groups: [],
    grants: presets.Agent.split(" ").filter(can),
  };
  const box = (k, n) =>
    can(k) && (admin() || !k.startsWith("users"))
      ? checkbox("grants", k, n, x.grants.includes(k))
      : "";
  const scopes = [
    ["numbers", "Numbers"],
    ["campaigns", "Campaigns"],
    ["queues", "Inbound groups"],
    ["routes", "Forwarding route access"],
    ["route_groups", "Forwarding route groups"],
  ];
  const lines =
    S.options?.numbers?.filter(
      (v) =>
        !v.startsWith("+") &&
        (S.options?.lines || S.extension.map((e) => e.id)).includes(v),
    ) || [];
  if (x.line && !lines.includes(x.line)) lines.push(x.line);
  modal(
    existing ? "Access for " + x.name : "Add user",
    `<fieldset class="accessForm" ${readOnly ? "disabled" : ""}>
  <div class="segment">${["Account", "Permissions", "Assignments"].map((n, i) => btn("accessTab:" + i, n, "", !i ? "selected" : "")).join("")}</div>
  <section data-section="0">
  <div class="twoCol">${field("name|Full name", x)}<label>Sign-in email<input type="email" name="id" autocomplete="off" required ${existing ? "readonly" : ""} value="${esc(x.id || "")}"></label></div>
  ${demo ? "<p>Preview uses sample data. No password is collected or email sent.</p>" : field("password|Initial password (12+ characters)|password", x)}
  <div class="twoCol"><label>Start from a preset${select("preset", Object.keys(presets), existing ? "Custom" : "Agent")}</label><label>WebRTC extension${select("line", [["", "No phone"], ...lines.map((n) => [n, find("extension", n)?.name ? n + " · " + find("extension", n).name : n])], x.line)}</label></div>
  ${checkbox("enabled", "1", "Allow sign-in", x.enabled)}
  ${checkbox("otp", "1", "Require an email code after password", x.otp, !S.smtp && !x.otp)}
  ${!S.smtp ? "<p>Configure SMTP on the server to enable email codes.</p>" : ""}
  <div class="noteBox">${icon("ShieldCheck", 21)}<p>${existing ? "Saving access signs this user out of active sessions." : "Customize the preset in Permissions, then select the numbers, campaigns and groups this user can access."}</p></div>
  </section>
  <section data-section="1" hidden>
  <h3>Calling & reporting</h3><div class="grantList">${Object.entries(unique)
    .map(([k, n]) => box(k, n))
    .join("")}</div>
  <div class="permissionGrid"><b>Module</b><b>View</b><b>Create</b><b>Edit</b><b>Delete</b>${Object.entries(
    modules,
  )
    .filter(([k]) => can(k) && (admin() || k !== "users"))
    .map(
      ([k, n]) =>
        `<b>${n}</b>${["", ".create", ".write", ".delete"].map((v, j) => `<div>${[1, 3].includes(j) && ["billing", "users"].includes(k) ? "—" : box(k + v, ["View ", "Create ", "Edit ", "Delete "][j] + n)}</div>`).join("")}`,
    )
    .join("")}</div>
  <p>Editing Users & access includes adding accounts. Managers with Users & access editing can assign a subset of their own permissions to accounts they create.</p>
  </section>
  <section data-section="2" hidden><p>Leave a list empty to grant no access to it. The selected WebRTC extension is included automatically. All calls in workspace overrides number filters for call reports.</p>
  ${scopes
    .map(
      ([k, n]) =>
        `<div class="scopeBlock"><div class="row between"><h3>${n}</h3>${(S.me[k] || []).includes("*") ? checkbox(k, "*", "All", (x[k] || []).includes("*")) : ""}</div><div class="scopeGrid">${
          (S.options?.[k] || x[k] || [])
            .filter((v) => v !== "*")
            .map((v) => checkbox(k, v, v, (x[k] || []).includes(v)))
            .join("") || "<p>No entries</p>"
        }</div></div>`,
    )
    .join("")}</section>
  </fieldset>`,
    "member:" + email,
    readOnly ? "" : "member",
    existing ? "Save access" : "Create user",
    btn("nextSection", "Next", "ChevronRight"),
  );
  showAccessTab(0);
  dialog
    .querySelector("form")
    ?.addEventListener(
      "invalid",
      (e) => showAccessTab(+e.target.closest("[data-section]").dataset.section),
      true,
    );
}
function showAccessTab(index) {
  $$(".accessForm section").forEach((v, i) => (v.hidden = i !== index));
  $$(".segment button").forEach((b, i) =>
    b.classList.toggle("selected", i === index),
  );
  if ($('[data-act="nextSection"]'))
    $('[data-act="nextSection"]').hidden = index === 2;
  dialog.scrollTop = 0;
}
function normalize(grants) {
  const result = new Set(grants);
  for (let k of result) if (k.includes(".")) result.add(k.split(".")[0]);
  if (result.has("manual") || result.has("dialer")) result.add("phone");
  if (result.has("export")) result.add("history");
  if (result.has("control")) {
    result.add("live");
    result.add("allcalls");
  }
  return [...result];
}
document.addEventListener("change", (e) => {
  const c = e.target,
    f = c.closest(".accessForm");
  if (!f) return;
  const grants = $$('[name="grants"]');
  if (c.name === "preset" && c.value !== "Custom") {
    const rights = presets[c.value].split(" ");
    grants.forEach((b) => (b.checked = rights.includes(b.value)));
    if (!rights.includes("phone")) f.querySelector('[name="line"]').value = "";
  }
  if (c.name === "grants") {
    f.querySelector('[name="preset"]').value = "Custom";
    if (!c.checked) {
      const dependents = {
        phone: ["dialer", "manual"],
        history: ["export"],
        live: ["control"],
        allcalls: ["control"],
      };
      grants
        .filter(
          (g) =>
            g.value.startsWith(c.value + ".") ||
            dependents[c.value]?.includes(g.value),
        )
        .forEach((g) => (g.checked = false));
    }
    const effective = normalize(
      grants.filter((b) => b.checked).map((g) => g.value),
    );
    grants.forEach((b) => (b.checked = effective.includes(b.value)));
  }
  if (["numbers", "campaigns", "queues", "routes", "route_groups"].includes(c.name) && c.checked) {
    for (const i of f.querySelectorAll(`[name="${c.name}"]`))
      if (i.value !== c.value && (i.value === "*" || c.value === "*"))
        i.checked = false;
  }
});
async function saveUser(f) {
  let d = new FormData(f);
  let row = {
    name: d.get("name"),
    id: d.get("id").trim().toLowerCase(),
    line: d.get("line"),
    enabled: d.has("enabled"),
    otp: d.has("otp"),
    grants: normalize(d.getAll("grants")),
    password: d.get("password") || "",
    edit: !!currentModal.split(":")[1],
  };
  for (const key of ["numbers", "campaigns", "queues", "routes", "route_groups"])
    row[key] = d.getAll(key);
  if (row.grants.includes("phone") && !row.line) {
    showAccessTab(0);
    throw Error("Select a WebRTC extension or remove phone permissions.");
  }
  if (row.line && !row.numbers.includes("*") && !row.numbers.includes(row.line))
    row.numbers.push(row.line);
  row.customer = admin() && (d.get("preset")==="Forwarding" || (!row.edit && !row.line && row.grants.includes("forward.create") && row.grants.every(g=>["forward","external","history","export"].includes(g.split(".")[0]))));
  await mutate("member", row, "User access saved");
}
async function portalAction(a, k) {
  switch (a) {
    case "restart":
      signTicket = "";
      login();
      break;
    case "newuser":
      editUser();
      break;
    case "member":
      editUser(k);
      break;
    case "accessTab":
      showAccessTab(+k);
      break;
    case "nextSection":
      showAccessTab(
        +$(".accessForm section:not([hidden])").dataset.section + 1,
      );
      break;
    case "myPass":
      modal(
        "Change password",
        `<p>Changing your portal password signs you out on all devices. Your SIP password stays the same.</p><label>Current password<input type="password" autocomplete="current-password" name="current" required></label>${field("password|New password (12+ characters)|password")}${field("confirm|Confirm password|password")}`,
        "password",
        "password",
        "Update password",
      );
      break;
    case "interpreterSettings":
      interpreterSettings();
      break;
    case "emailinfo":
      emailSettings();
      break;
    case "viewas":
    case "adminview":
      if (demo) {
        testData.view(a === "viewas" ? k : "");
        page = a === "adminview" ? "users" : "portal";
        tab = search = filter = scopeLead = "";
        history.replaceState(
          null,
          "",
          "?t=" + encodeURIComponent(S.t) + "#" + page,
        );
        await refresh(true);
      }
      break;
    case "toggleForward": {
      const v = find("forward", k);
      await mutate(
        "save",
        { ...v, edit: true, kind: "forward", enabled: !v.enabled },
        v.enabled ? "Forwarding disabled" : "Forwarding enabled",
      );
      break;
    }
    case "newroute":
      editForward("", k);
      break;
    case "bulkForward":
      modal("Bulk forwarding", "<p>Set an unconditional destination for selected numbers. Existing ring lists, fallbacks and closed-hours destinations are cleared.</p><div class='scopeGrid'>" + (S.options?.numbers || []).map(n=>checkbox("ids", n, n, false)).join("") + "</div>" + destinationField("target","Destination","") + checkbox("enabled","1","Enable forwarding",true), "bulk_forward", "bulk_forward", "Apply to selected numbers");
      break;
    case "bulkDids":
      modal("Bulk import numbers", "<p>Enter 1–500 carrier-provisioned DID/TFN numbers, one per line or comma separated. The import is atomic and refuses duplicates.</p><label>DID / TFN numbers<textarea name='ids' rows='6' required></textarea></label>" + field("trunk|Inbound trunk|@trunk") + destinationField("target","Default destination",""), "bulk_did","bulk_did","Import numbers");
      break;
    case "assignRoutes":
      modal("Assign forwarding routes to users", "<p>Replace explicit route and group assignments for selected accounts. This does not grant forwarding write permission. Selected users will be signed out.</p><h3>Users</h3><div class='scopeGrid'>" + (S.members || []).map(u=>checkbox("users",u.id,u.name+" · "+u.id,false)).join("") + "</div><h3>Routes</h3><div class='scopeGrid'>" + (S.froute || []).map(r=>checkbox("routes",r.id,r.name,false)).join("") + "</div><h3>Route groups</h3><div class='scopeGrid'>" + (S.fgroup || []).map(r=>checkbox("route_groups",r.id,r.name,false)).join("") + "</div>", "assign_routes","assign_routes","Apply assignments");
      break;
    case "moretarget":
      $("#ringList").insertAdjacentHTML("beforeend", destinationInput(""));
      break;
    default:
      return false;
  }
  return true;
}

const weekdays = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const pad = (n) => String(n || 0).padStart(2, "0");
const hm = (x, k) => pad(x[k]) + ":" + pad(x[k + "_min"]);
const conditions = {
  always: "Always",
  schedule: "On schedule",
  busy: "When busy",
  offline: "When offline",
  noanswer: "No answer",
};
const strategies = {
  ordered: "In order",
  simultaneous: "Ring all",
  "round-robin": "Round robin",
};
function workingHours(x, campaign = false) {
  const a = {
    start: campaign ? 0 : 9,
    end: campaign ? 24 : 18,
    days: campaign ? "1234567" : "12345",
    zone: "Asia/Kolkata",
    ...x,
  };
  return `<div class="hours ${campaign ? "" : "schedule"}"><h3>${campaign ? "Calling hours" : "Active hours"}</h3><div class="weekdays">${weekdays.map((n, i) => checkbox("weekday", String(i + 1), n, a.days.includes(i + 1))).join("")}</div><div class="twoCol"><label>From<input type="time" name="fromHour" value="${hm(a, "start")}" required></label><label>Until<input type="time" name="toHour" value="${a.end == 24 ? "00:00" : hm(a, "end")}" required></label></div>${field("zone|Time zone", a)}
 <p>Use a time zone such as Asia/Kolkata. Equal times run for 24 hours. Overnight hours begin on the checked day.</p>${campaign ? "" : destinationField("closed","Outside hours destination (optional)",a.closed,true)}</div>`;
}
function destinationInput(v) {
  return `<div class="row"><input aria-label="Additional extension" name="alt" placeholder="Internal extension" value="${esc(v)}" required>${mini("dropTarget", "X", "Remove extension")}</div>`;
}
function destinationLabel(value) {
  const route = (S.options?.forward_targets || []).find(r => r.id === value);
  return esc(route ? route.name + " (" + value + ")" : value || "—");
}
function destinationField(name, label, value, optional=false) {
  const list = (S.options?.forward_targets || []).map(r=>`<option value="${esc(r.id)}" label="${esc(r.name)}"></option>`).join("");
  return `<label>${esc(label)}<input name="${name}" list="dest-${name}" value="${esc(value || "")}" placeholder="Number, route:ID or group:ID" ${optional ? "" : "required"}><datalist id="dest-${name}">${list}</datalist></label>`;
}
function forwardingHistory() {
  let rows = (S.cdr || []).filter(x => x.forward_route || x.direction === "forwarded" || x.ingress).filter(matches);
  return head("Forwarding CDR", can("export") ? btn("export","Export CSV","Download") : "") + tabs()
    + `<section class="card">${bar()}${table(["Time","Caller","DID","Route","Group","Result","Duration"], rows.slice(0,limit).map(x=>[stamp(x.start),esc(x.src),esc(x.dest),esc(x.forward_route || "—"),esc(x.forward_group || "—"),esc(x.state),x.seconds+"s"]), "No forwarding calls yet")}${more(rows)}</section>`;
}
function editForward(id, src) {
  let x = find("forward", id) || {
    enabled: true,
    when: "always",
    strategy: "ordered",
  };
  let opts = S.options.numbers.filter((i) => !find("forward", i) || i === id);
  let source = id || src || opts[0] || "";
  modal(
    id ? "Edit forwarding" : "Add forwarding",
    `<div class="twoCol">${admin() && !id ? `<label>Source number<input name="id" list="assignedNumbers" value="${esc(src || "")}" placeholder="DID or extension" required><datalist id="assignedNumbers">${opts.map((n) => `<option value="${esc(n)}"></option>`).join("")}</datalist></label>` : id ? field("id|Source number", x) : `<label>Source number${select("id", opts, source)}</label>`}${field("name|Label|optional", x)}</div>
 <div class="twoCol"><label>Forward calls${select("when", conditions, x.when)}</label><label>Ring strategy${select("strategy", strategies, x.strategy)}</label></div>
 ${workingHours(x)}
 <div id="ringList">${destinationField("target","First destination",x.target)}${(x.alternates || "").split(",").filter(Boolean).map(destinationInput).join("")}</div>
 <div>${btn("moretarget", "Add extension", "Plus", "link")}<p>Choose an assigned route:ID or group:ID, extension, queue, IVR or permitted +E.164 number. Ring lists use up to eight internal extensions.</p></div>
 <div class="twoCol">${field("timeout|Ring seconds per step|number|20", x)}${destinationField("fallback","If unanswered (optional)",x.fallback,true)}</div>
 ${checkbox("enabled", "1", "Enable forwarding", x.enabled)}`,
    "forward:" + (id || ""),
    "save",
    id ? "Save changes" : "Create rule",
    id && can("forward.delete")
      ? mini("remove:forward:" + id, "Trash2", "Delete rule", "danger")
      : "",
  );
}
function serializeSchedule(f, d, k) {
  const form = new FormData(f);
  d.days = form.getAll("weekday").join("");
  if (!d.days) throw Error("Select at least one weekday.");
  [d.start, d.start_min] = d.fromHour.split(":").map(Number);
  [d.end, d.end_min] = d.toHour.split(":").map(Number);
  if (d.end === 0 && d.end_min === 0) d.end = 24;
  if (k === "forward") {
    d.alternates = form
      .getAll("alt")
      .map((v) => v.trim())
      .filter(Boolean)
      .join(",");
    if ([d.target, d.closed, d.fallback, ...form.getAll("alt")].includes(d.id))
      throw Error("A rule cannot forward to its source.");
    if (d.id?.startsWith("+") && !["always", "schedule"].includes(d.when))
      throw Error("For a DID choose Always or On schedule.");
  }
  delete d.alt;
  delete d.weekday;
  delete d.fromHour;
  delete d.toHour;
}
function forwardingPanel() {
  const write = can("forward.write"),
    assigned = S.options?.numbers || [];
  const rows = S.forward.filter(matches),
    unassigned = assigned.filter((v) => !find("forward", v));
  return (
    head(
      "Call forwarding",
      can("forward.create")
        ? btn("add:forward", "Add forwarding", "Plus", "primary") + btn("bulkForward", "Bulk update", "Layers3")
        : can("forward.write") ? btn("bulkForward", "Bulk update", "Layers3") : "",
      "Choose where calls ring and how to handle missed calls.",
    ) + tabs() + (admin() ? `<section class="card" style="padding:18px;margin:12px 0"><h2>Customer forwarding</h2><p>Add a carrier, IP route and TFNs, then assign them to a customer. Number forwarding below is for direct PBX rules.</p><a class="setupLink" href="${demo?"/customer.html":"/forwarding"}?t=${encodeURIComponent(S.t)}">Forwarding setup</a> ${btn("add:froute","Add IP route","Plus")} ${btn("add:did","Add TFN / DID","Plus")}</section>`:"") + (admin() && !S.ip_forward ? '<p class="desc">IP forwarding is disabled at the service level. Configure approved networks and enable it in the server environment.</p>' : "") +
    `<div class="accessStats card">${[
      ["Assigned numbers", assigned.length, "Hash"],
      [
        "Active rules",
        S.forward.filter((x) => x.enabled).length,
        "PhoneForwarded",
      ],
      [
        "Scheduled",
        S.forward.filter((x) => x.when === "schedule").length,
        "CalendarClock",
      ],
      ["Disabled", S.forward.filter((x) => !x.enabled).length, "CirclePause"],
    ]
      .map(
        ([n, v, i]) =>
          `<div>${icon(i, 20)}<div><small>${n}</small><b>${v}</b></div></div>`,
      )
      .join("")}</div>
 <section class="card routeList">${bar()}${table(
   ["Source", "Destinations", "When", "Fallback", "Status", ""],
   rows
     .slice(0, limit)
     .map((x) => [
       `<b>${esc(format(x.id))}</b><small>${esc(x.name)}</small>`,
       `<b>${destinationLabel(x.target)}${x.alternates ? " +" + x.alternates.split(",").length : ""}</b><small>${x.alternates ? esc(strategies[x.strategy]) : "Single destination"}</small>`,
       `${esc(conditions[x.when])}${x.when === "schedule" ? `<small>${hm(x, "start")} – ${hm(x, "end")} · ${esc(x.zone)}</small>` : ""}`,
       esc(x.fallback || "—"),
       write
         ? btn(
             "toggleForward:" + x.id,
             `<span></span>${x.enabled ? "On" : "Off"}`,
             "",
             "switcher " + (x.enabled ? "on" : ""),
             `role="switch" aria-label="Forward ${esc(x.id)}" aria-checked="${x.enabled}"`,
           )
         : tag(x.enabled ? "On" : "Off", x.enabled ? "green" : "muted"),
       `<div class="ops">${write ? mini("edit:forward:" + x.id, "Pencil", "Edit forwarding") : ""}${can("forward.delete") && !write ? mini("remove:forward:" + x.id, "Trash2", "Delete rule") : ""}</div>`,
     ]),
   "No matching forwarding rules",
   "PhoneForwarded",
 )}${more(rows)}</section>
 ${can("forward.create") && unassigned.length ? `<section class="card unassigned"><h2>Set up another number</h2><div class="chips">${unassigned.map((n) => btn("newroute:" + n, esc(format(n)), "Plus")).join("")}</div></section>` : ""}`
  );
}
document.addEventListener("click", (e) => {
  let el = e.target.closest('[data-act="dropTarget"]');
  if (el) el.parentElement.remove();
});

function emailSettings() {
  const cfg = S.delivery || {};
  const msg = `<p>${demo ? "Simulation only. The installed PBX has a server-wide SMTP form. Never enter real credentials in the preview." : "Users can require a six-digit code after entering their password. Codes expire after five minutes or five failed attempts."}</p>${tag(S.smtp ? "SMTP configured" : "SMTP pending", S.smtp ? "green" : "orange")}`;
  if (!admin() || demo || cfg.managed) {
    modal(
      "Email authentication",
      msg +
        `<p>${cfg.managed ? "SMTP is managed through the server environment." : demo ? "In the installed panel, choose STARTTLS or TLS, enter server, port, sender and credentials, then enable email codes per user." : "Ask the server administrator to configure email delivery."}</p>`,
    );
    return;
  }
  modal(
    "Email delivery",
    msg +
      `<div class="twoCol">${field("host|SMTP host", cfg)}${field("port|Port|number|587", cfg)}</div><label>Encryption${select("security", { starttls: "STARTTLS", ssl: "Implicit TLS" }, cfg.security)}</label>${field("sender|Sender email|email", cfg)}${field("login|SMTP username (optional)|optional", cfg)}<label>SMTP password<input name="password" type="password" autocomplete="new-password" placeholder="${cfg.login ? "Leave blank to keep current" : "Optional for trusted relays"}"></label><p>This setting applies to every workspace. Credentials saved here are stored in the private PBX database. You can use service environment variables instead.</p>`,
    "smtp",
    "smtp",
    "Save settings",
  );
}

function interpreterSettings() {
  if (!admin()) return;
  const v = S.interpreter || {};
  const secret = (n, label, present) => `<label>${esc(label)}<input name="${n}" type="password" autocomplete="new-password" placeholder="${present ? "Configured; leave blank to keep" : "Optional for local providers"}"></label>`;
  modal("Interpreter provider", `<p>Configure one provider pipeline for this workspace. No call audio is sent until a participant with permission explicitly confirms both parties' consent. Keys stay on the PBX.</p>
  <label>Protocol${select("mode",{realtime:"OpenAI realtime translation (audio-to-audio)",openai:"OpenAI-compatible chat (GPT, local or other models)",anthropic:"Anthropic Messages (Claude)",opencode:"OpenCode inference gateway (chat compatible)"},v.mode || "realtime")}</label>
  ${field("url|Full realtime WebSocket or LLM HTTP endpoint|optional",v)}
  ${secret("api_key","Translation / realtime API key",v.has_key)}
  <h3>Speech pipeline (not required in realtime mode)</h3>
  <p>Use independently configured OpenAI-compatible transcription and WAV synthesis endpoints for text models.</p>
  ${field("model|Translation model ID|optional",v)}
  ${field("stt_url|Speech-to-text full endpoint|optional",v)}
  ${field("stt_model|Transcription model ID|optional",v)}
  ${secret("stt_key","Speech-to-text API key",v.has_stt_key)}
  ${field("tts_url|Text-to-speech full endpoint|optional",v)}
  ${field("tts_model|Speech synthesis model ID|optional",v)}
  ${field("voice|Voice ID|optional",v)}
  ${secret("tts_key","Text-to-speech API key",v.has_tts_key)}
  ${checkbox("enabled","1","Enable interpreter for this workspace",v.enabled !== false)}
  ${checkbox("clear_keys","1","Clear blank API keys instead of retaining them",false)}
  <p>Use HTTPS or WSS. A local loopback provider requires explicit server configuration. Text-only translation is turn-based, with higher latency than speech-native streaming.</p>`, "interpreter","interpreter","Save provider");
}
