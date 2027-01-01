# Deploy Relay PBX 0.2

This tutorial is for a **private Linux pilot on x86-64**. Keep live carrier traffic on your current proven PBX. Do not expose the pilot directly to the public Internet or route emergency calls through it.

## 1. Prepare a Linux test host

Use an ordinary unprivileged account, preferably on a fresh Debian 13 or equivalent current Linux VM. For source deployment, you need x86-64, glibc 2.36 or later, Python 3.12 or 3.13, venv and Git. On Debian 13:

```bash
sudo apt update
sudo apt install git python3 python3-venv ca-certificates
git clone https://github.com/anupamnath/Relay-pbx.git
cd Relay-pbx
python3 --version
bash start.sh --self-test
```

If your distribution supplies only Python 3.11, use a supported Python 3.12/3.13 installation or the Docker option. The native module shipped in the repository targets Linux x86-64. Use [SOURCES.md](SOURCES.md) for rebuilding rather than copying arbitrary shared libraries.

## 2. Start on loopback

```bash
bash start.sh
```

The first interactive start prints a random bootstrap password once. Sign in to [http://127.0.0.1:8080](http://127.0.0.1:8080) with workspace `main`, username `admin` and that password. Protect the local data directory created by the process. Do not paste the password into an issue or chat. To stop the foreground process, press Ctrl+C after ending test calls.

From a laptop, connect via an SSH tunnel:

```bash
ssh -N -L 8080:127.0.0.1:8080 operator@YOUR_LINUX_HOST
```

This provides access to HTTP and WebSocket signaling, not the UDP media path. Do not mistake the presence of the UI for an end-to-end voice test.

## 3. Configure a trusted test network

For actual SIP calls, use your server's real **private** IPv4 address as an announced and listening address. For example, only if your host actually owns `10.10.0.5`:

```bash
RELAY_BIND=10.10.0.5 RELAY_IP=10.10.0.5 bash start.sh
```

Before changing addresses, enforce firewall restrictions to the specific trusted devices or VPN. Keep HTTP on loopback. If using a reverse proxy on your private network, use HTTPS with a trusted certificate, WebSocket upgrades and exact `RELAY_ORIGIN`. See `ops/Caddyfile.example`. The browser requires a secure origin (localhost is allowed for local testing) to access its microphone.

| Purpose | Default | Notes |
| --- | --- | --- |
| Console and WebSocket | TCP 8080 on loopback | Restrict to localhost/approved private proxy |
| SIP | UDP 5060 | Limit to authorized trusted peers |
| SIP RTP | Even UDP 24000–24254 | Restrict to intended media endpoints |
| WebRTC ICE | Dynamic UDP | Requires reachable private candidates; no built-in TURN |
| Interpreter | Outbound WSS TCP 443 | Only if configured and consented |

For a full description of addressing and network constraints, see [OPERATIONS.md](OPERATIONS.md).

## 4. Docker Compose (alternative)

On a Linux host with Docker Engine and Compose v2 installed:

```bash
git clone https://github.com/anupamnath/Relay-pbx.git
cd Relay-pbx
cp .env.example .env
chmod 600 .env
```

Edit `.env` locally. Set an independent strong bootstrap password, keep HTTP and SIP on localhost until the private interface is configured, and leave paid routes disabled. Do not commit the file. Then:

```bash
docker compose config --quiet
docker compose build
docker compose run --rm relay --self-test
docker compose up -d
docker compose ps
```

Keep the administrator password out of logs and remove the bootstrap variable from the environment after initialization; the database retains the account. The Compose file uses host networking and the named state volume. Stop the service with `docker compose stop`. Do not delete the state volume unless you intentionally want to erase all stored settings and recordings. The Docker path needs an actual Linux host validation.

## 5. Optional Linux service for a built binary

For the frozen runtime, the provided template assumes the complete executable distribution lives in `/opt/relay-pbx` (with its adjacent `_internal/` directory). A source checkout is not the frozen distribution. Build it with the pinned toolchain as described in [OPERATIONS.md](OPERATIONS.md), or use your separately saved Linux archive.

After verifying the executable with `./relay-pbx --self-test`, create a dedicated non-login service account and install the template:

```bash
sudo useradd --system --user-group --no-create-home --shell /usr/sbin/nologin relaypbx
sudo install -m 0600 -o root -g root .env.example /etc/relay-pbx.env
sudoedit /etc/relay-pbx.env
# Set RELAY_ADMIN_PASSWORD and the intended private network values.
sudo install -m 0644 ops/relay-pbx.service /etc/systemd/system/relay-pbx.service
sudo systemctl daemon-reload
sudo systemctl enable --now relay-pbx
sudo systemctl status relay-pbx
```

Skip the account creation if it already exists. Ensure application files are root-owned and executable/readable to the service account. The template manages `/var/lib/relay-pbx` with mode 0700. Remove the bootstrap password from the environment after successful setup. If the service fails, inspect sanitized logs privately with `journalctl -u relay-pbx`. Do not run two instances on the same ports or data directory.

## 6. Deployment verification

Before configuring any real carrier routing:

- Run the isolated self-test and confirm every test passes.
- Check the admin console is accessible through the intended private path only.
- Follow [the first-call tutorial](TUTORIALS.md) using two test users and extensions.
- Verify separate accounts, tenant and resource isolation, actual two-way audio, hang-up and CDR.
- Test forwarding, no-answer fallback, queue membership, pause and wrap-up behavior.
- Check stop/start, encrypted backup storage and restore on an isolated copy.
- Validate carrier features with an authorized lab peer, never an unsolicited call or emergency number.

A successful login or automated integration suite does not establish production readiness. See [scope and limitations](SCOPE.md).

## 7. Back up, restore and update

Stop the PBX gracefully with no active calls before copying the complete `RELAY_DATA` directory. Include SQLite side files, recordings, voicemail and prompt data. Store backups in encrypted, access-controlled storage off the host. Do not add them to Git.

For an update, preserve the original executable/source and offline database backup. Test on a copy using separate data and ports before changing the active service. The [migration notes](WORKFLOWS.md) describe the 0.1 → 0.2 account changes. For recovery, use the original compatible executable and a complete backup; avoid running two servers against one database.

## 8. Troubleshooting

| Issue | First checks |
| --- | --- |
| Dependency install fails | Supported Python, venv/pip, x86-64, glibc version, pinned wheels |
| Admin page unavailable | Listener port, foreground/service logs, SSH tunnel or local proxy |
| SIP registration repeatedly rejected | Correct realm, extension credentials and supported digest |
| No or one-way audio | Private SDP addresses, source IP/port, firewall and RTP reachability |
| Browser phone won't connect | Secure origin, microphone permission, WebSocket and ICE UDP reachability |
| Incoming call doesn't reach agent | Exact DID, enabled trunk, destination, queue membership, user group grant, Ready status |
| No paid outbound route | Paid switches deliberately default off; check approved test balance, permissions, rate and trunk |

For full details, see [OPERATIONS.md](OPERATIONS.md) and [SECURITY.md](../SECURITY.md).

## Upgrading to 0.3

Back up the full data directory before switching versions. The new routing objects and provider profiles are additive. Old accounts default to no explicit route assignments. IP forwarding is disabled by default; enable only after following [Forwarding](FORWARDING.md). For a source or Docker deployment, rebuild from the 0.3 source tree and run self-tests before changing the service.
