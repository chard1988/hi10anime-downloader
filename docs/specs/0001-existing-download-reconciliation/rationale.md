# Existing download reconciliation rationale

## Context

You have approximately 4.6 TB of downloaded MKVs and want a clean project rescan without losing completion status. Current completion lookup relies on the exact expected destination and a historical manifest size. Transfer reuse additionally checks the historical SHA256. There is no recursive inventory or supported full catalog rebuild workflow.

Different filenames for the same episode currently produce different file keys because source, group and some title differences remain significant. Changing the UI did not create this identity rule. Previously queued lower quality entries can survive a page scan. Safe recognition must separate content matching from proof of completed download.

Large unRAID arrays make unnecessary content reads costly. Files may be renamed, moved, partly written, inaccessible or on a missing mount. Metadata rebuilding must not transform any of these into false completion or a mass download batch.

## Options considered

| Option | Benefits | Costs |
| --- | --- | --- |
| Extend current JSON lookup only | Few changes, no additional store, preserves old paths | Cannot efficiently inventory arbitrary files or retain paginated proposals and resumable jobs; exact path assumptions remain |
| Add a reconciliation index alongside JSON | Incremental rollout, preserves manifest evidence, indexed metadata queries and auditable review | Adds SQLite migrations and coordinated recovery across two storage forms |
| Replace all application state immediately | One consistent database and cleaner final state | Broad migration of auth, catalog, queue, monitoring and scheduler; unnecessary risk to existing installations |

## Rationale

Recommend the additive index. It addresses file discovery and content association without a rewrite of unrelated authentication or download scheduling. SQLite ships with Python and needs no container or service administration, but must be backed up consistently and placed on a suitable local filesystem.

Use conservative matching and explicit review instead of aggressive filename fuzziness. Episode numbers alone collide across seasons, specials and collection titles. Keep releases and mirrors distinct so a checksum from one encode is never used to validate another. Recognizing an episode cannot establish that a particular MKV finished downloading.

Keep fast historical recognition distinct from strict checksum verification. A trusted saved hash provides comparison evidence; a hash computed for the first time does not. Neither a valid header nor a playable segment proves that the tail exists. Offer explicit owner acceptance as a separate assurance level rather than presenting it as verification.

Stage a rebuild before activation. Deleting the catalog first would remove useful context for identity mappings, old destination folders, quality settings and monitoring. A generation switch with a backed up old state makes cancellation and failure recoverable.

## Existing code and supplied evidence

This is repository evidence inspected during planning, not an external documentation survey.

| Area | Observation |
| --- | --- |
| `web.py: is_complete` | Current library lookup requires a manifest at the exact relative target, a regular local file, and matching size. Source URL matching was removed in `3f51c76`. |
| `web.py: scan_projects` | Page scans update available variants; they preserve the current project folder but do not reconcile historical queued candidates. |
| `web.py: _run_download_targets` and `cli.py: _download` | Existing target reuse verifies size and SHA256 against a manifest or receipt; untracked or changed files are preserved and rejected. |
| `runtime.py` | Library summaries and manifest signatures are cached. New evidence and identity revisions must invalidate affected summaries. |
| `storage.py` | JSON writes have backups and recoverable transactions. SQLite requires an explicit coordinating journal, not an assumed shared transaction. |
| `lifecycle.py` | Service locks prevent two application processes owning the same configuration or downloads. Internal maintenance jobs still need their own concurrency rules. |
| Aquarion EVOL | Same episode has `Hl10` versus `Hi10`, BD versus unspecified source, and FFF versus gg groups. |
| Aoi Bungaku | Same episode uses `Aoi Bungaku Series` versus `Aoi Bungaku`, with YSAnime versus Coalgirls groups. |
| Amagami SS Plus | Supplied HTML includes regular episodes 01 through 13 and specials 01 through 07 in 1080p. Historical 720p UTW links are distinct from Final8 releases; the supplied 720p anchors have `data-href` only. |

## Review boundaries

The user requested a complete plan for review. Proposed design decisions and acceptance criteria therefore remain recommendations; no broad rewrite, destructive reset, deployment or new dependency installation is authorized by the plan itself. No external web research or second model review was used. Existing user supplied lerd instructions do not change the Python and React deployment architecture for this feature.
