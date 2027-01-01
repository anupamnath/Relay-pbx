# Operating the pilot

## Boundaries and ports

A single Linux process owns the SQLite database, SIP dialogs, active calls and the media clock. There is no shared-state cluster. Use an isolated test environment. Review all service files and use a dedicated unprivileged account with a private data directory.

| Endpoint | Default | Access |
| --- | --- | --- |
| HTTP and WebSocket | 127.0.0.1 TCP 8080 | Local browser or a trusted reverse proxy |
| Registrar and SIP user agent | 127.0.0.1 UDP 5060 | Trusted private phones or a controlled SBC |
| SIP media | Even UDP ports 24000 to 24254 | One socket per SIP leg. Peer address and announced port must match. |
| Browser media | Host ICE candidates, dynamic UDP ports | Reachable private network. No built-in TURN server. |
| Interpreter | Outbound WSS over TCP 443 by default | Only when configured and explicitly started |

SIP and RTP are IPv4. For untrusted peers, terminate SIP TLS, SRTP, topology hiding and authentication at an independently reviewed session border controller. Do not publish this pilot as an open registrar. A carrier using different signaling and RTP networks may require explicit media CIDRs. There is no symmetric RTP learning, IPv6 SIP, carrier registration, TLS registrar, RTCP reporting, transcoding for proprietary desk-phone codecs or general NAT traversal. WebRTC media terminates at the PBX.

## Environment

Use process variables or an environment file passed by your service manager. The admin password is initialized only when creating the database. Choose a unique password before starting unattended, so a random value is not printed in service logs. Remove the bootstrap password from the environment once initialized. Changing that variable does not reset an existing database.

| Variable | Default | Purpose |
| --- | --- | --- |
| RELAY_ADMIN_PASSWORD | Generated on first run | Set before first launch if running as a service |
| RELAY_DATA | data next to runtime | SQLite, WAV recordings, voicemail and prompts |
| RELAY_IP | 127.0.0.1 | Address announced in SIP and SDP |
| RELAY_BIND | Same as RELAY_IP | Local SIP and RTP IPv4 interface |
| RELAY_HTTP_BIND / RELAY_HTTP_PORT | 127.0.0.1 / 8080 | Panel listener |
| RELAY_ORIGIN | Unset | Exact HTTPS origin allowed behind a proxy, no trailing slash. Enables secure cookies. |
| RELAY_SIP_PORT | 5060 | Signaling port |
| RELAY_RTP | 24000 | First of 128 even RTP ports |
| RELAY_MAX_CALLS | 32 | Admission limit, no load guarantee |
| RELAY_STUN | Unset | Optional STUN URI for server ICE gathering. The browser uses host candidates. |
| RELAY_LEGACY_MD5 | 0 | Compatibility mode for older digest clients |
| RELAY_PSTN | 0 | Master switch for paid outbound routes |
| RELAY_PAID_FORWARD | 0 | Additional permission to send a carrier-originated call back out to a paid destination |
| RELAY_PAID_LIMIT | 3600 | Cap per paid call in seconds, 60 to 3600 |
| RELAY_CARRIER_MEDIA | Empty | Comma-separated, exact carrier media networks to allow in SDP |
| RELAY_TRANSLATE_KEY / RELAY_TRANSLATE_URL | Disabled / default service | See the interpreter guide |

Legacy SIP digest compatibility requires both setting RELAY_LEGACY_MD5=1 and creating or resetting each relevant extension password while enabled. SHA-256 remains available. Prefer SHA-256. A stored SIP digest is a sensitive authentication credential. Never copy the database into a web directory. Plain SIP cannot provide confidential media. Use isolated endpoints and encrypted network transport.

### Reverse proxy and WebRTC

Set RELAY_ORIGIN to the exact site origin and keep the backend on loopback. Use an HTTPS proxy that preserves Host and upgrades WebSockets. A sample Caddy configuration is included under ops. The browser needs an authenticated secure origin or localhost for microphone access. A reverse proxy carries signaling only. Keep UDP media reachable through the private network. Restrict the server's outbound network destinations, including ICE candidates, to the intended networks and provider. The PBX must be able to enumerate its local interfaces to gather WebRTC candidates.

## Trunks and billing

