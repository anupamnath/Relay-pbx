"use strict";
const $ = (s) => document.querySelector(s),
  dialog = $("dialog"),
  section = $("section");
const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
const usd = (n) =>
  "$" +
  (Number(n || 0) / 1e6).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 6,
  });
const date = (t) => new Date(t * 1000).toISOString().slice(0, 10);
const stamp = (t) =>
  new Date(t * 1000).toISOString().slice(0, 19).replace("T", " ");
const query = location.search;
let s,
  d,
  page = "Dashboard",
  filter = "",
  campaign = "",
  start = date(Date.now() / 1000),
  end = start,
  range = "Today",
  exportRows = [],
  busy = false;
const btn = (label, action, id = "", cls = "") =>
  `<button type="button" data-a="${esc(action)}" data-id="${esc(id)}" class="${cls}">${esc(label)}</button>`;
const groups = {
  Overview: ["Dashboard"],
  Operations: [
    "Active calls",
    "Phone numbers",
    "Suspended numbers",
    "Block caller ID",
  ],
  Routing: [
    "Campaigns",
    "Targets",
    "Campaign targets",
    "Buyer groups",
    "Call vendors",
  ],
  Analytics: [
    "Reports",
    "Consolidated report",
    "CDRs",
    "Daily reports",
    "Generate reports",
  ],
  Finance: ["Billing", "Add funds", "Payments", "Settings"],
};
const kinds = {
  Targets: "target",
  Campaigns: "flow",
  "Campaign targets": "link",
  "Buyer groups": "buyer",
  "Call vendors": "vendor",
  "Block caller ID": "block",
  "Phone numbers": "binding",
  "Suspended numbers": "binding",
};
async function api(path, x) {
  const res = await fetch(
    "/api/" + path + query,
    x
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(x),
        }
      : {},
  );
  if (res.status === 401) {
    location.replace("/");
    throw Error("Session ended");
  }
  const v = await res.json().catch(() => ({}));
  if (!res.ok) throw Error(v.error || "Access denied");
  return v;
}
const post = (x) => api("customer", x);
function fail(e) {
  let el = dialog.open ? $(".error") : $("#notice");
  el.hidden = false;
  el.textContent = e.message;
  if (!dialog.open) setTimeout(() => (el.hidden = true), 6000);
}
const table = (heads, rows) =>
  `<article><table><thead><tr>${heads.map((h) => "<th>" + esc(h) + "</th>").join("")}</tr></thead><tbody>${rows.map((row) => "<tr>" + row.map((v) => "<td>" + v + "</td>").join("") + "</tr>").join("")}</tbody></table>${rows.length ? "" : "<p>No records in this view.</p>"}</article>`;
const input = (key, label, v = "", type = "text", extra = "required") =>
  `<label>${esc(label)}<input name="${key}" type="${type}" value="${esc(v)}" ${extra}></label>`;
