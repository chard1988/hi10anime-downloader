# 0001. Existing download reconciliation

**Date**: 2026-11-30
**Status**: In Progress
**Mode**: Enhancement of the Python service and React UI
**Baseline**: `3f51c76`, `feature/react-typescript-ui`

## Summary

You can rebuild the project library while preserving recognition of your existing downloads. The app will inventory local files, match them to episodes, and distinguish trusted completed files from files that still need verification. It will preview changes before applying them and keep partial or ambiguous files out of automatic download batches. This is a review draft, not authorization to reset the installed library.

## Review assumptions

Your confirmed requirements are to keep the React UI, preserve approximately 4.6 TB of videos, rebuild projects from a fresh scan, recognize existing completed episodes, avoid duplicate lower quality downloads, and avoid treating partial MKVs as complete.

The recommendations below are proposed defaults for your review. No interview or approval of the proposed database, APIs, reset policy, or manual acceptance policy is implied. Implementation starts only after plan review. No implementation, NAS change, reset, release, or data migration is included in this document change.

The existing Python, React, TypeScript, shadcn, Lucide, pnpm, session authentication, and Docker deployment remain. There is no recorded scope file or repository AGENTS.md for this feature. The delivery approach proposed here is a thin end to end workflow first, expanded in successive independently testable slices.

## Requirements

User story: As the library owner, you can rediscover projects and match them to your existing videos, without deleting those videos or downloading completed episodes again.

Proposed acceptance criteria:

| ID | Observable result |
| --- | --- |
| AC-1 | Reconciliation inventories files beneath the configured `/downloads` mount without renaming, deleting, moving, overwriting, or downloading videos. |
| AC-2 | Existing valid manifest and receipt records remain available across project resets. Files at moved paths can recover completion only through an unambiguous match and sufficient evidence. |
| AC-3 | A filename, MKV header, nonzero size, playable sample, or newly computed local checksum alone never proves completion. Partial and unverified files are not automatically marked downloaded. |
| AC-4 | Episode matching ignores recognized uploader, resolution, source, and release metadata, while preserving project, collection, season, episode, and special distinctions. Uncertain matches require review. |
| AC-5 | Highest available selects one candidate per logical episode. A trusted equal or higher quality local copy satisfies it. Explicit quality choices retain their requested quality semantics. |
| AC-6 | Projects are downloaded only when every enabled selected item is satisfied. Missing, excluded, unverified, special, and disabled items have distinct counting rules. |
| AC-7 | Preview shows matches, confidence evidence, uncertain files, missing files, queue changes, and all files proposed for hashing before any completion or queue changes are applied. |
| AC-8 | Obsolete pending lower quality queue items are suppressed after successful reconciliation, while completed history and downloaded files remain intact. Monitoring, scheduling, retry, and manual starts use the same eligibility checks. |
| AC-9 | Inventory, verification, and apply are background jobs with progress, cancellation at safe boundaries, durable recovery, and bounded resource usage. Closing the browser does not cancel them. |
| AC-10 | A rebuild uses a fresh project catalog without destroying the old catalog, inventory, session, preferences, exclusions, or monitoring configuration. It never automatically starts a download. |
| AC-11 | Repeating a job or recovering from an interrupted apply produces no duplicate records or unintended queue changes. Stale previews cannot apply. |
| AC-12 | Unavailable mounts, permission errors, changing files, broken links, unsupported state versions, and corruption produce actionable errors instead of marking a collection missing or complete. |
| AC-13 | The React UI supports the workflow using existing shadcn tables, searchable comboboxes, Sheets, icon buttons, tooltips, Toasts, and the current themes. |
| AC-14 | Tests include all supplied examples, partial files, existing history, reset and restart recovery, and a measured unRAID pilot before a full library apply. |

## Decision

Recommend an incremental reconciliation service alongside existing download state. Keep `hi10-manifest.json` as trusted historical download evidence. Add a versioned SQLite inventory under `/config/library-index.sqlite3` using Python's standard `sqlite3` module, with no separate database service. Keep the current JSON catalog and queue formats during the first rollout.

