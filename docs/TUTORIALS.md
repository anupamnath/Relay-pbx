# Relay PBX walkthroughs

A practical lab guide for system administrators, forwarding users and contact-center agents. Begin with the [private deployment guide](DEPLOYMENT.md). All sample numbers are internal extensions, not live PSTN destinations. Keep external calling disabled until a controlled carrier trial.

## Tutorial 1 — Two users, two extensions, one call

1. Sign in as the system administrator in workspace `main`.
2. In **Extensions**, add 101 and 102. Give each its own SIP password and leave recording and outbound carrier access disabled.
3. In **Users & access → Add user**, create two named test email accounts with different portal passwords. Select the Agent preset and assign extension 101 to the first account, extension 102 to the second. Restrict resource grants to the corresponding users.
4. Open two independent browser profiles (not merely two tabs in the same profile), sign in with the appropriate workspace, email and portal password, and open **Agent desk**.
5. Connect each phone, select Direct calls and **Go ready**. Permit microphone access; use headphones to avoid feedback.
6. Dial 102 from 101. Answer the incoming browser call and speak in both directions.
7. Hold/resume, hang up and review Call history. The administrator can check the CDR and live call controls.

A SIP extension's credentials are for its SIP device; the named email account is for the web panel. If a browser is connected for an extension, it takes precedence over a SIP registration.

## Tutorial 2 — Test a desk softphone

Use the server's reachable private IPv4 address and UDP port 5060. Configure a SIP client:

| Client setting | Example |
| --- | --- |
| User / authentication ID | 101 |
| SIP password | The password set for extension 101 |
| Domain | main.relay |
| Outbound proxy / server | Your private PBX IPv4 address |
| Transport | UDP on 5060 |
| Audio | PCMU or PCMA at 8 kHz |
| DTMF | telephone-event |
| Authentication | SHA-256 digest if selectable |

Disconnect the WebRTC session for that extension, register the client and verify the extension is available. Place a local call to 102. For a second workspace, use its `workspace-id.relay` domain. Consult [OPERATIONS.md](OPERATIONS.md) for the limited legacy MD5 compatibility option and network requirements.

## Tutorial 3 — Build a small inbound call center

### Create the agent group

1. Create extensions 101, 102 and 103 and their corresponding web users as needed.
2. Under **Queues**, add queue 600 with members `101,102`, round-robin distribution, 45-second timeout and fallback 103.
3. Grant both users access to queue 600 in their assignments.
4. Each agent connects the WebRTC phone, selects queue 600 among inbound groups, and selects Go ready. Test a paused agent and an unavailable agent.
5. Dial 600 from test extension 103. Verify the eligible available agents ring according to configured strategy.

The current code supports ordered, round-robin and simultaneous queue ringing. Longest-idle dispatch is not yet implemented.

### Add an IVR

Create IVR 500 under **Call routing** with DTMF options `1=600,2=103`. Upload an approved PCM WAV greeting if desired and set a fallback destination. From an internal extension, dial 500 and press 1 to reach the queue. Press 2 in a new call to reach 103. Test an invalid digit and timeout to verify fallback.

### Map a DID / toll-free number

Once authorized by your carrier/lab peer, create an inbound-enabled trunk with the exact peer IPv4 address, source port and authorized calling identity. Open **Phone numbers** and add the exact DID (or TFN) that the carrier sends in the Request-URI. Assign the trunk and target IVR 500, queue 600 or a specific extension. Use the relevant DID naming/number format from your carrier.

Assign resource permissions to users separately. Owning a number in the portal does not automatically route incoming calls or provision a carrier number.

```mermaid
flowchart LR
    DID["DID / TFN"] --> Trunk["Authorized trunk"]
    Trunk --> Map["Exact DID mapping"]
    Map --> IVR["IVR 500"]
    IVR -->|Press 1| Q["Queue 600"]
    IVR -->|Press 2| Lead["Extension 103"]
    Q --> E1["Extension 101 / user A"]
    Q --> E2["Extension 102 / user B"]
```

