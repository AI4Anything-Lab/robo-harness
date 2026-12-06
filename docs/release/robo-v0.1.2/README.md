# Robo v0.1.2 candidate: lifecycle and session reliability

**Unpublished candidate.** This directory is preparation for a patch release;
it does not establish that a `robo-v0.1.2` tag or downloadable release exists.
The public first-run guide remains pinned to the existing `robo-v0.1.1` tag.
Do not move that tag to publish these fixes.

## Changes

- A dispatched arm failure revokes control and attempts a bounded stop. The
  original failure remains visible. Stop ACK permits a fresh lease and arm;
  it never restores the failed operation's old lease. NACK, timeout and
  cancellation retain the stop interlock.
- Closing a hardware runtime seals new connections and control before driver
  cleanup. Concurrent close is serialized; a cancelled close can be retried
  without reopening control. Reserved work cannot dispatch after closing.
- Exit resume commands preserve the installed Robo executable, profile,
  working directory and resolved harness mode, with shell quoting. They do
  not silently restore automatic tool approval. In-app hints correctly direct
  users to the `/resume` picker.
- Model feedback uses `robo-policy-feedback-v1`. Exact duplicate step outputs
  reference retained fields through same-response JSON Pointers. Unique
  observations, receipts, stop ACKs, verification and capability outputs stay
  available. Full typed events and local policy/session evidence are retained.
- The hash-locked fallback installation disables project-level uv overrides.
  Historical motion documentation now distinguishes old evaluation budgets
  from the current continuous execution and H1 defaults.

Earlier changes on the development branch since v0.1.1 also cover onboarding,
update isolation, cancellation/stream handling and release documentation.
Review the full tag-to-candidate diff when publishing.

## Acceptance scope

The candidate was checked on Apple Silicon Mac with the Legacy CLI and Panda
simulator. Lifecycle fault injection includes ACK, NACK, timeout, cancellation,
concurrent close and reservation races. Feedback tests reconstruct every step
output, including receipts outside the top-level receipt retention window.
Independent standards and specification reviews found no remaining actionable
issues after corrections.

Final regression on the frozen source: **10,196 passed, 18 skipped** in the
core/CLI suite, plus **159 passed** in the simulator suite (10,355 non-overlapping
passes). Five deprecation warnings remain recorded. Pyright reported
zero errors or warnings; Ruff and all pre-commit hooks passed. The core suite's
fresh-wheel test used the configured mirror and verified native-wheel cache.

One real-model natural-language Lift trial (seed 4701) completed independent
verification and actor-issued stop ACK, disarm and lease release: 11 requests,
approximately 72 seconds, five actions. The first generated policy was rejected
before action for unsupported syntax; the model corrected it autonomously.
This is functional acceptance, not a success-rate or cost-improvement claim.

That trial used the existing installation. A separate fresh virtual environment
was used for installation, renderer and simulator connection checks; it must not
be described as a fresh-environment autonomous trial. Installation reused a
hash-verified native wheel and a package mirror after a download stalled.

The model, H1 bundle, RGB-D inputs, controller and continuous task execution
remain unchanged. Automatic generation recovery stays disabled. No new user
configuration fields or managed-config/backend allowlist changes are required.

Before publication, attach the final accepted commit and reviewed evidence
links. Local raw logs and profiles
are not public release assets and must be reviewed before sharing.

## Rollback

The pre-fix baseline is `96291dda19bd815d347efb9e9b5e6ad4ad49d7fa`.
Use a separate checkout and its locked environment to compare or roll back;
preserve profiles, sessions and uncommitted work. On a shared branch, revert
the candidate's specific commits rather than resetting history. This rollback
reintroduces the documented lifecycle and resume defects.
