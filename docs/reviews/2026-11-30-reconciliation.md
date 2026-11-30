# Review, feature/react-typescript-ui, 2026-11-30

**Reviewed by**: Codex, fresh-context additional reviewer (author model identity unavailable; different-model independence is not guaranteed)
**Scope**: 18 files, uncommitted
**Verdict**: Approve

**Follow-up status**: All original findings and directly related follow-up regressions are resolved. The final targeted check passed. Original findings below are retained as historical review evidence, not outstanding blockers. Different-model independence remains unverified; this is a fresh-context additional review.

## Summary
The implementation adds metadata discovery, evidence review, shared download eligibility, and recoverable SQLite/JSON activation. Read-only reproduction against disposable fixtures identified three correctness failures in the reviewed snapshot: unresolved ambiguity is lost on apply, project identity is not established for fallback matches, and explicit content distinctions can collapse. These findings were sent to the implementing agent while review was running; fixes in flight require subsequent verification.

## Blockers

### 🔴 Applying an unresolved match makes it downloadable, `src/hi10_downloader/reconciliation.py:558`
**Problem**: An ambiguous proposal with several plausible local paths has no chosen `path`. `_commit` deletes its association, just as it does for a missing item. The shared resolver consequently returns `None`, and queue/start eligibility treats the item as absent rather than held. Reproduced with two moved copies of `01_1080p.mkv`: preview reports `ambiguous`, apply succeeds, lookup returns `None`, and `queue` adds that episode.
**Why it matters**: Applying an otherwise valid preview can immediately reenable downloads for files the owner has explicitly been told require review. This violates the shared conservative eligibility requirement and defeats duplicate suppression.
**Suggested fix**: Persist unresolved held content outcomes independently of an assigned path, and return those outcomes before attempting filesystem validation. Only authoritative `missing` proposals should remove completion/hold associations. Add a discovery→apply→queue/start regression for several candidate paths.

### 🔴 A basename match can assign another project's trusted episode, `src/hi10_downloader/reconciliation.py:215`
**Problem**: When the expected destination is absent, `_matches` searches all inventory rows using basename or filename descriptor without establishing project or collection context. `_evidence` then accepts a manifest at the matched actual path as `recorded_complete`. Reproduced with the current project's expected `01_1080p.mkv` absent and a trusted `moved/01_1080p.mkv`: preview automatically reports recorded complete without identity approval. The same behavior applies when that file belongs to an unrelated project, especially during a selected-project reconciliation.
**Why it matters**: A trusted download record proves file completion, not which project its bytes represent. This can falsely mark an episode downloaded and suppress its actual download solely because an unrelated title uses the same episode-only filename.
**Suggested fix**: Require independent project/collection evidence for a fallback association. Keep titleless or otherwise unresolved cross-folder matches held for explicit identity/path approval; preserve that approval separately from completion evidence. Test a selected project against another project's identically named trusted file.

### 🔴 Explicit special and language variants collapse into one item, `src/hi10_downloader/content_identity.py:39`
**Problem**: Kind and season are extracted only from the filename prefix before the episode. The remaining suffix is discarded except for the narrow `EDITION` pattern. Thus `Show_-_01_(OVA_1080p).mkv` and `Show_-_01_(1080p).mkv` have identical content IDs, as do explicit `(English_1080p)` and `(Japanese_1080p)` variants. Directly reproduced both pairs: `select_content` returns one item for each pair of distinct files in the same collection.
**Why it matters**: The shared selector silently removes real content from the download denominator. An existing regular episode or different language edition can satisfy the other variant, falsely completing the project. The governing spec explicitly preserves special and language distinctions.
**Suggested fix**: Parse explicit content-kind, season, and language distinctions wherever the supported layout places them. When remaining semantic tokens cannot be classified safely, preserve a conservative distinct identity or hold for review rather than merging them. Cover suffix specials, suffix seasons, and explicit language variants in identity and completion tests.

## Strengths
- Local media opens use descriptor-relative traversal with `O_NOFOLLOW`, regular-file checks, and before/after fingerprints.
- Unknown files remain distinct from trusted checksums, and the suite exercises corruption, missing mounts, owner acceptance, apply recovery, and duplicate apply.

