# Robo v0.1.1 source preview: external-user fixes

This patch addresses the first external-user role review. It retains the
Apple Silicon Mac + Panda simulator + Legacy CLI scope. It does not add tasks,
change the controller/model, or re-enable task-wide quotas.

## Changes

- Source installation/update entry points never install or upgrade upstream
  Mistral packages. `robo update` prints the release guide; old update-cache
  entries and profiles cannot trigger an upstream package prompt.
- The separate paired Lift smoke rejects incomplete generation before leasing,
  arming or dispatch. Protocol `paired-lift-smoke/2` explicitly passes and records
  the same evaluation limits. Normal CLI continuous execution is unchanged.
- Missing input/output prices stay null through configuration, session stats
  and public projection; `/status` says Unknown. Explicit zero remains valid.
  Configured rates produce an estimate, not a provider bill. An explicitly
  requested price cap fails clearly when rates are unknown.
- Robot selection, progress, failure and recording controls use English labels
  matching the guide. Release installation pins its source tag. Logs should be
  reviewed/redacted before sharing.
- H1 bundle, helper algorithm and original notes retain their exact bytes.
  Additional runtime notes `h1-runtime-scope-v1` qualify shape, visibility and
  grasp/verification limits. Manifests and policy evidence record that version.
  This is a description change, not the original historical H1 treatment.

## Verification and limits

Regression tests cover update isolation, complete/incomplete smoke generation,
protocol limits, nullable price persistence and UI, and H1 notes/versioning.
The patch release notes link the exact accepted commit's full checks and counts.

No new paid-model/autonomous task trial is claimed for this patch. The
[v0.1.0 Lift recording and policy](../robo-v0.1.0/README.md) remain historical
acceptance of that version, not proof of improved success with the new notes.
The changed description requires a new declared protocol for any future comparison.

## Install and rollback

Follow the [first-run guide](../../getting-started.md), pinned to `robo-v0.1.1`.
For rollback, use a separate checkout of `robo-v0.1.0` and its locked dependencies;
keep both directories and preserve your model profile and local edits. Old
numeric price/session fields remain readable. Old serialized zero prices cannot
prove whether the original author intended free usage: review existing rates
against the provider rather than treating old cost fields as a bill.
