# Relay PBX 0.2 • Accounts, calls and forwarding

This is a private-network pilot. The hosted console is an interactive simulation. Real users, mail delivery, registration, audio and billing operate on the installed Linux server. The following comparison distinguishes reference behavior from Relay's implementation.

## How the reference systems fit together

| Workflow | Reference design | What Relay implements | Important differences |
| --- | --- | --- | --- |
| Identity | FusionPBX associates a user with a domain and group memberships. Group Manager controls access to screens and administrative tasks. | A workspace and normalized email identify one account. A separate SIP extension has its own password. The administrator assigns one browser line and explicit resource lists. | A preset copies permissions once. Editing one user leaves other users unchanged. There is no external directory sync or cascading template change. |
| Granular rights | MagnusBilling relates a group to its modules. Its controller and model expose both menu visibility and permitted actions. Group administration can itself be constrained. | Each record type has independent View, Create, Edit and Delete permissions. A management page is visible only with its corresponding permission. Server checks cover reads, writes, export, recordings, live control and WebRTC connections. | User management and balance adjustment are separate high-trust rights. Billing is workspace-wide. There is no reseller hierarchy or per-customer ledger within a workspace. |
| Call delivery | FusionPBX separates ordinary forwarding, unavailable extensions and Follow Me destinations. Its destinations can have individual delays, acceptance prompts and timeouts. | A DID or extension can have a switchable rule, local schedule, one target or up to eight internal extensions, a common step timeout, an outside-hours destination and a fallback. | One rule per source. No per-leg acceptance prompt or delay, holiday exception calendar or simultaneous paid destinations. |
| Agent presence | VICIdial agents enter in a paused state, take calls while ready, record pause codes and can request a pause after a call. An agent may work inbound groups and an outbound campaign. | A WebRTC session starts paused. One selected campaign and checked queue memberships drive the line. Supervisors can see the live roster and audit events when assigned those rights. | One browser line per session. There is no separate persistent conference or native VICIdial server protocol. |
| Contact selection | VICIdial manages eligible leads, reserves leads for calls and uses callback ownership, due times and outcomes. | Relay selects from SQLite on each request. Due callbacks have priority. The selected contact is held for 120 seconds in preview. Only the current agent can dispose a connected campaign attempt through the desk. | No dedicated hopper process. One active call per agent. Progressive mode never intentionally places extra calls to estimate future availability. |
| Pacing and retry | VICIdial includes manual, ratio and adaptive dialing, with distinct statuses for outcomes such as busy, no answer, callback and opt-out. | Manual, preview, inbound and one-at-a-time progressive modes. Agent-chosen dispositions drive retries and callback ownership. | No ratio over-dialing, predictive pacing, automated answering-machine detection, abandoned-call analysis or full VICIdial reporting. A ViciBox appliance is outside this distribution. |
| Rating | MagnusBilling exposes carrier and customer administration alongside call rating. | Relay chooses the longest enabled prefix, checks the selected outbound trunk, reserves available credit and writes the rounded charge and CDR. Separate grants govern viewing balances, changing credit entries, managing rates and exporting calls. | Single-currency pilot ledger. No payment processing, tax engine, subscription renewals or automatic reconciliation. |

## Upgrade from 0.1

1. End calls and stop the old service. Preserve an offline copy of the entire data directory, including SQLite side files and audio. Keep the original build for rollback.
2. Install 0.2 in a separate directory. On a test copy, set `RELAY_DATA` to the absolute path of the copied data directory. Run `./relay-pbx --self-test` and start one instance against that copy.
3. Use the original administrator login. The existing configuration, SIP credentials and CDRs are retained. Browser sessions are recreated. An extension number and SIP password can no longer sign in to the web panel.
4. Create a named email account for every browser user, assign the intended line, grant rights and test an internal call. Review existing callback dates. New timestamps are stored with time-zone information. A legacy value without an offset is interpreted as UTC.
5. Validate inbound, inactive, outside-hours and unavailable routes before changing live traffic. For rollback, stop 0.2 and restore the complete backup with the previous binary. Changes since that backup will need separate reconciliation.