SQLite stores inventory, matching proposals, jobs, and applied completion associations. It does not replace all application persistence. Bounded indexed queries avoid rewriting an entire inventory for each file. Use rollback journal mode, foreign keys, a single serialized writer, durable transactions, and a busy timeout. SQLite must reside on a local unRAID appdata filesystem supporting locks and atomic writes, not an SMB or NFS share. A startup check validates capabilities and available disk space; unsupported placement blocks this feature with an explanation.

Introduce a feature flag, disabled by default until the pilot passes. During rollout, catalog status, queueing, downloads, and monitoring all switch to the same new completion resolver together. A mixed state where only the UI uses the new resolver is not allowed.

## Feature design

### User workflow

1. Open Project library, Library tools, Reconcile existing downloads.
2. Choose the entire mounted download folder or a selected relative subfolder, and selected projects or the full catalog. Existing `/downloads` is the only filesystem root in the first version.
3. Run Discover files. This lists metadata and imports historical evidence without reading all video contents or contacting download hosts.
4. Run Match projects after project pages have been scanned. Discovery is also allowed before projects exist; unmatched inventory remains available for later matching.
5. Review the paginated preview. Every proposal explains its identity match and completion evidence. Resolve aliases and ambiguous assignments individually or in explicit bulk groups.
6. Optionally verify selected uncertain files. The UI shows expected bytes to read and records the chosen byte rate budget before this starts.
7. Apply the reviewed result. The app records completion associations and suppresses satisfied pending queue entries. It never starts downloads as a side effect.
8. For a fresh start, use Rebuild project catalog. The app creates a backup and a separate empty catalog generation, refreshes projects, scans pages, reconciles against the preserved inventory, and previews the result. Apply activates the new catalog. Discard keeps the old active catalog.
9. Resume monitoring or scheduled work explicitly after checking the result.

### Completion evidence and partial files

| State | Evidence | Download eligibility |
| --- | --- | --- |
| Recorded complete | Trusted manifest or receipt, exact recorded path, stable regular file and matching recorded size | Satisfies selection in fast mode, displays last verification date |
| Verified complete | Stable file size and SHA256 match a trusted earlier manifest or completed receipt | Satisfies selection, including an approved moved file association |
| Owner accepted | You explicitly accept a stable unverified file after a warning that completeness cannot be established | Satisfies selection with a distinct visible badge, never relabeled checksum verified |
| Needs verification | Potential match without sufficient prior evidence | Held, neither downloaded nor automatically queued |
| Incomplete or changed | Known temporary artifact, zero bytes, size mismatch, trusted hash mismatch, or file changed during reading | Not complete, requires an explicit retry or repair decision |
| Ambiguous | More than one plausible content or project assignment | Held pending resolution |
| Missing | No matching local file after a successful authoritative inventory of an available root | Eligible according to normal manual or monitoring rules |
| Unreadable or storage unavailable | Permission error, unavailable root, or incomplete inventory | Held, never inferred missing |

Fast mode preserves the existing recorded size check. It does not detect every same size corruption. Strict verification is optional and computes SHA256 against a preexisting trusted checksum. The preview and badges must make this difference visible.

A new hash computed from an untracked file is a fingerprint for later change detection, not proof that the original download finished. Remote Content-Length, ETag, or successful range responses are not sufficient completion evidence by themselves. New server checksum integration and a mandatory media probing dependency are outside this version.

Temporary names including `.part`, `.partial`, `.tmp`, pending downloader temporary files, and zero length MKVs never auto complete. Files named `.mkv` can also be incomplete. A valid MKV header and a playable video are not enough. Owner acceptance is disabled for known partials, active files, and failures against trusted evidence. If you accept a file without historical evidence, store the decision, timestamp, fingerprint, and evidence level separately from the legacy trusted manifest.

Before and after hashing, compare device, inode, size, modification time and change time. Changes invalidate the result. Trusted receipt recovery commits a manifest record before clearing a receipt, using the existing recovery convention. Preserve malformed records and surface them for review; do not silently substitute an untrusted backup.

### Content identity and quality

Keep three concepts separate:

| Concept | Purpose |
| --- | --- |
| Logical content identity | Project URL identity, collection identity, season, content kind, episode or movie identity, and explicit edition or language distinctions |
| Release candidate | A particular filename, codec, source, release group, resolution, and destination |
| Mirror set | Alternative URLs for the same release candidate, not different encodes of an episode |

