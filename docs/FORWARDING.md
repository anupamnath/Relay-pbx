# Forwarding & route management

[Start here for TFNs, IP routes, customer access and testing](FORWARDING-SETUP.md)

Relay separates carrier trunk management from dedicated forwarding gateways. All external connectivity is a private-network pilot; use authorized peers, private routing and a firewall. Route creation is administrator-only.

## Where to enter an IP-only destination

1. In the host service configuration set `RELAY_FORWARD_NETWORKS` to the exact IPv4 CIDRs of your trusted source and destination gateways, and set `RELAY_IP_FORWARD=1`. Restart Relay. For example, the following **documentation addresses are placeholders**, not live providers:

   ```dotenv
   RELAY_IP_FORWARD=1
   RELAY_FORWARD_NETWORKS=192.0.2.10/32,198.51.100.20/32,198.51.100.21/32
   ```

2. Sign in as administrator, select your workspace, then **Forwarding → Routes**. Add route `east`, destination IP `198.51.100.20`, SIP port (typically 5060), ring timeout and concurrent call limit. If SIP user is blank, preserve the original dialed number; fill it with the destination SIP username or number to override it. Keep caller override blank to preserve caller identity, subject to carrier policy. Optional OPTIONS polling monitors signaling reachability, not RTP quality. Set rate to zero only for authorized unmetered connections.
3. Add other authorized destinations, for example `west` at `198.51.100.21`. Under **Forwarding → Route groups**, create `support` with ordered members `east,west`, priority (first route first) or round-robin (rotate starting route), and a group concurrent call limit.
4. For a standard inbound DID, retain its SIP trunk under inbound routing and set its default destination to `group:support`, or create a number forwarding rule with that destination. For a single IP route, use `route:east`. A SIP trunk is **not** required for each forwarding destination.
5. Use **Users → Access → Assignments** to give a user assigned numbers and one or more routes/groups. Grant forwarding read/create/write as needed. The route group page also offers bulk assignment to multiple portal accounts. Users may choose the assigned destination by its name; they cannot edit gateway IPs or see unassigned gateway definitions. Removing an assignment blocks future explicit route selections, including existing user-created rules. Existing connected calls are not terminated by revocation.
6. Under **Forwarding → Number forwarding**, configure rules for individual assigned DIDs/extensions, or select multiple numbers and set one unconditional destination in **Bulk update**. The bulk update replaces ring lists, closed-hours destinations and fallbacks. An administrator can bulk import carrier-provisioned DID numbers; importing does not purchase or provision numbers at the carrier.

## Direct source IP to destination IP (no DID required)

Under **Forwarding → IP-to-IP**, add a trusted ingress rule:

| Setting | Example |
| --- | --- |
| Source IP | 192.0.2.10 |
| Source SIP port | 5060 (exact source packet port) |
| Allowed dial prefix | +1202 |
| Destination | group:support |
| Concurrent call limit | 10 |

An INVITE originating at the exact source IP and port, with a matching explicit prefix, can reach the selected route/group without SIP registration or individual DID rows. Explicit DID mappings take precedence. Source rules cannot have overlapping prefixes for the same source pair, even across workspaces. Both source and destination must be allowlisted. An untrusted caller is not admitted by IP forwarding. Source IP authentication is not encryption or a substitute for a private network or SBC.

```mermaid
flowchart TD
  A[Authorized source gateway] --> B{Exact DID and trunk?}
  B -- Yes --> C[Number forwarding or DID destination]
  B -- No --> D{Trusted IP and port plus prefix?}
  D -- No --> E[Reject or require extension authentication]
  D -- Yes --> F[Ingress policy]
  F --> G[Assigned route or route group]
  C --> G
  G --> H{Enabled and capacity available?}
  H -- No --> I[Try next eligible route or fallback]
  H -- Yes --> J[Send SIP INVITE to destination IP]
  J --> K{Answered?}
  K -- No --> I
  I --> H
  K -- Yes --> L[Bridge RTP in both directions]
  L --> M[CDR and any rated settlement]
```

Group retries are sequential, not simultaneous. Disabled routes, full routes and routes marked down by an enabled OPTIONS probe are skipped. If no member can connect, the configured number fallback can be used. No retry is attempted once a call is answered. Loop checks include the local/source SIP tuple and SIP hop limit; gateway behavior outside Relay is not controlled.

## Billing, monitoring and limitations

Free IP routes do not debit the workspace. A positive rate requires the existing paid-routing switches, credit authorization and reservation/settlement. Inbound paid forwarding needs `RELAY_PAID_FORWARD=1` as well as `RELAY_PSTN=1`. Destination numbers also remain subject to suppression checks. Check **Forwarding → Forwarding CDR** for route, group, ingress and attempted route IDs. The global call cap applies in addition to per-route, group and ingress caps.

The original SIP extension/queue assignment remains separate from the forwarding route group. An inbound agent queue can now select longest-idle available agents. Ready time starts when registered/ready and resets after an occupied line becomes available; ties follow the configured queue order.

Test an unauthorized source, wrong prefix, failed gateway, busy destination, two-way audio and hangup on a private lab. There are no TLS/SRTP carrier guarantees, SIP digest outbound trunk registration, carrier-specific NAT traversal, automated least-cost sorting, or production-grade billing certification in this release. Do not expose the bare SIP or HTTP listener publicly.
