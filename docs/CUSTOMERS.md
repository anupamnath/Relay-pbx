# Relay customer forwarding · 0.4

[Start here for TFNs, IP routes, customer access and testing](FORWARDING-SETUP.md)

Use the source installation in [Deployment](DEPLOYMENT.md) on an isolated test network. Back up the entire data directory before upgrading. Eligible older forwarding accounts see the customer menu while their original rules remain in force until setup. Do not point the public internet at the PBX listeners.

## Administrator

1. Configure the inbound SIP trunk and import the carrier-provisioned toll-free numbers or DIDs under **Phone numbers**. Set a safe default PBX destination for when customer ownership ends.
2. Follow [Forwarding](FORWARDING.md) to authorize each IP on the host. Under **Forwarding → Routes**, enter the IP, port, rate, billing increment and capacity. Leave the SIP user override blank for customer-selected numbers. A fixed user restricts that gateway to the same destination. Assign only trusted gateways with appropriate dial restrictions at the gateway. A zero rate permits unmetered traffic.
3. Under **Users & access → Add user**, select **Forwarding**, choose explicit DIDs and routes or groups, save. Use a dedicated enabled account with no agent line. Wildcards and short extensions are excluded. To migrate an existing forwarding-only user, open **Users & access → Customer accounts → Set up**. Use **Assignments** there for subsequent changes. The same administrator page is available at `/forwarding?t=main`.
4. **Add balance** posts a positive USD credit and a mandatory explanation to the individual ledger. Check the account and amount before saving. The workspace ledger is independent. For metered calls enable both RELAY_PSTN and RELAY_PAID_FORWARD in addition to the IP forwarding switch. Funds are held during the call according to available duration and the paid cap. The final charge uses answered duration rounded to the route billing block.
5. Assigning a TFN to a customer immediately gives its customer routing precedence over ordinary number forwarding on matched inbound trunk calls. Calls to an unlinked number are declined. Releasing the TFN deletes its customer binding and restores prior PBX behavior. Inspect old forwarding rules before releasing it. Disabled accounts cannot take calls. Changes apply to future calls.

## Customer

Sign in at the PBX root using the workspace, email and password. The server selects the customer dashboard automatically. Use a separate private browser window to test while remaining signed in as admin. The explicit Sign out button returns to login.

1. Optionally add **Buyer groups** and **Call vendors** to identify destinations and traffic sources.
2. Under **Targets**, create a reusable name, phone number or SIP user, and select the assigned route or group. A full SIP URI is accepted for an exact assigned IPv4 gateway and port. Relay stores the user part and sends via the administrator-selected gateway.
3. Under **Campaigns**, create an inbound campaign using priority, round-robin, weighted or least-busy distribution. For repeat callers choose standard, prefer the previous buyer, or exclude that buyer. The last answered buyer group (or ungrouped target) is tracked by campaign and caller ID.
4. Under **Campaign targets**, add an assignment. Select the campaign and search existing targets by number or name. Set priority, weight, simultaneous calls, daily and monthly attempts, ring time, maximum call length, payout per answer, optional caller prefix, working days, hourly window, time zone and optional UTC pause. Each assignment counts a routing attempt before gateway eligibility and billing checks. Zero caps leave underlying service and gateway limits in force. Payout is a reporting field and does not move funds.
5. Under **Phone numbers**, edit each assigned TFN, choose its campaign and optional vendor, set Active and save. Paused numbers appear under **Suspended numbers**. **Block caller ID** matches an exact incoming number. Blocked calls appear in CDRs.
6. Check **Active calls**, **Dashboard**, individual CDRs and reports. Dates and exports use UTC. The portal loads up to 10,000 recent calls and ledger entries per customer. The dashboard and payments poll every ten seconds. Export the selected reporting window as CSV.

## Optional DV.net

Use a dedicated merchant project. Supply DV_BASE (HTTPS merchant origin without /api), DV_PAY_HOST (exact checkout hostname), DV_STORE (project store UUID), DV_KEY (API key) and DV_SECRET (webhook verification secret) through the service environment. Keep secrets out of source control. Configure DV.net to POST JSON to a TLS reverse proxy forwarding **only** `/dv-webhook` unchanged, including the X-Sign header and raw body. Limit request size and rate at the proxy.

The customer enters USD 1 through 10,000 and opens the returned hosted checkout. Asset and network selection are handled there. Relay adds no surcharge. Each request uses a fresh external UUID. A completed signed PaymentReceived event must match the wallet, order and exact USD amount. The transaction hash, blockchain and transaction index prevent repeated credits. An amount discrepancy goes to Review. Inspect the administrator audit log and reconcile with the merchant before any manual adjustment. There is no automated refund, reversal, partial payment aggregation or withdrawal handling. A secret change or provider outage requires reconciliation of pending invoices. Test with a separate merchant project before enabling real deposits.

[Wallet API](https://docs.dv.net/en/operations/get-v1-external-wallet.html) · [Events](https://docs.dv.net/en/integration/webhooks.html) · [Signature verification](https://docs.dv.net/en/integration/webhook-signature-verification.html)

## Pilot boundaries

The portal uses configured carrier inventory. Number purchasing, inbound test origination, customer IVR design, geographic lookup by state, automated buyer payments, live chat and scheduled email reports are outside this build. Caller prefixes provide simple filtering. Test SIP media, routing, hosted checkout and webhook delivery with your own infrastructure before production use. The static demo has no access to this server or its accounts.