Keep existing file keys and queue IDs as legacy identifiers. Add a versioned logical content ID and map old choices to release candidates. Do not rewrite all IDs or manifests when matching rules change. An unresolved mapping holds that item for review.

Normalize known uploader variants such as `Hi10` and `Hl10`, case, separators, resolution, recognized source tags, release groups and CRC metadata for comparison. Extract explicit episode forms such as `_-_13_`, `S02E13`, and revisions such as `01v2`. Revisions remain release metadata, with no automatic replacement of an already satisfied episode in this version. Keep OVA, special, opening, ending, movie, season, cut, and explicit language distinctions. Unknown tokens are retained rather than discarded.

Use structured page tables, captions, headings, and episode labels as additional evidence. Never merge solely because two files have the same episode number. A project with multiple collections must have a resolved collection association first. Titles such as `Aoi Bungaku` and `Aoi Bungaku Series` can use a stored project scoped alias, proposed from a unique normalized title relationship and accepted in preview. Do not globally strip arbitrary words or use fuzzy title similarity to auto merge.

Changed section IDs or folder labels map through stable content associations. If a section cannot be mapped uniquely, require review. A local file outside a legacy expected destination can satisfy content through its recorded actual path without being moved.

Default selection is highest resolution per resolved logical identity. Ties prefer an explicit file choice, then a trusted existing matching release, then stable candidate ordering. Mirrors still group only the same release. Failed 1080p links do not cause a downgrade to 720p. Keep the earlier user rule of failing the chosen quality when all its mirrors fail.

Under Highest available, a completed local copy with resolution at least the current selected target satisfies that item. A new higher resolution target remains an upgrade opportunity and is not silently marked satisfied by a lower quality file. Explicit quality choices require that selected resolution by default. Unknown resolution or conflicting edition metadata holds the match for review.

Amagami must resolve 13 regular episodes and 7 specials separately. The supplied HTML has 20 `href` MKV candidates in 1080p. Its 13 720p entries use `data-href`, which the current parser ignores. Preserve that behavior in the first slice, and test historical 720p queue entries separately. General `data-href` extraction is not required for reconciliation and must not quietly revive disabled links.

### Data model

All timestamps use UTC; the UI renders browser local time. All paths are relative to the configured root. IDs are generated UUIDs except existing project IDs and deterministic versioned content IDs.

| Entity | Key fields and relationships |
| --- | --- |
| Root | `id`, canonical mount path, persistent random marker ID, last confirmed device and inode, availability, last successful inventory generation. One root to many files. |
| File | `id`, `root_id`, unique relative path, device, inode, size, mtime_ns, ctime_ns, discovery generation, partial flag, readability, optional hash and hash fingerprint. Index basename and fingerprint. |
| Evidence | `id`, `file_id`, kind, legacy manifest path or receipt source, expected size and optional trusted SHA256, observed fingerprint, verification date, acceptance date, evidence version. Never infer trusted provenance from a newly generated hash. |
| Content | Unique `(identity_version, project_id, collection_id, season, kind, episode_or_movie, edition)` represented by deterministic `content_id`. Preserve the components for explanations. |
| Association | Unique `(catalog_generation, content_id, file_id)`, chosen candidate, confidence reason, evidence reference, outcome, approval and revision. One file may only satisfy distinct content items after explicit approval for a real multi episode release. |
| Alias | `project_id`, collection scope, original label, canonical label, approval date, rule version. No global user aliases in version one. |
| Job and proposal | Job ID, state, options, catalog revision, manifest signature, inventory generation, counters, cursor, error summary, and immutable paged proposal rows. Proposal row stores before and after values plus expected file fingerprint. |
| Apply journal | Unique operation ID, proposal revision, before and after revisions, staged compatibility writes, backup path, phase, completion flag. No duplicated apply for the same proposal. |
| Catalog generation | Generation ID, active flag, creation date, old generation, preserved preferences mapping, and backup association. Only one active generation. |

SQLite uses `PRAGMA user_version` and ordered migrations. Existing JSON formats remain readable. New associations reference old manifest evidence; they do not fabricate old style checksum records for unverified files. Owner accepted files stay in the new evidence store. New completed downloads continue writing the legacy manifest and then invalidate inventory associations for that path so the index can refresh idempotently.

### Jobs, concurrency and resource use

