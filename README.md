<div align="center">

<img src="web/brand.svg" alt="Relay PBX logo" width="88">

# Relay PBX

**One open platform for business telephony, contact centers, call forwarding and voice intelligence.**

[![Self-test](https://github.com/anupamnath/Relay-pbx/actions/workflows/ci.yml/badge.svg)](https://github.com/anupamnath/Relay-pbx/actions/workflows/ci.yml)
[![License: GPLv3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)
[![Release](https://img.shields.io/badge/version-0.4-166c50)](docs/SCOPE.md)
[![Deployment](https://img.shields.io/badge/deployment-Linux%20x86%E2%80%9364-334155)](docs/DEPLOYMENT.md)
[![Status](https://img.shields.io/badge/status-private%20pilot-amber)](docs/SCOPE.md)

[**Set up forwarding from start to finish, with screenshots**](docs/FORWARDING-SETUP.md)

[Quick start](#quick-start) · [How it works](#how-relay-works) · [Tutorials](#tutorials) · [Roadmap](ROADMAP.md) · [Contribute](CONTRIBUTING.md)

> **Every connection matters. Build the bridge, not the barriers.**
>
> If Relay PBX helps you bring people closer, give this repository a ⭐ and help shape the future of open communications.

</div>

## What is Relay PBX?

Relay PBX is an independent, self-hosted phone system that brings together day-to-day PBX administration, a browser-based agent desk, routing and forwarding, and a pilot billing ledger in one application. It is designed for developers, VoIP engineers, small businesses and contact-center operators who want to understand and extend their own communications infrastructure.

Instead of maintaining a separate administrative panel for every task, create isolated workspaces, assign extensions to individual users, route incoming numbers, manage agents and review calls from one console. Relay has its own SIP and media engine; it does not require a running Asterisk, FreeSWITCH, MagnusBilling or VICIdial instance.

> [!IMPORTANT]
> **Version 0.4 is a private-network pilot, not a production-certified carrier platform.** SIP signaling uses UDP and desk-phone media uses unencrypted RTP. Start on loopback or a trusted, isolated network. Do not expose the SIP or HTTP listener to the public internet, use emergency numbers, or rely on this release for unattended production traffic or real-money settlement. See [security boundaries](docs/OPERATIONS.md) and [implementation scope](docs/SCOPE.md).

## Customer forwarding portal

[Configure customer accounts, campaigns, targets and DV.net](docs/CUSTOMERS.md). Forwarding customers land on their own dashboard after signing in. Administrators use **Users & access → Customer accounts** to assign TFNs and gateways or post a manual credit.

## The platform at a glance

| Module | What you can do today |
| --- | --- |
| Workspaces & access | Separate tenants, named email accounts, assign a browser extension, granular permissions and resource scopes, constrained delegation, optional SMTP email codes |
| SIP & WebRTC | Register compatible private-network SIP endpoints, use the separate browser softphone, internal calls, G.711 media, hold, transfer, voicemail, conferences and optional WAV recording |
| Inbound routing | Configure authorized IP-authenticated trunks, map exact DID or toll-free numbers to extensions, queues or IVRs, use DTMF menus and fallbacks |
| Forwarding | Dedicated routes and groups, priority/round-robin failover, IP-to-IP ingress rules, bulk DID and forwarding controls, assigned customer routes, schedules, capacity and forwarding CDRs |
| Contact center | Agent ready/pause, inbound group selection, manual/preview/progressive dialing, dispositions, callbacks, suppression and consent flags |
| Pilot billing | Workspace credit and balance, longest-prefix rate selection, reservations, rounded charging, call detail records and CSV export |
| Voice interpreter | Optional native realtime audio translation or configurable STT → GPT/Claude/OpenCode-compatible LLM → TTS pipeline, captions and direct-audio fallback; consent required |
| Administration | Web console, agent roster, basic call history, live call control, audit events and SQLite-backed settings |

The design learns from the workflows of FusionPBX, MagnusBilling and VICIdial, while keeping forwarding in its own dedicated module. It does not include those products or promise feature parity with them or DialClear. See the [reference comparison](docs/WORKFLOWS.md).

## How Relay works

The switch handles signaling and media, while the web application manages configuration and authorized user actions.

```mermaid
flowchart TD
    Admin["Administrator or delegated manager"] --> Console["Web console"]
    Agent["Agent browser — WebRTC"] <-->|HTTPS / WebSocket signaling| Console
    Console --> API["HTTP API and access policies"]
    API --> DB[("SQLite: workspaces, users, routing, CDRs")]
    API --> Engine["Async SIP and call engine"]
    Carrier["Authorized carrier / lab SIP peer"] <-->|SIP / RTP over trusted network| Engine
    Phone["SIP extensions"] <-->|SIP / RTP| Engine
    Agent <-->|WebRTC audio| Engine
    Engine --> Native["Blood native media helpers"]
    Engine --> Routes["DID, IVR, queue and forwarding resolver"]
    Routes --> DB
    Engine --> Billing["Credit reservation and call settlement"]
    Billing --> DB
    Engine -. optional consent-based audio .-> AI["Live translation provider"]
```

### Inbound call journey

```mermaid
flowchart TD
    A["Incoming SIP INVITE"] --> B{"Authorized trunk and exact DID?"}
    B -- No --> Reject["Reject the call"]
    B -- Yes --> C["Resolve workspace and DID route"]
    C --> F{"Active DID forwarding rule?"}
    F -- Yes --> T["Forwarding destination"]
    F -- No --> D["Normal DID destination"]
    T --> R{"Destination type"}
    D --> R
    R -- IVR --> I["Play prompt and receive DTMF"]
    I --> R
    R -- Queue --> Q["Select available eligible member"]
    R -- Extension --> E["Ring assigned SIP or WebRTC line"]
    Q --> E
    E --> Answer{"Answered?"}
    Answer -- Yes --> Connect["Bridge audio and apply permitted call controls"]
    Answer -- No --> Fallback["Applicable fallback / forwarding / voicemail"]
    Fallback --> End["End call"]
    Connect --> End
    End --> CDR["Write CDR and settle any rated carrier charge"]
```

A portal user is not the same thing as a SIP extension or a purchased telephone number. An extension is assigned to a user for browser calling; a DID is provisioned separately at a carrier, then mapped to a routing destination at Relay. Queue membership and the user's allowed group assignments both matter.

**Example:** one inbound DID → IVR 500 → press 1 → queue 600 → available extension 101 or 102 → CDR. The current queue strategies are ordered, rotating (round-robin) and simultaneous. Longest-idle dispatch is now available as an additional queue strategy.

## Quick start

### Option A — Linux source installation

Requirements: Linux x86-64, Python 3.12 or 3.13 with venv and pip, and glibc 2.36+ for the included native library.

```bash
git clone https://github.com/anupamnath/Relay-pbx.git
cd Relay-pbx
bash start.sh --self-test
bash start.sh
```

Open [http://127.0.0.1:8080](http://127.0.0.1:8080) on the host. On a fresh interactive start, Relay prints an initial administrator password once. The administrator login is `admin` in workspace `main`. Store that password securely.

The self-test uses temporary data and local test calls. It does not need carrier credentials.

### Option B — Docker Compose on Linux

Requires Docker Engine with Compose v2. Use the supplied environment template, edit the initial password locally, and retain loopback defaults for the first test.

```bash
cp .env.example .env
chmod 600 .env
# Edit .env: set a unique RELAY_ADMIN_PASSWORD before unattended startup.
docker compose build
docker compose run --rm relay --self-test
docker compose up -d
docker compose ps
```

The container uses Linux host networking and a persistent state volume. Docker startup on a real VPS must be validated separately. Do not run the source and container simultaneously on the same ports.

### Option C — Remote private test server

Use an SSH tunnel for the management UI while keeping the server bound to loopback:

```bash
ssh -N -L 8080:127.0.0.1:8080 operator@YOUR_LINUX_HOST
```

Then open the same local URL. The tunnel does not carry SIP or WebRTC UDP media; arrange a reachable trusted LAN or VPN for actual calls. Follow the [deployment tutorial](docs/DEPLOYMENT.md) before configuring remote phones.

## Tutorials

| Guide | Follow it to… |
| --- | --- |
| [Deployment on Linux, Docker and systemd](docs/DEPLOYMENT.md) | Install, run, configure a private network, verify, maintain and back up |
| [First call and complete call-center walkthrough](docs/TUTORIALS.md) | Assign users and extensions, test WebRTC/SIP, create queues and IVRs, route DID/TFN, forward calls and configure the agent desk |
| [Full original quick-start guide](docs/QUICKSTART.md) | Use the packaged binary, source runtime and initial pilot examples |
| [Accounts, permissions and workflows](docs/WORKFLOWS.md) | Configure email verification, delegation, scope, callbacks and forwarding |
| [Operations and troubleshooting](docs/OPERATIONS.md) | Understand ports, SIP/media constraints, rated calls, backups, configuration and recovery |
| [Forwarding and IP routes](docs/FORWARDING.md) | Configure IP-to-IP forwarding, multiple routes/groups and customer assignments |
| [Live interpreter setup](docs/INTERPRETER.md) | Connect an optional translation provider and test consented calls |
| [Implementation scope and tests](docs/SCOPE.md) | Understand the architecture, coverage and missing functionality |
| [Source and third-party dependencies](docs/SOURCES.md) | Rebuild the native library and preserve required attribution |

## Technology and repository layout

| Component | Purpose |
| --- | --- |
| Python 3.12 / 3.13, asyncio, aiohttp | Application, SIP signaling, WebSocket API and cooperative call engine |
| aiortc / PyAV | Browser WebRTC and audio handling |
| Blood | Native packet bounds, sequence arithmetic, media mixing and rating helpers |
| SQLite | Configuration, authentication state, ledger and call records |
| HTML, CSS, JavaScript | Operator console and browser agent desk |

```text
Relay-pbx/
├── main.py, server.py      Entry point, HTTP API and panel
├── sip.py, switch.py       SIP signaling, routing and media clock
├── store.py, access.py     Data model, roles and authentication
├── dialer.py, media.py     Contact-center logic and audio
├── native/                Blood source + Linux x86-64 native library
├── web/                   Operator console and agent desk
├── ops/                   Service, proxy and maintenance examples
├── tests/                 Isolated regression tests
├── docs/                  Deployment, tutorials and architecture
├── legal/                 Third-party licenses and notices
├── Dockerfile
└── compose.yaml
```

## Project status and roadmap

The aim is a transparent, extensible communications stack — not an overnight replacement for mature production PBXs. The current release has an automated local suite covering SIP, WebRTC, inbound routing, billing, permissions, forwarding and dialer flows. See the [repository verification](docs/VERIFICATION.md), [test record](docs/TEST-RESULTS.txt) and [scope](docs/SCOPE.md). Real carrier interoperability, public NAT traversal, hardware microphone quality, sustained load, security and billing reconciliation still require validation.

Next priorities include:

- Longest-idle queue strategy and more sophisticated agent selection.
- SIP security, SBC integration, TURN/NAT resilience and improved media handling.
- Responsive frontend refinements, automated browser tests and wider interoperability.
- Carrier failover, more robust billing, observability and disaster recovery.

The full [roadmap](ROADMAP.md) separates implemented features from proposed work.

## Join the project

Relay PBX welcomes contributions from VoIP engineers, developers, testers, technical writers and operators. Small reproducible bug reports and tutorial improvements are just as valuable as new modules.

1. Read [CONTRIBUTING.md](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md).
2. Open an [issue](https://github.com/anupamnath/Relay-pbx/issues) with a sanitized example or propose an improvement.
3. Fork the repository, make a focused change, run the local test suite and submit a pull request.
4. Share your feedback and help review another contributor's work.

For potential vulnerabilities, please follow [SECURITY.md](SECURITY.md) rather than posting exploit details publicly.

## License and acknowledgments

Relay PBX's original project code and documentation are released under the repository's [GNU General Public License v3.0](LICENSE) (GPL-3.0-only). Vendored components and their assets retain their own licenses; see [NOTICE](NOTICE), [legal/](legal/) and [dependency sources](docs/SOURCES.md). This license does not imply any endorsement by the upstream projects.

Thanks to the Blood, Blood P2P, Blood Browser, aiortc, aiohttp, PyAV, Lucide and Inter communities, and the open telephony projects that informed the design.

---

<div align="center">

**Built for the people who keep the world connected.**

[⭐ Star Relay PBX](https://github.com/anupamnath/Relay-pbx) · [Report an issue](https://github.com/anupamnath/Relay-pbx/issues/new/choose) · [Contribute](CONTRIBUTING.md)

</div>