## Test coverage
Focused tests and a real React smoke test cover the primary workflow, conservative untracked-file behavior, verification, restart, rebuild, and lower-quality queue suppression. The disposable review reproductions above expose missing cross-project identity, unresolved multi-candidate apply, and suffix-semantic coverage. This review did not rerun the full suite; the main agent reported a final idle run pending. No runtime data or implementation files were modified by the reviewer.

## Follow-up review of targeted fixes

The reviewer reran `python -m unittest discover -s tests -p test_reconciliation.py -q` with the project's Python environment: **31 tests passed**. This follow-up covers only the targeted fixes and directly related behavior, not a new full review.

- **Original finding 1 resolved**: `_commit` preserves pathless held outcomes, and the shared resolver returns those holds before filesystem inspection. The new multi-candidate apply regression passes.
- **Original finding 2 original reproduction resolved**: fallback matches now require explicit project/collection assignment, and successful checksum verification alone retains that hold. The new generic moved-file regression passes. Approval revocation still needs the fix described below.
- **Original finding 3 resolved for the reproduced cases**: kind, season, and language metadata are inspected across the filename, and regression coverage preserves suffix distinctions. Conflicting recognized metadata falls back conservatively.
- **Related stale-preview safeguard checked**: the latest-preview ID is required before review/apply; a newer inventory invalidates an older proposal set.

### 🔴 Revoking an assignment does not revoke completion, `src/hi10_downloader/reconciliation.py:388`
**Problem**: `leave_unresolved` changes only `approval=False`; it leaves a satisfied outcome intact. Reproduced a fallback file with trusted evidence: assign its actual path, then leave it unresolved, then apply. The proposal is `recorded_complete`, `identity_approval_required=True`, `approval=False`, and the shared resolver still reports it complete after activation.
**Why it matters**: Withdrawing the required project/collection approval does not restore the conservative hold. The operation can still suppress the actual download despite the owner leaving the assignment unresolved. Owner-accepted files have the same missing revocation invariant.
**Suggested fix**: Downgrade revoked decisions to an appropriate held outcome, and enforce required approval consistently at activation and/or shared completion lookup. Add assign→leave-unresolved→apply and owner-accept→leave-unresolved regressions.

## Final targeted follow-up

The reviewer reran the focused reconciliation suite: **36 tests passed**. The approval-revocation reproduction is resolved: clearing a decision now downgrades satisfaction, activation rejects absent required approval, and shared lookup holds invalid satisfied rows. The related collection selection changes group raw candidates before choosing a release, preserve separate source-parent scope for titleless content, use stable content-based collision destinations, and limit mirrors to the same filename; their targeted regressions pass.

### 🔴 Clearing an incomplete decision allows owner acceptance of a partial, `src/hi10_downloader/reconciliation.py:413`
**Problem**: The new `leave_unresolved` branch unconditionally changes every outcome to `needs_verification`. Reproduced with a zero-byte MKV: discovery produces `incomplete` with no evidence, `leave_unresolved` changes it to `needs_verification`, and `accept_existing` then succeeds as `owner_accepted` because its only partial guard was the old outcome.
**Why it matters**: A known partial can become satisfying owner-accepted content through the supported review API, violating the central partial-file safety requirement.
**Suggested fix**: Preserve incomplete and other non-satisfied outcomes when clearing approval; downgrade only satisfied outcomes that relied on the revoked decision. Independently reject partial and zero-byte files during acceptance so an earlier outcome cannot bypass the policy. Cover incomplete→leave-unresolved→accept-existing.

## Final resolution verification

**All reported findings resolved; no outstanding blockers or major findings in the reviewed scope.** The reviewer reran exactly the targeted zero-byte bypass, approval-revocation, and pathless-ambiguity regressions: **3 tests passed**. The implementing agent separately reports **37 focused tests passing**; this reviewer did not rerun that entire final suite.

`leave_unresolved` now preserves non-satisfied outcomes and downgrades only satisfied outcomes. `accept_existing` independently rejects temporary/non-MKV names and empty fingerprints before validating the current stable file. The original zero-byte acceptance bypass remains rejected, revoking identity approval keeps the file held after apply, and unresolved pathless matches remain held after activation. This final check was limited to those requested sequences and did not broaden the review.