## Accounts and delegation

Sign in at `/` as `admin`. Select the correct workspace, then **Users & access → Add user**.

- **Account** sets the name, email, password, starting preset, browser extension and sign-in status. Choose an independent password with at least 12 characters. A disabled account loses web access. Disable the extension separately to block an existing SIP device.
- **Permissions** controls each module. Granting a write action also enables viewing that module. Manual calls and campaign dialing both require a phone. A supervisor who can control all calls can see all active calls in the workspace. Export includes the history permission. Keep direct dialing off for agents who should use only the campaign queue.
- **Assignments** restricts source numbers, campaigns and queues. An empty list grants no corresponding records. All includes future records. The browser line is also assigned as a number. A queue must contain the agent's extension and be assigned to the user before it can be selected. Resource assignments do not create routes themselves.
- **Save access** commits the policy and signs the affected user out. A manager with Users & access editing may create and maintain their own subordinate accounts. The server checks the manager's grants and assignments against each child. It rejects self-editing, additional managers and grants outside the manager's scope. Only the system administrator can appoint a manager. If a manager loses access required by a child, the child cannot sign in until an administrator resolves the assignment.
- **My workspace** is the personal portal. The installed page supports a self-service password change that requires the current password. A forgotten password can be reset by an authorized manager in Edit access. Changing a web password ends that account's web sessions. There is no public signup, passwordless login or emailed password reset.

### Example assignments

| Person | Rights | Assignments |
| --- | --- | --- |
| Agent | WebRTC, campaign dialing, optionally interpreter, manual dialing and external numbers | One extension, one campaign and the queues that should ring |
| Forwarding customer | Forwarding View and Edit. Add Create to allow the first rule. Grant External numbers separately if required. | Only that customer's DID or extension |
| Shift lead | Live calls, call history, assigned campaign and contact views | Selected team extensions and campaigns. Add All calls only for workspace-wide supervision. |
| Billing reviewer | Balance and ledger view, rates view, history and export | Explicit numbers or workspace-wide history. Leave adjustment rights off. |

For unrelated customers, use separate workspaces. A number assignment governs source ownership and call reporting. A permitted destination can be an internal service outside the assigned list. A queue or routing object can reference other extensions. Trunk, IVR, audit, rate, balance and suppression rights are workspace-wide. Treat infrastructure editing, SIP secret changes, recording access and unrestricted external routing as privileged.

## Email verification

On the installed server, click **Users & access → Set up SMTP** as the system administrator. Use STARTTLS with your provider's submission port or implicit TLS with its TLS port. Set the sender and login. Save before turning on email codes. The form stores the SMTP password in the private SQLite database so the server can use it. The panel never returns that password. Protect the database and backups. Use the service environment for externally managed secrets.

| Variable | Purpose |
| --- | --- |
| `RELAY_SMTP_HOST` | Setting this selects service-managed SMTP and locks the browser editor |
| `RELAY_SMTP_PORT` | Defaults to 587 for STARTTLS or 465 for implicit TLS |
| `RELAY_SMTP_SECURITY` | `starttls` or `ssl` |
| `RELAY_SMTP_FROM` | Sender mailbox authorized at the provider |
| `RELAY_SMTP_USER` and `RELAY_SMTP_PASSWORD` | SMTP credentials when the relay requires them |

When using variables, restart the service. The executable reads its process environment. A file named `.env` is automatically used only by the included Compose setup. The configured indicator checks settings. It cannot establish that an inbox will receive mail. Test by enabling email codes on one controlled pilot user and signing in from a second profile. Keep the administrator session open during that check.

The server checks the password before requesting email delivery. Each code is valid for five minutes and up to five attempts. Successful verification consumes it. Starting a new challenge replaces the old one. A per-account cooldown limits resends. An unavailable mail service blocks a user who requires a code. A manager can independently disable that requirement. The original `admin` bootstrap account stays password-only. Restrict administration to a trusted network.

## Agent desk

Open `/agent.html` directly or use **Agent desk** in the workspace. Use HTTPS or localhost for microphone permission. Separate browser profiles are required when signing in as two different people on the same computer.