function choose(key, label, items, v, optional = false) {
  return `<label>${esc(label)}<select name="${key}" ${optional ? "" : "required"}><option value="">${optional ? "None" : "Select…"}</option>${items
    .map((item) => {
      let id = item.id ?? item;
      return `<option value="${esc(id)}" ${id === v ? "selected" : ""}>${esc(item.name ?? id)}</option>`;
    })
    .join("")}</select></label>`;
}
const name = (k, id) => esc(d[k].find((v) => v.id === id)?.name || id || "—");
function form(title, fields, save) {
  dialog.innerHTML = `<form><h2>${esc(title)}</h2><p class="error"></p>${fields}<div class="row">${btn("Cancel", "cancel")}<button class="primary">Save</button></div></form>`;
  dialog.showModal();
  $("dialog form").onsubmit = async (e) => {
    e.preventDefault();
    if (busy) return;
    busy = true;
    try {
      const f = new FormData(e.target);
      await save(Object.fromEntries(f), f);
      dialog.close();
      await load();
    } catch (err) {
      fail(err);
    } finally {
      busy = false;
    }
  };
}
function adminForm(user, credit) {
  let m = s.members.find((v) => v.id === user),
    a = d.accounts.find((v) => v.id === user);
  const checks = (key, title, items) =>
    `<fieldset><legend>${title}</legend>${items.map((v) => `<label><input type="checkbox" name="${key}" value="${esc(v.id)}" ${m[key].includes(v.id) ? "checked" : ""}> ${esc(v.id)} · ${esc(v.name)}</label>`).join("") || "None configured"}</fieldset>`;
  if (credit)
    return form(
      "Credit " + user + " · " + usd(a.balance),
      input("amount", "USD", "", "number", 'required min="0.01" step=".01"') +
        input("note", "Reason"),
      (x) => post({ ...x, op: "credit", user }),
    );
  form(
    "Forwarding access · " + user,
    "<p>Saving switches this account to the customer portal. Assigned numbers pause until linked to a campaign. Removed numbers resume their PBX rules.</p>" +
      checks("numbers", "DIDs / TFNs", s.did) +
      checks("routes", "IP routes", s.froute) +
      checks("route_groups", "Route groups", s.fgroup),
    (_, f) =>
      post({
        op: "assign",
        user,
        numbers: f.getAll("numbers"),
        routes: f.getAll("routes"),
        route_groups: f.getAll("route_groups"),
      }),
  );
}
function edit(id) {
  const k = kinds[page],
    v = d[k].find((r) => r.id === id) || {};
  let fields = ["buyer", "vendor", "flow", "target"].includes(k)
    ? input("name", "Name", v.name)
    : "";
  if (k === "target")
    fields +=
      input(
        "destination",
        "Phone number, SIP user or matching SIP URI",
        v.destination,
      ) +
      choose("route", "Assigned gateway or group", d.routes, v.route) +
      choose("buyer", "Buyer group", d.buyer, v.buyer, true);
  if (k === "flow")
    fields +=
      choose(
        "strategy",
        "Distribution",
        ["round-robin", "priority", "weighted", "least-busy"],
        v.strategy || "round-robin",
      ) +
      choose(
        "duplicate",
        "Repeat callers",
        [
          { id: "normal", name: "Standard" },
          { id: "same", name: "Prefer same buyer" },
          { id: "different", name: "Different buyer" },
        ],
        v.duplicate || "normal",
      );
  if (k === "block") fields += input("caller", "Exact caller ID", v.caller);
  if (k === "binding")
    fields +=
      choose("flow", "Route " + id + " to campaign", d.flow, v.flow, true) +
      choose("vendor", "Call vendor", d.vendor, v.vendor, true);
  if (k === "link") {
    fields +=
      choose("flow", "Campaign", d.flow, v.flow || campaign) +
      input("lookup", "Find target by number or name", "", "search", "") +
      choose(
        "target",
        "Target",
        d.target.map((t) => ({ ...t, name: t.name + " · " + t.destination })),
        v.target,
      ) +
      '<p>Zero removes a cap. Time windows use the specified time zone. Weekdays run from 1 (Monday) to 7 (Sunday).</p><div class="fields">' +
      [
        ["priority", "Priority", 1],
        ["weight", "Weight", 1],
        ["concurrent", "Concurrent limit", 0],
        ["daily", "Daily cap", 0],
        ["monthly", "Monthly cap", 0],
        ["ring", "Ring seconds", 40],
        ["maximum", "Maximum seconds", 0],
        ["start", "Start hour", 0],
        ["end", "End hour", 24],
      ]
        .map(([key, label, n]) => input(key, label, v[key] ?? n, "number"))
        .join("") +
      input(
        "payout",
        "Payout per answer · USD",
        (v.payout || 0) / 1e6,
        "number",
        'step="any" min="0" required',
      ) +
      input("zone", "Time zone", v.zone || "UTC") +
      input("days", "Weekdays", v.days || "1234567") +
      input("prefix", "Caller prefix", v.prefix, "text", "") +
      input(
        "pause",
        "Auto-pause at UTC",
        v.pause ? stamp(v.pause).replace(" ", "T").slice(0, 16) : "",
        "datetime-local",
        "",
      ) +
      "</div>";
  }
  fields += choose(
    "enabled",
    "Status",
    [
      { id: "yes", name: "Active" },
      { id: "no", name: "Paused" },
    ],
    (v.enabled === false && k !== "binding") || (v.enabled === false && v.flow)
      ? "no"
      : "yes",
  );
  form((id ? "Edit · " : "Add · ") + page, fields, (x) =>
    post({
      ...x,
      enabled: x.enabled === "yes",
      pause: x.pause ? Date.parse(x.pause + "Z") / 1000 : 0,
      op: "edit",
      kind: k,
      id,
    }),
  );
  if (k === "link")
    $("[name=lookup]").oninput = (e) => {
      for (const o of $("[name=target]").options)
        o.hidden = !o.text.toLowerCase().includes(e.target.value.toLowerCase());
    };
}
function render() {
  const admin = s.user === "admin";
  $("header").innerHTML =
    "<b>" +
    esc(s.user) +
    "</b>" +
    (admin
      ? '<a href="/">Return to PBX</a>'
      : `<span>${d.live.length} live calls</span>${btn(usd(d.profile.balance) + " · Add funds", "go", "Add funds", "primary")}`);
  if (admin) {
    $("nav").innerHTML =
      "<h4>ADMINISTRATION</h4>" +
      btn("Customer accounts", "go", "Customer accounts", "on");
    section.innerHTML =
      '<h1>Customer accounts</h1><div class="row"><a href="/#users">Users</a><a href="/#forward">Routes &amp; IPs</a><a href="/#did">Provision TFNs</a></div><p>Create a forwarding-only user in Users & access. Configure gateways in Forwarding → Routes and provision TFNs in Phone numbers.</p>' +
      table(
        ["Account", "TFNs", "Balance", "Actions"],
        s.members.map((m) => {
          let a = d.accounts.find((r) => r.id === m.id);
          return [
            esc(m.id),
            a?.numbers.length ?? "—",
            a ? usd(a.balance) : "—",
            btn(a ? "Assignments" : "Set up", "assign", m.id) +
              (a ? btn("Add balance", "credit", m.id) : ""),
          ];
        }),
      );
    return;
  }
  $("nav").innerHTML = Object.entries(groups)
    .map(
      ([g, items]) =>
        "<h4>" +
        g.toUpperCase() +
        "</h4>" +
        items.map((n) => btn(n, "go", n, n === page ? "on" : "")).join(""),
    )
    .join("");
  let k = kinds[page],
    html =
      '<div class="row"><h1>' +
      esc(page) +
      "</h1>" +
      (k && k !== "binding"
        ? btn(
            "Add " +
              {
                link: "campaign target",
                buyer: "buyer group",
                vendor: "vendor",
                block: "caller",
                flow: "campaign",
                target: "target",
              }[k],
            "edit",
            "",
            "primary",
          )
        : "") +
      "</div>";
  const calls = d.calls.filter(
    (c) => date(c.start) >= start && date(c.start) <= end,
  );
  const stats = (rows) => [
    rows.length,
    rows.filter((c) => c.state === "Answered").length,
    rows.filter((c) => c.reason === "Blocked").length,
    usd(rows.reduce((n, c) => n + (c.amount || 0), 0)),
  ];
  if (k) {
    if (k === "link")
      html +=
        btn("Create reusable target", "go", "Targets") +
        choose("campaign", "Filter by campaign", d.flow, campaign, true);
    html += input("filter", "Search", filter, "search", "");
    let rows = d[k]
      .filter((r) => page !== "Suspended numbers" || !r.enabled)
      .filter((r) => !campaign || k !== "link" || r.flow === campaign);
    const cells = (r) =>
      ({
        target: [
          esc(r.name),
          esc(r.destination),
          name("routes", r.route),
          name("buyer", r.buyer),
        ],
        flow: [esc(r.name), esc(r.strategy), esc(r.duplicate)],
        link: [
          name("flow", r.flow),
          name("target", r.target),
          r.priority,
          r.weight,
          r.concurrent || "∞",
          r.daily || "∞",
          r.monthly || "∞",
          usd(r.payout),
        ],
        binding: [esc(r.id), name("flow", r.flow), name("vendor", r.vendor)],
        block: [esc(r.caller)],
        buyer: [esc(r.name)],
        vendor: [esc(r.name)],
      })[k];
    html += table(
      [
        ...{
          target: ["Target", "Destination", "Route", "Buyer"],
          flow: ["Campaign", "Mode", "Repeat caller"],
          link: [
            "Campaign",
            "Target",
            "Priority",
            "Weight",
            "Live cap",
            "Daily",
            "Monthly",
            "Payout",
          ],
          binding: ["Number", "Campaign", "Vendor"],
          block: ["Caller ID"],
          buyer: ["Buyer group"],
          vendor: ["Call vendor"],
        }[k],
        "State",
        "",
      ],
      rows.map((r) => [
        ...cells(r),
        r.enabled ? "Active" : "Paused",
        btn("Edit", "edit", r.id),
      ]),
    );
  } else if (page === "Add funds") {
    html += d.gateway
      ? '<article><h2>DV.net checkout</h2><p>Select the asset and network on the hosted payment page. Exact confirmed USD payments credit your account.</p><form id="fund">' +
        input(
          "amount",
          "USD to credit",
          10,
          "number",
          'required min="1" max="10000" step=".01"',
        ) +
        '<button class="primary">Create payment link</button></form></article>'
      : "<article>DV.net payments are disabled. Contact the administrator.</article>";
  } else if (page === "Payments")
    html += table(
      ["Created UTC", "Amount", "Status", "Checkout"],
      d.invoice
        .sort((a, b) => b.created - a.created)
        .map((r) => [
          stamp(r.created),
          usd(r.amount),
          esc(r.status),
          r.status === "Pending"
            ? `<a href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">Pay via DV.net</a>`
            : "—",
        ]),
    );
  else if (page === "Billing")
    html += table(
      ["UTC", "Description", "Change", "Balance"],
      d.ledger.map((r) => [
        stamp(r.ts),
        esc(r.note),
        usd(r.amount),
        usd(r.balance),
      ]),
    );
  else if (page === "Settings") html += btn("Change password", "password");
  else {
    if (page !== "Active calls")
      html +=
        '<div class="row">' +
        ["Today", "Yesterday", "7 days", "Custom"]
          .map((n) => btn(n, "range", n, n === range ? "on" : ""))
          .join("") +
        (range === "Custom"
          ? input("from", "From UTC", start, "date") +
            input("to", "Through UTC", end, "date")
          : "") +
        btn("Export CSV", "csv") +
        "</div>";
    if (page === "Dashboard") {
      const [total, answered, blocked, cost] = stats(calls);
      html +=
        '<div class="cards">' +
        Object.entries({
          "Total calls": total,
          Answered: answered,
          Missed: total - answered - blocked,
          Blocked: blocked,
          "Active campaigns": d.flow.filter((f) => f.enabled).length,
          "Call charges": cost,
        })
          .map(([n, v]) => "<article>" + n + "<b>" + v + "</b></article>")
          .join("") +
        "</div>";
      let hours = Array(24).fill(0);
      calls.forEach((c) => hours[new Date(c.start * 1000).getUTCHours()]++);
      html +=
        '<article><h2>Calls by hour · UTC</h2><div class="bars">' +
        hours
          .map(
            (v, i) =>
              `<div title="${i}:00 · ${v} calls" style="height:${Math.max(1, (125 * v) / Math.max(...hours, 1))}px"></div>`,
          )
          .join("") +
        "</div></article>";
    }
    let heads, rows;
    if (["CDRs", "Generate reports", "Active calls"].includes(page)) {
      heads = [
        "UTC",
        "Caller",
        "Number",
        "Campaign",
        "Target attempts",
        "Status",
        "Seconds",
        "Cost",
        "Payout",
      ];
      rows = (page === "Active calls" ? d.live : calls).map((c) => [
        stamp(c.start),
        c.src,
        c.dest,
        c.flow,
        c.attempts.join(" → "),
        c.reason === "Blocked" ? "Blocked" : c.state,
        c.seconds,
        usd(c.amount),
        usd(c.payout),
      ]);
    } else {
      let daily = page === "Daily reports",
        all = page === "Consolidated report",
        byNumber = page === "Reports";
      heads = [
        daily ? "Day UTC" : all ? "Account" : byNumber ? "Number" : "Campaign",
        "Calls",
        "Answered",
        "Blocked",
        "Charges",
      ];
      const buckets = new Map();
      for (let c of calls) {
        let key = daily
          ? date(c.start)
          : all
            ? s.user
            : byNumber
              ? c.dest
              : c.flow || "Unassigned";
        if (!buckets.has(key)) buckets.set(key, []);
        buckets.get(key).push(c);
      }
      rows = [...buckets].map(([n, cs]) => [n, ...stats(cs)]);
    }
    exportRows = [heads, ...rows];
    html += table(
      heads,
      rows.map((row) => row.map(esc)),
    );
  }
  section.innerHTML = html;
  if (k) {
    let search = $("[name=filter]");
    search.oninput = () => {
      filter = search.value;
      section
        .querySelectorAll("tbody tr")
        .forEach(
          (tr) =>
            (tr.hidden = !tr.textContent
              .toLowerCase()
              .includes(filter.toLowerCase())),
        );
    };
    search.oninput();
  }
  if ($("#fund"))
    $("#fund").onsubmit = async (e) => {
      e.preventDefault();
      if (busy) return;
      busy = true;
      try {
        await post({ op: "invoice", amount: e.target.amount.value });
        page = "Payments";
        await load();
      } catch (e) {
        fail(e);
      } finally {
        busy = false;
      }
    };
}
async function load() {
  s = await api("state");
  if (!s.customer && s.user !== "admin") {
    location.replace("/");
    return;
  }
  d = await post({ op: s.customer ? "view" : "list" });
  render();
}
$("#out").onclick = async () => {
  await api("logout", {});
  location.replace("/");
};
document.onchange = (e) => {
  if (e.target.closest("dialog")) return;
  const { name, value } = e.target;
  if (name === "campaign") campaign = value;
  else if (name === "from") start = value;
  else if (name === "to") end = value;
  else return;
  render();
};
document.onclick = (e) => {
  const b = e.target.closest("[data-a]");
  if (!b) return;
  const { a, id } = b.dataset;
  if (a === "go") {
    page = id;
    filter = "";
    campaign = "";
    render();
  }
  if (a === "edit") edit(id);
  if (a === "assign" || a === "credit") adminForm(id, a === "credit");
  if (a === "cancel") dialog.close();
  if (a === "password")
    form(
      "Change password",
      input("current", "Current password", "", "password") +
        input("password", "New password", "", "password"),
      async (x) => {
        await api("password", x);
        location.replace("/");
      },
    );
  if (a === "range") {
    range = id;
    let today = Date.now() / 1000;
    end = date(today - (id === "Yesterday" ? 86400 : 0));
    start = id === "7 days" ? date(today - 518400) : end;
    render();
  }
  if (a === "csv") {
    const csv = exportRows
      .map((row) =>
        row
          .map(
            (v) =>
              '"' +
              String(v)
                .replace(/^[=+@-]/, "'$&")
                .replaceAll('"', '""') +
              '"',
          )
          .join(","),
      )
      .join("\r\n");
    let link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    link.download = "relay-report.csv";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 5000);
  }
};
load().catch(fail);
setInterval(() => {
  if (
    !busy &&
    !dialog.open &&
    !document.hidden &&
    ["Dashboard", "Active calls", "Payments"].includes(page) &&
    !document.activeElement.matches("input,select")
  )
    load().catch(fail);
}, 10000);