Job states: queued, discovering, matching, awaiting_review, verifying, ready_to_apply, applying, complete, cancelling, cancelled, interrupted, failed. Verification returns to a refreshed review before apply. Invalid transitions return a conflict.

Use a dedicated single worker thread, bounded queues, and a dedicated SQLite connection in that thread. Filesystem discovery uses streamed directory iteration and batched SQL writes, not a list of all files in memory. Default batch is 250 rows. Return at most 100 proposal rows per API page. Check cancellation at every batch and hash chunk boundary. Persist discovery and verification progress at least every 2 seconds. Never hold the application state lock while traversing files or hashing.

Only one reconciliation or rebuild job runs at a time. Downloads, monitoring starts, scheduled starts, catalog refreshes, and page scans are mutually exclusive with discovery, matching, verifying, and applying. Reject conflicts without implicitly stopping another job. Idle preview allows normal work, but any catalog, manifest, queue, evidence, or root revision change invalidates it. Applying rechecks all relevant fingerprints and revisions.

A rebuild holds a maintenance lease identified by its job ID. Its own refresh, page scan, and reconcile stages use internal calls carrying that lease; they do not invoke conflicting public jobs or block themselves. All independent start paths reject work while the lease is held. Release the lease on completion, cancellation or failure. On boot, journal recovery runs before automatic jobs, and interrupted maintenance remains paused for owner review.

Default discovery does metadata reads only. Verification uses one worker, 1 MiB chunks, and a default aggregate read cap of 25 MiB/s, editable between 1 and 250 MiB/s. No unlimited setting in the first version. Persist settings in the job options. Display bytes needing verification, bytes actually read, elapsed time, and measured rate. Do not estimate an ETA before a useful rate sample or pretend discovery file count is known before traversal finishes.

Target cancellation acknowledgement within 2 seconds at normal local filesystem latency; an unresponsive kernel filesystem operation can delay this and must be reported accurately. Inventory target for a synthetic 100,000 file run: under 256 MiB additional worker RSS and status API p95 below 500 ms, measured on a documented test host, then checked on the unRAID pilot. These are gates to measure, not existing performance claims. Filesystem traversal cost scales with entries; hashing cost scales with bytes read. Do not promise a completion time for 4.6 TB.

Persist a root marker only after the owner confirms the selected mount. Validate it before destructive metadata decisions. If it is absent, the mount is unavailable, or directories are unreadable, mark the job nonauthoritative. Do not tombstone unseen files or mark their projects missing. Only a fully successful inventory may mark absent paths missing. Cancellation or restart retains the preceding authoritative generation. Changed directory cursors are rescanned after restart rather than trusted blindly.

### Apply, queue and rebuild behavior

Applying stages a complete new evidence and catalog generation before changing the active pointer. Persist a recovery journal with the old pointer and exact compatibility file writes, commit the staged SQLite transaction, publish JSON through the existing recoverable transaction mechanism, then activate the generation. Jobs and all consumers remain gated until recovery completes. Use operation IDs and generation checks to resolve either crash boundary idempotently. Never claim atomicity across SQLite and JSON without this protocol and crash tests.

Pending queue entries retain their existing status plus additive `held_reason` or `superseded_by_content_id` metadata. Every start path excludes held and satisfied content, including older queue records without new IDs, which must first be resolved or held. Do not delete completed history, manual URL overrides, or files. Suppressed entries appear under a Superseded filter, with an explanation. A subsequent missing local file requires eligibility recomputation rather than a permanent suppression flag.

Project counters derive from selected logical items and associations. Add `needs_verification`, `ambiguous`, `incomplete`, `missing`, and `satisfied` counts. Downloaded means all enabled selected items are satisfied, with a nonzero selected count. Empty or failed scans never count as downloaded. Ready for download means there are eligible missing items; held matches are reported as Needs attention. Excluded projects never enter Ready for download. Disabled sections do not enter the denominator. Accepted files visibly retain their evidence level even when satisfying a project.

Rebuild preserves current settings, session, exclusions keyed by canonical project URL, quality preferences, monitoring configuration and inventory. Create a private backup of appdata, a consistent SQLite backup, and manifest and receipts before apply. Review backup path and size first; an incomplete backup blocks activation. Keep old queue and monitoring history archived. New pending entries are proposed, not copied blindly into the new active catalog. Explicit rebuild commit records whether to retain old completed history in the active view; recommended default is retain it. Rebuild does not erase seen history or automatically reenable monitoring. The old active catalog continues to serve read requests until activation succeeds.

