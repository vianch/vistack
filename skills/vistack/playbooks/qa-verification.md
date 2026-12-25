# Playbook: qa-verification

**Match when a PR needs behavioral evidence from a live environment.** The QA contract in
`skills/qa-verify/SKILL.md` is the source of truth.

## Steps

1. Resolve the PR head SHA, its target, and the credential path by the Inputs and Resolve the
   target sections of `skills/qa-verify/SKILL.md`. A dashboard URL or a stale, wrong-head, or
   still-building deployment is not a target; do not substitute staging, another branch's
   preview, or an invented URL. Missing or expired credentials are FENCE 4: ask for paths and
   property names, never secret values.
2. Once the target is ready, dispatch a background `qa-verifier` lane for the PR head
   (`skills/coordinate/SKILL.md`, QA lanes). The lane derives the scenarios, logs in, captures
   a screenshot at every assertion point and a video per browser scenario, and writes the
   results table into the PR's one QA comment under `skills/qa-verify/SKILL.md`.
3. Answer the lane's OTP message by the OTP rule in
   `skills/coordinate/references/qa-lanes.md`.
4. Re-read the posted comment. Confirm the tested head SHA is the PR head, one row per
   assertion point, one embedded screenshot per row, and a video or its `no video:` reason per
   browser scenario. A pass without a matching screenshot is a fail.
5. Triage a failing automated check with `skills/prove-it-works/SKILL.md` before routing it.
   Return a failed assertion to its owning slice with the evidence attached.
6. Run `health-check` after QA, briefed by `skills/coordinate/references/health-check.md`.
   Update state, ledger, and session record.
