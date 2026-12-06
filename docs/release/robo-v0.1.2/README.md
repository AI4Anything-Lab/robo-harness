# Robo v0.1.2 source preview: lifecycle and session reliability

A patch release for Apple Silicon Mac, Panda simulation and the Legacy CLI.
Install the immutable `robo-v0.1.2` source tag using the
[first-run guide](../../getting-started.md). No Robo PyPI or binary package is
published; previous tags remain unchanged.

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
These include preserving the active profile in missing-key setup, stopping
after uncertain command execution and bounding cooperative driver teardown.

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

Acceptance source: `3877a7b01a8da91350b92a73caa2c84f867f71ec`. The release
adds public evidence and updates installation links; its only subsequent
product-code change is the onboarding documentation URL.

[Original video](lift-4701.mp4) · [Generated policy](lift-4701-policy.py.txt) ·
[Rejected first policy](lift-4701-rejected-policy.py.txt) ·
[Result, protocol and asset hashes](result.json).

![Lift final frame](lift-4701-final.png)

The generated policies are evidence, not a recommended reusable controller.
For example, this successful policy does not block all dependent actions on
a failed motion receipt. Do not treat one success as validation of all its
branches. Private raw logs and profiles are not published.

## Rollback

The pre-fix baseline is `96291dda19bd815d347efb9e9b5e6ad4ad49d7fa`.
Use a separate checkout and its locked environment to compare or roll back;
preserve profiles, sessions and uncommitted work. On a shared branch, revert
the candidate's specific commits rather than resetting history. This rollback
reintroduces the documented lifecycle and resume defects.