### API and authorization

Reuse existing authenticated app sessions, same origin protections, request limits, and sanitized error handling. All mutations require the same app authorization as queue changes. Do not expose absolute host paths, private URLs, or credentials in public job responses. Reject absolute paths, traversal, symlinks, and nonregular files; use safe open and stat checks to limit path replacement races.

| Endpoint | Method and inputs | Result and key errors |
| --- | --- | --- |
| `/api/library/reconcile/start` | POST: project IDs or all, relative subtree, mode `discover_and_match` or `verify_selected`, optional prior job and proposal row IDs, hash rate | 202 job ID; 400 invalid input, 409 busy, 503 unavailable root |
| `/api/library/reconcile/status` | GET: job ID | Job state, counters, authoritative flag, revisions, warning summary; 404 unknown job |
| `/api/library/reconcile/results` | GET: job ID, page, size in 10/25/50/100, search, outcome filter | Paged proposals and totals, evidence reasons, actual relative paths |
| `/api/library/reconcile/resolve` | POST: job ID, proposal revision, row IDs, action `assign`, `alias`, `accept_existing`, or `leave_unresolved`, selected candidate fields | New proposal revision and changed rows; 409 stale, 400 invalid or forbidden acceptance |
| `/api/library/reconcile/cancel` | POST: job ID | 202 cancellation requested; durable state or safe checkpoint |
| `/api/library/reconcile/apply` | POST: job ID, proposal revision, reviewed row IDs or all eligible, confirmation | Applied counts and backup ID; 409 stale or busy, 507 insufficient backup space |
| `/api/library/rebuild/start` | POST: preserve settings true, confirmation | 202 staged rebuild job; no active catalog removal |
| `/api/library/rebuild/discard` | POST: job ID | Discards unactivated staging metadata only |
| `/api/library/rebuild/commit` | POST: job ID, proposal revision, retain completed history true, confirmation | Activates backed up reconciled generation, never starts downloads |

First version reports interrupted jobs and offers Restart from checkpoint; it does not silently restart long verification on container boot. Status reads are lightweight and cache counters. Existing snapshots expose the active library generation and changed project IDs, allowing React to update without loading the entire inventory.

Keep evidence, approved aliases, applied associations and reset backups until explicit owner cleanup. Retain the last three unapplied proposal sets; before removing an older set, show its job ID and require explicit discard if it contains unresolved manual decisions. Do not truncate a running inventory silently when a configured safety limit is reached. Start with a limit of one million file entries per root and a 1 GiB free space reserve on appdata; reaching a limit pauses with a clear explanation. These are reviewed safety defaults, not a promise of supported scale.

### Value sourcing

| Displayed or applied value | Named source |
| --- | --- |
| Project and section choices | Current catalog or staged freshly scanned generation |
| Local filename, destination and byte counts | Root scoped inventory stat records, fingerprint and relative path |
| Episode, season, type, resolution and alias explanation | Versioned parsing rules, page structure, stored approved aliases and candidate metadata |
| Completion and confidence badge | Evidence record and current file fingerprint, never filename alone |
| Missing and ready counts | Fully enumerated generation, enabled selected content and shared satisfaction resolver |
| Progress and rate | Durable worker counters, monotonic elapsed time, measured bytes read |
| Proposed queue suppression | Existing queue entries resolved to satisfied logical content |
| Backup destination and size | Server allocated private backup ID, successful copy and consistent DB backup metadata |
| Apply eligibility | Captured revisions, current revisions, fingerprints and authorized reviewed decisions |

### React UI

Add a Library tools button to the existing Project library header. Reconciliation opens a shadcn Sheet for options and a dedicated result view with a full data table. Use search, outcome and project combobox filters, a searchable row count combobox, pagination, row selection, expandable evidence details, and Lucide actions with accessible labels and tooltips.

