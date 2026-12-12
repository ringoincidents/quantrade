# QT-RELEASE-ROLLBACK-01 — reviewed reference release plan

Status: PREPARED_NOT_AUTHORIZED. 2026-12-11 KST. No production changes or actual rollback.

## Release boundary

- Runtime candidate: `d9d9fd2ac7b2e6c7bcb1d35310a8f21620898b87`, CI run 48754511251, actual Worker/Chart Office image build, non-root smoke, synthetic recreation/restore PASS.
- Planner: `scripts/qt_release_pin_plan.py` (code-only commit 2eb5b04b33764a3ab293b13b0147692a896ee720). The runtime candidate excludes the subsequent planner/runbook changes by design.
- Prior runtime pins observed in the current release review:
  - Railway Office and Worker: `cf477961bf59717964234d486b466ad6b773f8fc`. Provider reports rollback/redeploy capability for each current deployment.
  - Vultr broker and daily-work: `4f19b711e24077b2cf1306a46be9c04577424eac`, exact local Git HEAD confirmed.
  - SOP: `471b2597f29b321469ff86c540012dbb33923976`, unchanged in this wave. Daily-pull service also unchanged.
- Preserve existing authentication, scheduler, resource limits, keys, encrypted archive location, 50-series extension drop-in and reference-only/false-authority states. No new provider requests, resource provisioning, ledger migrations, SOP feature activation or trades.

## Prerequisites to a separate reviewed deployment

1. Recheck #184, #150, active leases, exact runtime candidate CI and independent review. A later HEAD is not automatically authorized. Obtain authorization under existing governance before changes.
2. Check current service IDs, deployment IDs, commit pins, canRollback and existing source config. Record rollback targets privately. Do not print credentials. Verify current unit and timer states; avoid an imminent scheduled run. Do not force collection.
3. Check available storage, existing resource/cost ceiling, prior releases retained, and exact candidate worktree. Use the existing reviewed release layout; no broad recursive edits.
4. Read only the two named 55-series drop-ins. Require byte-for-byte equality to planner render(old). Compute forward and rollback bytes from plan(old,new) and compare both hashes; reject drift. Preserve copies securely, verify owner and permissions. Do not persist account data or secrets in Git.
5. Confirm ordinary rollback requires only reverting the two 55-series files and the Railway release pins; check no database schema changes, destructive migration or incompatible persistence. The synthetic image restart test is not a live rollback test.

## Proposed sequence after authorization

- Stage exact reviewed code without modifying the active services. Confirm source integrity and synthetic tests under the candidate's own import path.
- Local broker/daily-work: change only the two reviewed 55-series files under the existing lock/maintenance procedure, with exact expected hashes and atomic file replacement. Validate systemd definitions before daemon reload; confirm effective ExecStart/PYTHONPATH, permissions and prior timers unchanged. If either fails, restore both immediately. Do not enable new paths or trigger real account work for verification.
- Railway: update existing Worker to the exact runtime candidate first, wait for a confirmed successful deployment and sanitized health/contract checks; then existing Office to the same commit. Existing older Office accepts core reports and safely drops optional comparative/cash-flow data. Keep legacy lag masking in place for this wave. No new services, domains, scaling or variable changes.
- Observe ordinary authorized scheduled runs, check actual dated receipts and sanitized status; anonymous private endpoint must remain inaccessible. User-authenticated mobile acceptance is separate. No simulated data or health check counts as daily investment research acceptance.
- SOP and daily-pull remain pinned as above until their own release review; do not treat the wave as all-system completion.

## Rollback

- If deployment, runtime health, auth, compatibility, data integrity, schedule, resource or cost gate fails: stop progression. Do not automatically retry or override a denial.
- Railway: restore the prior Office release first if updated, then prior Worker using the recorded exact preflight deployment/commit; verify actual resulting pin/status and health. Do not change service settings or secrets. No assumption that reported canRollback proves live restore.
- Local: verify expected current forward bytes/hash and original rollback hash for both files before restoration. If drift is found, stop and inspect; do not overwrite unknown changes. Restore exact old bytes atomically under the existing maintenance procedure; daemon reload and effective pin check. No new scheduled executions forced. Confirm previous code remains installed. If partially changed, reconcile the observed state and use the preserved original only after explicit review; the two-unit strict verification deliberately does not authorize arbitrary mixed-state writes.
- Preserve all existing encrypted data and event history. No rollback deletion of archives or records.
- Document actual outcomes and failures. Until a real authorized rollout and recovery receipt exists, actual_install and actual_rollback remain false.

## Verified evidence vs missing

Actual read-only runtime inventory, old pin existence, Railway rollback capability, four planner unit tests and exact live-config byte restoration in memory: PASS. Actual install, rollback, independent acceptance, live data and full operation: NOT PERFORMED. Six unrelated CI jobs from the runtime candidate remained skipped; see release QA evidence. This plan is not deployment authority.
