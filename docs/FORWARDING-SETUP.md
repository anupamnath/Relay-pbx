# From an incoming TFN to a ringing phone

**Admin** opens **Forwarding setup** to create carriers, destination IPs, numbers and customer accounts. **Customer** chooses who answers each number in **Relay Forwarding**.

[Admin setup](#2-enter-the-carrier-route-and-number) · [Assign access](#3-assign-access-and-credit) · [Customer setup](#4-connect-a-number-to-a-target) · [Test and troubleshoot](#5-test-and-troubleshoot)

> **Before moving an active number** prepare the customer's route, target, campaign and campaign target first. Assign the number last, then immediately link it under Phone numbers. Assignment takes precedence over PBX rules. Until linked and active, the number declines calls. Practice with an unused test number first.

| What you have | Where it goes | Example only |
|---|---|---|
| Carrier sending inbound calls | Admin → Add inbound carrier | inbound, 192.0.2.10 port 5060 |
| IP receiving forwarded calls | Admin → Add IP route | east, 198.51.100.20 port 5060 |
| Toll-free or local number customers call | Admin → Add TFN / DID | +18005550123 |
| Person or system receiving the call | Customer → Targets | Support, SIP user 101 on east |
| Rules choosing who rings | Customer → Campaigns and Campaign targets | Support EN, priority |
| Which rules the TFN uses | Customer → Phone numbers → Edit | Support EN, Active |

A destination IP needs one forwarding route. You can reuse it for many targets without creating a separate SIP trunk for each. The target's user 101 is on the remote gateway. A local PBX extension with the same digits is a separate destination.

```mermaid
flowchart TD
  A[Carrier sends call] --> B{Matching trunk and DID?}
  B -->|Yes| C{Customer assigned?}
  B -->|No| D[Check ingress rules or reject]
  C -->|No| E[Existing PBX routing]
  C -->|Yes| F{Active campaign and eligible target?}
  F -->|No| G[Decline call]
  F -->|Yes| H{Route and credit available?}
  H -->|Yes| I[Ring target via approved gateway]
  H -->|No| J[Check alternatives or decline]
```

## 1. Open the correct version

**Hosted preview** uses simulated data in the browser tab. Use Customer preview to see the sidebar or Admin preview to return. Never enter real credentials, customer data or payment details there. The preview cannot receive SIP calls.

**Installed server** uses the same private HTTPS address for both logins. Start at the root path `/`. Sign in as admin with the correct workspace (typically `main`). Open **Forwarding setup** from the sidebar or header. The direct path after login is `/forwarding?t=main`. Substitute your workspace ID. Use a private window for a second login or click **Sign out** first.

### Update the installation and authorize the IP

1. Schedule a maintenance window. Drain active calls, stop the service and back up the entire data directory or Docker volume, the service environment and current build. Record the old commit with `git rev-parse HEAD`. See [deployment and backups](DEPLOYMENT.md).
2. For a clean source checkout on main, run `git status --short` and `git pull --ff-only origin main` in the repository. Preserve local changes before updating. A GitHub push alone does not restart a server.
3. Set the following in the environment **of the running PBX**. Replace the documentation IPs with the exact approved peers. Keep the list narrow. Never open forwarding to the entire internet.

```dotenv
RELAY_IP_FORWARD=1
RELAY_FORWARD_NETWORKS=192.0.2.10/32,198.51.100.20/32
```

4. Use the matching restart procedure below. Keep SIP and media on trusted networks with firewall restrictions and a carrier-facing SBC where needed. Configure your carrier to send the provisioned number to the PBX via this network. Creating a TFN row does not purchase a number or change carrier delivery.
5. Reload the page and sign in again. Verify that **Add IP route** shows the approved networks. A saved route alone does not prove the remote gateway accepts calls.

| Installation | How to apply the update |
|---|---|
| Docker Compose | Edit the existing private `.env` beside compose.yaml. Run `docker compose up -d --build --force-recreate relay` then `docker compose logs --tail 60 relay`. Keep the existing volume and project name. |
| Python source | Export the two variables in the shell that starts Relay, keeping existing data and network settings. Run `bash start.sh --self-test` then `bash start.sh`. The script does not read .env automatically. An executable named relay-pbx in that directory takes precedence over Python. |
| Supplied systemd unit | Update the executable at `/opt/relay-pbx/relay-pbx` with a build containing these changes. Edit `/etc/relay-pbx.env`, run `sudo systemctl restart relay-pbx`, then `sudo systemctl status relay-pbx`. Pulling source leaves an old binary unchanged. |

## 2. Enter the carrier, route and number

![Admin forwarding setup with example assignments](images/forwarding-setup.png)

The screenshots use loopback lab peers and sample balances. Use your own approved addresses on an installation.

1. **Add inbound carrier** if you have no matching enabled inbound trunk. Enter a unique carrier ID, display name, signaling IPv4 address, actual source SIP port and verified caller ID in international format. Save. Reuse an existing matching trunk if available.
2. **Add IP route**. Give it an ID such as `east`, a recognizable display name, destination IPv4 and SIP port. Enter the USD per minute and concurrency limit. Zero means unmetered. Restrict allowed numbers on the receiving gateway. Save and check the route count. Under **Manage routes and groups → Routes**, leave the SIP user override empty for customer-selected destinations.
3. For multiple gateways, repeat step 2 for each approved IP. Under **Forwarding → Route groups**, create a group, select members, set capacity and choose priority or round-robin. A route group selects gateways. A campaign selects targets. A buyer group labels related targets.
4. **Add TFN / DID**. Enter the number exactly as delivered, including the plus sign if present. Give it a display name, select its inbound carrier and enter a valid internal destination such as an existing extension, IVR or queue. Save and verify the number count. This destination applies before assignment and after release. It does not catch failed customer campaigns.
5. If you need prefix-based IP-to-IP forwarding without per-number customer ownership, see [source rules and route groups](FORWARDING.md). Exact DID mappings take precedence.

## 3. Assign access and credit

1. Choose **Add forwarding customer**. Enter a name, unique email and initial password of at least 12 characters on the installed server. Share credentials securely. Use a dedicated account without an agent line.
2. For an older admin-created forwarding-only account, choose **Set up** on its row. A pending dashboard preserves the legacy routing rules until conversion. For a mixed-role or agent login, create a separate forwarding customer.
3. Choose **Assignments** for an existing customer. Check one or more **IP routes** or **Route groups**. Check the **DIDs / TFNs** to transfer now. Save and verify that the row says **Forwarding** and lists the correct numbers and routes. Retain all checkboxes you still need. A number belongs to one customer at a time.
4. **Add balance** records a positive USD credit with a reason. Verify the account and amount first. This changes its individual ledger. Metered forwarding also needs `RELAY_PSTN=1` and `RELAY_PAID_FORWARD=1` with approved spending controls. For customer **Finance → Add funds**, configure and test [DV.net checkout and webhooks](CUSTOMERS.md#optional-dvnet) separately. Never credit a payment from a browser redirect.
5. Sign out and sign back in as the customer. On mobile, tap **☰ Menu**.

## 4. Connect a number to a target

![Customer dashboard and all navigation sections](images/customer-menu.png)

1. **Routing → Targets → Add target**. Enter Support, the destination phone number or SIP user and the assigned route or group. Save. Repeat for additional destinations. The customer cannot enter arbitrary gateway IPs.
2. **Routing → Campaigns → Add campaign**. Name it Support EN, choose priority for the first test and keep it enabled. Round-robin, weighted and least-busy let you distribute calls later.
3. **Routing → Campaign targets → Add campaign target**. Select Support EN and Support. Keep the first test within an open schedule, with no prefix filter or pause. Save. Repeat for each target. Review priority, weight, time zone, ring time, concurrency and daily or monthly attempt limits before enabling traffic. An attempt can count even if the gateway subsequently fails.
4. **Operations → Phone numbers → Edit** beside the assigned number. Choose Support EN, optional vendor and **Active**, then save. Verify the campaign name in the row. Repeat for each TFN. Creating a target by itself does not route a call.
5. **Operations** also contains Active calls, Suspended numbers and Block caller ID. **Routing** includes Buyer groups and Call vendors. **Reports & analytics** includes Reports, Consolidated report, CDRs, Daily reports and Generate reports. **Finance** includes Billing, Add funds, Payments and Settings. Reports use UTC.

## 5. Test and troubleshoot

Call your authorized test number from a separate line. Check **Active calls**, answer at Support, confirm audio in both directions, hang up, then check **CDRs** for the correct number, campaign, duration and charge. Verify the chosen gateway under admin **Forwarding → Forwarding CDR**. Test a busy target and a paused test number before transferring live traffic.

| Symptom | Check first |
|---|---|
| Only Phone system appears | Exit any legacy link, sign out and reopen the root. Verify the workspace, account type and deployed build. Look for Forwarding on the admin customer row. Use Set up if eligible. |
| Destination IP rejected | Compare the exact destination with the host allowlist shown in Add IP route. Correct the service environment and restart it. |
| No carrier in Add TFN | Create or enable an inbound trunk in the same workspace. |
| Customer has no routes or numbers | Reopen Assignments and check the saved selections. Confirm no other customer owns the TFN. Sign in again. |
| No inbound call appears | Check carrier delivery, source IP and port, firewall, trunk and exact called digits. |
| Call reaches Relay but fails | Check Active status, caller block list, campaign link, schedule, caps, route capacity, gateway dial format and prepaid balance. |
| One-way audio | Check the advertised media address, RTP firewall rules and SBC configuration on both sides. |

**Rollback** checks matter. Before removing an assignment, review the old PBX destination and forwarding rules. Unchecking the TFN and saving removes its campaign binding and restores prior PBX handling for future calls. Test again. For a failed software upgrade, stop Relay and restore the matching prior build, environment and backed-up data together. Reconcile any activity since backup before resuming traffic.