Show compact progress and Cancel near the job controls, and one Toast for a new completion or error. Do not replay historic error Toasts on refresh or show a notification for every file. Display unverified and ambiguous counts explicitly. Bulk acceptance opens a Sheet listing the exact files and evidence warning; known partial files are not selectable for acceptance. The rebuild confirmation describes metadata affected, preserved assets, backup destination, and the absence of automatic downloads. Keyboard focus returns to the invoking control after a Sheet closes. Use existing Light, Dark, and System theme behavior.

## Build plan

Each slice includes backend behavior, a usable React surface, meaningful tests, and a demonstration before continuing. No stable release is implied.

| Slice | Work and files | Exit condition | Criteria |
| --- | --- | --- | --- |
| 1. Safe discovery preview | Add `inventory.py`, SQLite schema and reader, `reconciliation.py` job status, route actions and React inventory Sheet/table, types and API client | One selected subtree inventories without hashing or changes to completion, survives browser close, handles cancellation | AC-1, AC-7, AC-9, AC-12, AC-13 |
| 2. Evidence and completion | Add `completion.py`, manifest and receipt adapters, fingerprint checks, selected hash verification and owner acceptance policy; wire preview badges | Trusted files recognized; untracked and partial files held; moved matches need approved identity and trusted verification | AC-2, AC-3, AC-7, AC-9, AC-12 |
| 3. Content matching | Add `content_identity.py`, parser metadata extraction, scoped aliases and preserved release/mirror identities; persist remapping proposals | Aquarion, Aoi Bungaku, and Amagami examples pass; seasons, specials, revisions, and ambiguous collections remain distinct | AC-4, AC-5, AC-7, AC-14 |
| 4. Apply and shared eligibility | Add recoverable apply journal, all start path guards, catalog counters and cache invalidation in `web.py`, `runtime.py`, `monitoring.py`, and CLI completion reads | Reviewed apply changes status and queue eligibility once; completed items never transfer again; stale previews fail | AC-2, AC-5, AC-6, AC-8, AC-11, AC-12 |
| 5. Catalog rebuild | Add staged catalog generations, private backup and restore tools, rebuild Sheet and routes, preserve settings and history mappings | Rebuild can be discarded or applied; rollback restores metadata without moving videos; no download starts | AC-2, AC-7, AC-9, AC-10, AC-11, AC-13 |
| 6. Pilot and distribution | Add documentation, consistent SQLite backup checks, resource benchmark, source bundle rules and update guide | One unRAID project pilot passes, then metadata discovery of full library, then explicit full apply; reports retained | AC-1 through AC-14 |

## Migration plan

Recommend a feature flag and additive state migration. Snapshot current metadata first. Keep legacy manifests unchanged during discovery and preview. Add the index and identity mapping alongside existing state, then enable all consumers together only after verification. Preserve existing file keys, user choices and URLs as provenance.

Before activation, bump the private appdata format from 3 to 4 so older images reject state they cannot safely interpret. Add versioned validators for optional queue metadata and generation pointers. Use atomic backup and recovery operations, and ship a tested rollback procedure that restores the matching complete appdata snapshot and manifest. Never downgrade state by changing only the Docker image. Do not restore a stale manifest over downloads completed after the snapshot without first saving and reconciling those new records.

No video copy is required for the metadata backup. Full disk failure recovery still requires separate media backups. A full appdata reset remains unsafe unless the inventory and evidence backup has been exported and validated. The supported Rebuild action preserves these records and is the recommended path.

## Consequences

You gain recoverable library rebuilds and consistent queue eligibility. Disk contents remain untouched, and partial files stay distinguishable from completed downloads.

The feature adds an indexed state store, schema migrations and recovery testing. Some imported files will remain unverified because their original completeness cannot be proven. Strict hashing can take many hours across 4.6 TB and must remain selective. Files with missing collection context or conflicting titles require manual decisions. The exclusive maintenance window pauses automatic work while reconciliation is active.

## Follow-up

Review the defaults before implementation: conservative unknown file handling, optional explicit owner acceptance, SQLite index placement, exact semantics of explicit quality choices, and the maintenance window. These recommendations have not been individually ratified.

No new tool installation or external service is required by this draft. No scope feature is enrolled. A second model review can inspect decision completeness after you review the draft, but none has been run or authorized.

## Rationale

Reasoning and existing behavior are recorded in `rationale.md`. Test coverage and the unRAID pilot procedure are in `verify.md`.