For lab validation, first route to an internal extension and verify signaling and two-way audio. Only then test IVR and agent routing. No trunk registration or public-network protection is built into this pilot.

## Tutorial 4 — Dedicated forwarding panel

1. Open **Forwarding → Add forwarding**. Choose an extension or a DID already owned/configured in this workspace.
2. Select the forwarding condition and destination. Start with an unconditional extension-to-extension rule.
3. Test routing from a third extension with the target available.
4. For an extension, test busy, offline and no-answer alternatives. For a scheduled rule, test the open and closed branches and configured local timezone.
5. Where appropriate, configure an internal Follow Me ring list and a final fallback. Avoid cyclic forwarding.
6. Disable the rule and confirm normal routing is restored.

For customer delegation, grant Forwarding View/Edit and only the customer's source number. The user does not need trunk or billing administration. External forwarding requires explicit permissions, a rate/trunk/balance and additional server enablement. Keep it disabled in the lab.

## Tutorial 5 — Agent desk and progressive dialer

1. Create a campaign in **Campaigns**. Choose manual, preview, inbound or progressive mode. Set permitted time windows and wrap-up/disposition options.
2. Add synthetic contacts or use the sample CSV in [ops/contacts.csv](../ops/contacts.csv). Mark consent only when it genuinely exists. Respect suppression, calling restrictions and contact privacy; do not use a public list for testing.
3. Assign the campaign and required line and group permissions to a named agent.
4. In Agent desk, connect the phone, select the campaign and groups, then Go ready.
5. In preview mode, review Next contact and initiate a test call manually. In progressive mode, explicitly select Start progressive. Only one active call per agent is supported.
6. Finish the call, select an outcome (Callback, Busy, No answer, etc.) and verify wrap-up. Choose a future time and personal/shared ownership for a callback.
7. Confirm a suppressed contact is excluded. Pause/stop before leaving the desk.

See [WORKFLOWS.md](WORKFLOWS.md) for callbacks, retry and eligibility rules. This is not a predictive dialer or compliance certification.

## Tutorial 6 — Pilot billing

Use an approved synthetic carrier peer and test balance only. Configure a specific enabled rate prefix and trunk. Check the per-workspace credit/reservation logic and call history. Verify unconnected attempts release their reservation and a connected test call settles according to the configured billing increment.

Outbound carrier calling is off by default. Do not enable it for real charges until the peer, destination, credit, consent, permissions and applicable controls have been validated. See [the billing example](OPERATIONS.md#trunks-and-billing).

## Tutorial 7 — Email and permissions

Use **Users & access → Set up SMTP** as administrator and a trusted mail provider. Save the settings, test email code delivery on one controlled pilot user, and retain the administrator session as a recovery path. Service environment variables can override panel-managed SMTP. Keep passwords in restricted local runtime configuration and never commit them.

Create a forwarding-only user with only that source assignment, an agent with only their own extension and queue, and a billing reviewer with read-only access. Verify a restricted user cannot perform an admin operation via either UI or API.

See [WORKFLOWS.md](WORKFLOWS.md#email-verification) and [SECURITY.md](../SECURITY.md).

## Tutorial 8 — Live voice interpreter

The interpreter is optional and needs a supported configured streaming translation service, the user's permission and consent from both participants. Test on a connected two-party lab call. Select each language, request interpretation, check both audio directions and captions, and verify direct audio returns if the provider fails. See [INTERPRETER.md](INTERPRETER.md).

## Tutorial 9 — Health and maintenance

Run `bash start.sh --self-test` before deploying an update. Check [test scope](SCOPE.md) and keep a versioned offline backup. For operational and startup guidance, see [DEPLOYMENT.md](DEPLOYMENT.md) and [OPERATIONS.md](OPERATIONS.md). Do not store real account data or recordings in GitHub issues or source control.

## Route-based forwarding and AI provider setup

See the [Forwarding guide](FORWARDING.md) for direct IP routes, multi-route groups, bulk assigned numbers and IP-to-IP policies. See [Interpreter setup](INTERPRETER.md) for OpenAI-compatible, Anthropic and OpenCode inference gateways.
