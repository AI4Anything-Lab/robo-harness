# Robo Harness security policy

This policy applies to AI4Anything-Lab/robo-harness, an independent fork of
Mistral Vibe. Mistral's security email and bounty program are not the reporting
channel for Robo-specific code.

## Report privately

Use the repository's [private vulnerability report](https://github.com/AI4Anything-Lab/robo-harness/security/advisories/new)
when available. If GitHub does not offer that option, open an
[issue](https://github.com/AI4Anything-Lab/robo-harness/issues/new) asking the
maintainers for a private contact channel **without disclosing the vulnerability,
exploit, credentials or sensitive logs**.

Include the affected commit, platform, reproduction steps, expected permission
boundary and impact. Use synthetic data; remove API keys, tokens, personal
information and unrelated session contents. Coordinate disclosure with the
maintainers before publishing details.

## Supported scope

The developer preview is supported from the current release source tag and main
branch. Historical experimental checkouts are retained for evidence, not security
maintenance. No response-time SLA or bug bounty is promised.

Policy AST restrictions, device leases and acknowledged stops are defense layers,
not real-robot functional-safety certification. The validated public walkthrough
uses simulation. Only test systems you own or are authorized to test.
