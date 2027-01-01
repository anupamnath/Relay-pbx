# Security policy

## Current support

Relay PBX 0.2 is an experimental private-network pilot. It has not been through an independent penetration test or production carrier certification. There is no established vulnerability-response SLA.

Keep the management interface and SIP/RTP on loopback or an isolated, trusted network. Protect data directories and backups, keep paid outbound routing disabled until validated, and avoid emergency or critical services. Read [operations](docs/OPERATIONS.md) and [scope](docs/SCOPE.md).

## Reporting a vulnerability

Please use GitHub's **Security → Report a vulnerability** option if private vulnerability reporting is enabled. Otherwise privately contact the repository owner through a contact channel they have intentionally made available; do not open a public issue containing sensitive details.

Include a version or commit, affected component, synthetic reproduction steps, and potential impact. Remove tokens, passwords, caller identifiers, media, provider credentials and database contents. Do not test systems you do not own or have permission to test.

Allow maintainers time to investigate and coordinate a fix before disclosure. Do not share access tokens in patches or GitHub comments.

## Deployment precautions

Use isolated lab endpoints and appropriate firewalls. Desk-phone SIP is UDP and RTP is not encrypted. Browser HTTPS does not secure the separate SIP media path; use a trusted network and independently reviewed SBC/VPN protections. SMTP settings and recorded media are sensitive. Rotate any credentials that may have been exposed.
