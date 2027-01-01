# Roadmap

A community-driven direction, not a promised release schedule. Proposals welcome via [GitHub issues](https://github.com/anupamnath/Relay-pbx/issues).

## 0.2 — foundation available

- Workspace management, email accounts and delegated role/resource permissions.
- SIP registrar, local audio, browser WebRTC agent desk, IVR, queues, basic conferences, voicemail and call controls.
- Exact DID routing, private IP trunks, forwarding rules and internal Follow Me.
- Agent ready/pause, group membership, manual/preview/progressive calling, dispositions and callbacks.
- Pilot balance/credit ledger, rated call reservations, CDR and export.
- Optional provider-backed interpreter and isolated automated tests.

## 0.3 — forwarding and provider expansion
- [x] Dedicated IP forwarding routes, group strategies, trusted IP-to-IP ingress, caps and forwarding CDRs.
- [x] Bulk forwarding/DID import and explicit route/group assignments.
- [x] Longest-idle inbound queue strategy.
- [x] Configurable native realtime and STT/LLM/TTS interpreter provider profiles.
- [x] Local acceptance and permission tests.

## Near-term priorities
- [ ] Refine targeted permissions, DID/extension/group assignment UX and responsive mobile layouts.
- [ ] Add browser automation for operator console and agent flows.
- [ ] Validate Docker and systemd deployment on clean Linux VPS labs; test actual carrier/softphone interoperation.
- [ ] Improve ICE address selection, TURN deployment, NAT traversal and jitter/packet-loss handling.
- [ ] Design secure SIP TLS/SRTP or documented hardened SBC integration.
- [ ] Establish dependency scanning, security reporting and reproducible native builds.

## Longer-term proposals

- [ ] Redundant carrier failover and authenticated trunk registration.
- [ ] More queue strategies, skills-based routing and contact-center analytics.
- [ ] Better provisioning, attended transfer, presence and recording controls.
- [ ] Billing reconciliation, subscriptions, additional currencies and tenant reporting.
- [ ] Metrics, backup automation, disaster recovery and scale testing.
- [ ] Pluggable interpreter backends, including offline experiments.

Production readiness requires an independent security assessment, validated client/carrier interoperability, workload tests and operational controls. Feature completion alone will not establish that.
