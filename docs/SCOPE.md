# Implementation and test scope

Relay 0.3 is a private-network pilot. It combines common tasks from PBX, billing, dialer and forwarding products. It is not a complete replacement for FusionPBX, MagnusBilling, VICIdial or ViciBox. The project contains an independent call engine, not a fork of those applications or an installation ISO.

| Area | Implemented | Outside this release |
| --- | --- | --- |
| Signaling and media | Authenticated SIP registration, basic incoming and outgoing dialogs, cancellation, hold by re-INVITE, BYE, RTP G.711 A-law and µ-law, telephone events, SIP INFO input and browser WebRTC | Full RFC coverage, SIP TLS, SRTP for desk phones, presence/BLF, SIP REFER, session timers, fax, video and general SDP negotiation |
| PBX | Workspace-scoped numbers, IVR menus with uploaded prompts, voicemail, WAV recordings, hold, panel transfer to an available extension, rooms up to eight participants | Attended transfer, parking, provisioning, voicemail-to-email, recording retention policies, voicemail PIN retrieval and conference moderation |
| Routing | Trusted IP trunks, exact DID matching, minute-based forwarding, fallback and internal ring lists, prefix rates, loop checks, ordered, simultaneous, longest-idle or rotating queues; dedicated IP routes, source IP/port and prefix authorization, route groups, capacity and bulk assignment | Trunk digest registration, redundant trunk failover, carrier number inventory, arbitrary dialplan scripting and holiday calendars |
| Contact center | Separate agent desk, group selection, agent state, manual, preview and progressive calling, CSV, due callbacks, retries, time windows, dispositions, contact locks, suppression and scripts | Predictive pacing, unattended dialing, skills routing, supervisor coaching, quality scoring, compliance automation and CRM integration |
| Billing | Per-workspace prepaid balance and credit line, manual ledger entries, micro-USD rating with blocks, reservations, charged call records, CSV export | Subscription billing, payment collection, fiscal invoices, taxation, resellers, least-cost comparison across carriers, multiple currencies and accounting-grade reconciliation |
| Administration | Global administrator, named portal accounts, constrained delegation, module and resource rights, email codes via SMTP, password changes, audit and SQLite | Enterprise SSO, passkeys, administrator MFA, high availability, replication and independent security review |
| Interpretation | Two native translation sessions or configurable STT/LLM/TTS pipeline, live caption output and direct-audio fallback | Offline language models, verified provider results, conference interpretation, speaker cloning and quality guarantees |

The main dashboard counts completed calls including voicemail in its answer rate and averages answered durations. The live counter is separate. Live timers start at call setup. Internal traffic shares the inbound series when present. Dashboard data is calculated from the latest 10,000 visible CDRs. The permission-filtered CSV export includes up to 100,000 records. The sample site uses an isolated data adapter, with no carrier, balance, microphone, database or translation service.

## Architecture

| File | Responsibility |
| --- | --- |
| main.py and server.py | Startup, self-tests, panel sessions, HTTP API, call controls and browser signaling |
| access.py | Workspace policies, portal users, email verification, SMTP and delegation checks |
| dialer.py | Agent state, consent and suppression checks, claims, callbacks, pacing and wrap-up |
| sip.py | Registrar, two-leg SIP signaling, SDP selection and per-leg RTP sockets |
| switch.py | Call state, destination resolution, conferences, media clock, recording and charge settlement |
| media.py | Browser audio, frame buffers, native ABI, interpreter streams and resampling |
| routing.py and providers.py | Forwarding policy and provider profile validation |
| store.py | SQLite configuration, credential records, balances, reservations, audit and CDRs |
| native/switchcore | Blood implementation of RTP payload bounds, sequence handling, mixed audio and rating |
| native/p2p_core | Pinned Blood P2P types, datagram classifier and serial arithmetic used by the native library |
| web/ | Shared responsive HTML, JavaScript, CSS and locally served assets |

Audio is processed on a 20 ms clock in a single asyncio process. It is intended for functional evaluation. Calls and endpoints are held in memory. The default limit of 32 is a guardrail, not a measured capacity. Congestion, packet reordering, thread stalls and disk pressure can degrade audio. The receiver rejects late and duplicate sequence numbers and uses bounded queues, without an adaptive jitter buffer. Endpoints must send media from the offered port and a trusted address. RTP inactivity does not end a call early. The engine enforces a paid time limit and a four-hour overall timeout. Rate changes affect future calls.

## Built-in checks

Run `./relay-pbx --self-test` or `bash start.sh --self-test`. All calls use loopback and temporary data. The tests include the following.

- A SIP caller authenticates, follows a forwarding rule and exchanges G.711 audio both ways across the proxy. The test checks sequence wrap, WAV output, BYE and release of occupied lines.
- An invalid password fails. Paid routing is denied by default. A loop is detected, and a canceled call tears down both sides.
- A lab carrier sends an inbound DID call. An outbound test reserves available credit, enforces a second-call limit, bills a connected call, releases the reservation and checks suppression.
- A caller sends a telephone event through the IVR, reaches a queue and transfers to a third extension. Separate tests exercise voicemail and a three-party room.
- An aiortc test peer sends WebRTC audio through a real local session to a SIP endpoint. Only ICE address discovery is fixed to loopback in the test harness. This does not validate public NAT traversal, real devices or microphone hardware.
- A mock streaming endpoint tests bidirectional interpretation routing and caption events.
- Campaign tests cover an actual progressive SIP call, disposition, pause-after-call, assignment, suppression, recovery and callback priority. Mail tests use a simulated SMTP transport. No delivery to an outside inbox is attempted.
- HTTP checks cover login, assets, credential filtering, administrator and agent roles, state refresh, workspace separation, CSV-related routes, contact disposition and unauthorized audio access.

Run `bash native/build.sh` with the pinned Blood compiler to run four additional native tests and rebuild. With the server running locally, `bash tests/blood-browser.sh` checks the rendered sign-in form with Blood Browser.

## Before a production deployment

Keep the existing PBX in service. Use a test DID and non-critical clients to verify each specific endpoint, inbound identity, cancellation, hold, DTMF and two-way audio. Test calls with your actual proxy, network and carrier. Conduct a private security review, load and loss tests, credential rotation, backup and restore drills, review of recording and call permission requirements, emergency routing design and a billing reconciliation trial. A full production migration requires additional implementation and validation.