1. Select a campaign or Direct calls and choose inbound groups. Connect the phone. The connection initially pauses incoming work.
2. Select **Go ready**. In preview mode select **Next contact**, read the script and place the call, or skip it for one minute. In manual campaign mode, **Dial next** starts one eligible call immediately. In inbound mode the selected queues can deliver calls without an outbound campaign. Progressive mode requires **Start progressive**. It dials one eligible contact for the ready agent and can resume after wrap-up.
3. Use mute, keypad tones, hold or an internal transfer as appropriate. The interpreter requires an active two-party call, configured provider, assigned right and consent. A pause during a call takes effect after the current attempt.
4. End the attempt and select a disposition. Only campaign contacts have a mandatory disposition. A disconnected agent can sign in again to complete the pending result. Direct calls and ordinary inbound calls use call records instead.
5. For **Callback**, choose a future time in the browser's local zone and select personal or shared ownership. Busy and no-answer retry intervals of zero disable retries. The attempt limit applies to those retries. **Do not call** adds the exact number to the workspace suppression list. Standardize external numbers as +E.164 before import.
6. When no eligible contacts remain, the progressive desk waits while the agent is ready. Pause or disconnect to stop automatic work. The agent must be present. A closed campaign time window pauses progressive work. Resume when it opens.

The selection checks campaign and lead status, current time in the campaign zone, consent flag, callback ownership and due time, suppression and concurrent claims. It rechecks eligibility before placing a call. It cannot independently verify consent, infer a recipient's location or determine applicable calling rules. Validate your own calling policy before enabling any external route.

## Forwarding behavior

**Forwarding → Add forwarding** starts with an owned source number. A DID must already map to an inbound trunk and a normal destination. Assigning the DID to a portal user does not provision it at a carrier.

- Incoming DID traffic first passes the trunk and number checks. An active unconditional or scheduled rule overrides the normal destination. Outside the schedule the explicit closed destination wins, otherwise normal routing resumes.
- An extension can forward immediately or on busy, offline or no answer. Busy and rejected calls use the busy rule. A disabled rule restores normal routing. Follow Me lists ring internal devices in order, together, or with a rotating first choice.
- A single destination can be another service or a permitted carrier number. For a queue or IVR, set fallback on that service. A ring list or single extension can have a final fallback. A schedule uses local weekday and minute precision. An overnight period belongs to the day on which it starts.
- External forwarding requires the server switches, eligible outbound trunk, matched rate and available funds. Never enable paid forwarding until the destination and control permissions have been checked. The normal routing loop guard stops repeated destinations.

The forwarding design uses the documented routing behavior above. No authenticated DialClear settings have been imported or used to certify equivalence.

## Reference material

- [FusionPBX Users](https://docs.fusionpbx.com/en/latest/accounts/users.html), [Group Manager](https://docs.fusionpbx.com/en/latest/advanced/group_manager.html), [Follow Me](https://docs.fusionpbx.com/en/latest/applications/follow_me.html)
- [MagnusBilling repository](https://github.com/magnussolution/magnusbilling), [group administration controller](https://github.com/magnussolution/magnusbilling/blob/source/protected/controllers/GroupUserController.php), [group-module model](https://github.com/magnussolution/magnusbilling/blob/source/protected/models/GroupModule.php), [permissions guide](https://wiki.magnusbilling.org/_/downloads/en/source/pdf/#page=48)
- [VICIdial documentation](https://vicidial.org/docs/), [agent API](https://vicidial.org/docs/AGENT_API.txt), [statuses](https://vicidial.org/docs/VICIDIAL_statuses.txt), [pause codes](https://vicidial.org/docs/VICIDIAL_PAUSE_CODES.txt), [multi-campaign behavior](https://vicidial.org/docs/AGENT_MULTI-CAMPAIGN_DIALING.txt)
- [OWASP authorization guidance](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html) and [authentication factor guidance](https://cheatsheetseries.owasp.org/cheatsheets/Multifactor_Authentication_Cheat_Sheet.html)