1. Start with an IP-authenticated, pre-authorized test peer. Create a trunk using the exact signaling IPv4 address and source port, and a verified originating number. Enable only needed directions.
2. For inbound calls, assign the exact Request-URI number received from the carrier to this trunk and choose the internal destination. The peer source tuple and enabled DID must both match. A DID may be assigned to only one workspace. Inbound trust is independent of the outbound master switch.
3. Test a short internal route with both phones registered. Keep numbers consistent. An unconditional or scheduled rule can override an inbound DID's destination. An internal extension can additionally fall back on busy, offline or no answer. Schedules use local hours and minutes. Overnight periods use the starting weekday.
4. For outbound calls, create an explicit rate, for example prefix +1, USD 0.018 per minute, 6-second rounding. Only numbers in +E.164 form use the carrier route. There is no implicit catch-all. Longest enabled prefix selects one trunk.
5. Add a test balance or a postpaid credit limit to the workspace. Enable outbound permission for the calling extension, enable the trunk for outbound and explicitly set RELAY_PSTN=1 when ready. Carrier calls may cost money. Leave RELAY_PAID_FORWARD=0 unless deliberately testing external forwarding.
6. A paid call reserves credit up to its maximum affordable duration and time cap. Use a smaller RELAY_PAID_LIMIT to leave capacity for other calls. An unconnected attempt releases its reservation. A connected call rounds elapsed seconds upward to the billing increment, then rounds once to a micro-dollar. The ledger and CDR settle in one SQLite transaction. Example: 61 seconds at USD 0.018 with 6-second increments is charged as 66 seconds, USD 0.0198.
7. Test insufficient credit, restricted numbers, and a dropped or unanswered call against a lab peer before any real carrier trial. Reconcile records with the carrier independently. On process restart unfinished reservations are released and flagged for manual review. There is no automatic crash-time charge reconstruction.

Each workspace has its own users and policy assignments. The administrator can access all workspaces. A connected WebRTC phone takes precedence over the extension's SIP registration. Use one active SIP registration per extension.

Read [Workflows and permissions](WORKFLOWS.md) for the browser login migration, SMTP settings, one-time codes, grants, campaign selection and supervisor controls. Campaign calls can begin automatically in progressive mode after a connected agent explicitly starts it. Keep external access off during testing.

## Local runtime and maintenance

The binary and source builds use separate data directories unless RELAY_DATA points both to the same path. Never run two instances against one directory. Stop the service before a complete backup. Copy the directory including the SQLite file, WAL files if present, greeting files and WAVs into encrypted storage with restricted access. Test a restore on an isolated host with paid routes disabled. Restarting drops active calls and browser sessions and requires endpoints to register again. There is no automatic pruning or encryption at rest.

If you need to reset the administrator password, stop the server, back up the data, and run the following from the source directory with the same absolute RELAY_DATA path. This operation works with Python 3.11 or later and uses only the standard library.

```sh
RELAY_DATA=/absolute/path/to/data python3 ops/reset_admin.py
```

### Linux service

The template in ops/relay-pbx.service assumes the extracted binary folder is at /opt/relay-pbx. Create a dedicated relaypbx system account and group. Keep the program root-owned. Prepare /etc/relay-pbx.env from .env.example with a unique initial password, owned by root with mode 0600. Configure the origin and private interface for your network. The service uses /var/lib/relay-pbx. To keep previously created data, stop the test process first and move a verified copy into the service directory with the service account's ownership. Install the service template under /etc/systemd/system/, run `systemctl daemon-reload`, then `systemctl enable --now relay-pbx`. Verify with `systemctl status relay-pbx`. Remove the bootstrap password after the initial start. Review service logs privately.

### Docker option for a Linux host

Run from the source directory. Prepare .env locally with an initial admin password, private addressing and permissions such as 0600. This example uses Linux host networking and a named state volume. The default interface is loopback. Do not use the service and container on the same ports.

```sh
cp .env.example .env
chmod 600 .env
# Edit .env now and configure RELAY_ADMIN_PASSWORD.
docker compose build
docker compose run --rm relay --self-test
docker compose up -d
docker compose ps
```

### Rebuild the native library or executable

The shipped shared library is built from the source in native/. With Blood 0.0.28 and Clang 19 plus lld available on PATH, run `bash native/build.sh`, then `bash start.sh --self-test`. The native build is independent of Python. For a frozen binary, install requirements.lock and PyInstaller 6.22.3 in a Python 3.13 virtual environment, then run `PYTHON=.venv/bin/python bash build-linux.sh`. The resulting binary needs its adjacent _internal folder. Run `dist/relay-pbx/relay-pbx --self-test` before copying it.

### Troubleshooting

| Symptom | Check |
| --- | --- |
| 401 repeats | Verify extension, realm, password and digest support. The initial challenge is expected. |
| 403 for a paid number | Check permission, the two outbound switches, consent and suppression settings. |
| 480 or no ringing | Check registration, agent pause, DND, target routing, available credit and timeout. |
| 488 | Offer RTP/AVP with PCMU or PCMA and a usable port. |
| Silent SIP call | Verify the IP and UDP port in SDP are reachable exactly as offered and the SIP peer is authorized. |
| Browser connection stays pending | Check microphone permission, origin, interface discovery, TLS, WebSocket upgrade and peer UDP reachability. |
| Port busy | Stop the other server or set distinct ports. Use a separate database as well. |
| Credentials lost | Restore a trusted backup or run the offline password reset tool above. |
