# Relay PBX 0.2

Relay is a standalone PBX for a private Linux pilot. The same browser panel manages the phone system, agents, call forwarding, interpreter and account balance. It does not depend on FreeSWITCH, Asterisk or any of the panels that inspired it.

**Start on loopback.** The SIP side uses plain UDP and unencrypted RTP. Keep it on a trusted LAN or an encrypted private network, with a firewall restricting signaling and media. Do not publish the SIP listener or the management port to the Internet. Do not use this build for emergency service, unattended production traffic or real-money settlement. It has not had an independent security or carrier interoperability review.

**Upgrading from 0.1** requires creating separate email accounts for browser callers. Keep an offline backup. See [Account setup, migration and reference comparisons](WORKFLOWS.md). Existing SIP phone credentials remain valid for SIP.

## Quick start on a Linux x86-64 machine

The prebuilt archive was tested on Debian 13 x86-64. Run as an ordinary user in a private writable directory. Keep the executable and its `_internal` folder together. The archive includes a runtime, the native library, the web panel, and a source copy in `source/`.

```sh
tar -xzf RelayPBX-0.2-linux-x86_64.tar.gz
cd relay-pbx
./relay-pbx --self-test
./relay-pbx
```

The first interactive start prints a generated password once. Save it in a password manager. The default workspace is **main**, and the administrator name is **admin**. The address is [http://127.0.0.1:8080](http://127.0.0.1:8080) on that machine. A fresh install has no extension passwords, live calls, campaign contacts, billing credit or carrier routes. Room **700** is available for testing.

If a Linux host reports a missing GLIBC version, use the source build in a current Debian 13 or Python 3.13 Linux environment. The bundled runtime targets Debian 13. A Debian 12 VPS can use the included Linux Docker setup with a Debian 13 userland. The Docker and service files are provided for deployment and have not been run against a VPS.

### From the repository or source ZIP

Use Linux x86-64 with Python 3.12 or 3.13, a working venv module and glibc 2.36 or newer for the included native library. Run these commands in the repository checkout or extracted source folder. The first launch downloads the Python wheels.

```sh
bash start.sh --self-test
bash start.sh
```

To select another Python interpreter, set `PYTHON=/path/to/python3.13` on the first run. The source and executable start a single process. Use only one process per database and port set. The process writes `data/` by default. Set `RELAY_DATA` to an absolute directory to use a different location. The executable reads process environment variables. It does not load a local .env file automatically.

### Access from your laptop

For a remote test host, keep the panel bound to loopback. For example, forward the panel from Windows PowerShell and open the same local URL in your browser.

```powershell
ssh -N -L 8080:127.0.0.1:8080 operator@YOUR_LINUX_HOST
```

This tunnel covers the panel and its WebSocket. WebRTC media needs its own UDP path. Use a trusted LAN or a VPN with a reachable peer address. The tunnel itself does not transport SIP or WebRTC media. Use a trusted HTTPS origin when the panel is accessed directly over a network.

## Place the first call

1. In **Extensions**, create extension **101** and **102**. Give each a different password of at least 12 printable ASCII characters. Keep outbound calling and recording off.
2. Under **Users & access**, create two email accounts. Use the Agent preset, assign each a different WebRTC extension and set a separate portal password. Leave email codes off until SMTP is configured.
3. On the PBX machine, open two browser profiles, one for each user. Sign in with workspace **main**, email and portal password. Open **Agent desk**, choose Direct calls and select **Connect phone**, then **Go ready**. Use headphones. The microphone track stays open while connected. Disconnect when finished.
4. From **101**, dial **102**, press **Call**, and answer in the second window. Check audio both ways. In **Live calls**, open the three-dot menu to hold, resume, transfer or end the call. Unanswered extensions can take voicemail after the beep. Press # or hang up to finish.
5. Check **Call history** for the completed call. As the admin, export the call detail records (CDRs) or review the ledger. The health test uses temporary accounts and never provisions real extensions.

### SIP softphone test

For two SIP phones on a private network, set the announced and bind addresses to the server's reachable private IPv4 address before starting. Keep the HTTP listener on localhost.

```sh
RELAY_BIND=10.10.0.5 RELAY_IP=10.10.0.5 ./relay-pbx
```

Use your actual private address. In a client such as MicroSIP, use the server IP and port 5060, transport UDP, the extension as user and login, and its password. Use **main.relay** as SIP domain with the PBX IP as outbound proxy, or use the PBX IP for the main workspace. Additional workspaces use **workspace-id.relay** as the request domain. Offer PCMU or PCMA at 8 kHz and telephone-event for DTMF. Set the digest algorithm to SHA-256 if selectable. For a legacy client requiring MD5, see the compatibility notes in [Operations](OPERATIONS.md). No commercial softphone or external carrier was exercised in the tests.

## Configure a small call center

| Section | Working example |
| --- | --- |
| Extensions | Create 101, 102 and 103. The device column shows where each line is registered. |
| Queues | Add 600 with members `101,102`, round-robin distribution, a 45-second timeout and fallback 103. Ordered and simultaneous ringing are also available. |
| Call routing | Create IVR 500. Use `1=600,2=103` and upload a PCM WAV. Dial 500 and press 1 to reach the queue. Without an upload the menu plays a short beep. |
| Forwarding | Add an unconditional rule from 104 to 600, or forward an extension on busy, offline, no answer or a local-time schedule. Test both paths and avoid loops. |
| Conferences | Dial 700 from two phones to test mix-minus audio. Up to eight callers can join the same room per workspace. Rooms have no PIN. |
| Phone numbers | After validating the trunk in a lab, map an exact carrier DID to 500 or an extension. |
| Campaigns | Create a campaign and a contact or import `../ops/contacts.csv`. Assign the campaign to an agent. In **Agent desk**, connect, go ready and select **Next contact** in preview mode. Review the script and consent, call, and save an outcome. Due callbacks come first. |
| Billing & rates | Start with an internal test credit, a verified trunk and a rate prefix. The ledger tracks manual entries and connected carrier charges. |
| Interpreter | Select the connected call and both languages. Confirm both participants consent before starting. See [Interpreter setup](INTERPRETER.md). |

## What is included

- [Workflows and permissions](WORKFLOWS.md) covers user administration, SMTP, campaigns, forwarding and differences from the reference products.
- [Operations](OPERATIONS.md) covers network setup, trunk routing, security assumptions, backups, Docker, systemd and rebuilding.
- [Interpreter setup](INTERPRETER.md) describes the server-side speech model, audio paths, configuration and validation.
- [Scope and tests](SCOPE.md) lists the implementation, limitations and test procedure for each component.
- [Source and dependency notes](SOURCES.md) identify the three Blood projects and other components.

The separate hosted preview, when available, is a demonstration with fictional records. It never connects to your installed server. Your installed panel and server share the same origin and save settings to SQLite.
