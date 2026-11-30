# Reconciliation verification and unRAID pilot

## Automated acceptance matrix

| Scenario | Expected result | Criteria |
| --- | --- | --- |
| Existing manifest and files at original paths | Recognized after fresh page scans and clearing completed queue history | AC-2, AC-6 |
| Changed mirror, signed URL or page title | Completion remains associated with the same local content | AC-2, AC-4 |
| File moved into another season folder | Proposal shows actual path; approved unique mapping plus trusted size and hash recovers completion without moving the file | AC-1, AC-2, AC-7 |
| Untracked valid and playable MKV | Needs verification, no automatic completion and no automatic replacement download | AC-3 |
| Partial MKV with normal extension and valid header | Unverified without prior evidence; incomplete if trusted size or hash mismatches | AC-3 |
| Zero bytes, `.part`, `.partial`, temp file, corrupt receipt | Never completed or accepted automatically | AC-3, AC-12 |
| Same size but changed bytes | Fast recognition disclosed as historical only; strict verification fails, transfer reuse refuses overwrite | AC-3, AC-12 |
| Local hash computed with no old trusted hash | Remains unverified, new hash is only a fingerprint | AC-3 |
| File changes during hashing | Result discarded, retry or attention shown | AC-3, AC-12 |
| Aquarion, Aoi Bungaku and Amagami fixtures | Logical episode matching unifies approved equivalents; regular and special items remain separate | AC-4, AC-5, AC-14 |
| Two series both have episode 01 under one project | Collection context prevents a false merge; unresolved context yields ambiguity | AC-4 |
| Movie, OVA, opening, ending, dual language or alternate cut | No accidental collapse into a regular episode | AC-4 |
| Existing 1080p copy and old pending 720p entry under Highest available | Project satisfaction and all start paths suppress redundant 720p, preserving history | AC-5, AC-8 |
| New 2160p target with only 1080p local | Upgrade remains missing, no false satisfaction | AC-5 |
| Explicit 720p selection and only 1080p local | Follows documented exact quality override, not an accidental global policy | AC-5 |
| Failed selected quality mirrors | No silent fallback to lower quality | AC-5 |
| Full inventory interrupted or root unmounted | Previous authoritative generation retained, no mass missing classifications | AC-9, AC-12 |
| Symlink outside root, traversal or race replacing a path | Blocked without reading or changing outside the mount | AC-1, AC-12 |
| Readonly directory or permission error | Visible error, not a missing file | AC-12 |
| Preview revision stale after queue or catalog change | Apply returns conflict with no partial changes | AC-7, AC-11 |
| Repeat apply or crash at every journal boundary | Idempotent recovery, one generation active, no duplicated queue effects | AC-11 |
| Rebuild cancelled before commit | Old catalog remains active and media checksums and paths unchanged | AC-1, AC-10 |
| Rebuild with session, aliases, exclusions, manual overrides, monitoring and schedule | Settings retained, no automatic start, history archived or retained as reviewed | AC-8, AC-10 |
| No enabled items or failed scan | Never labeled Downloaded | AC-6 |
| Unauthenticated mutation or oversized page | Rejected using existing authorization and input limits | AC-12, AC-13 |
| Close browser and reopen, theme change, keyboard navigation | Job resumes visibly, no repeated historic Toast, focus and accessibility labels remain correct | AC-9, AC-13 |
| Synthetic 100,000 file tree | Resource and latency targets measured; bounded result pages and no video reads during default discovery | AC-9, AC-14 |

Run Python unit and integration suites on the supported Python 3.12 image, frontend Vitest, TypeScript checking, production build, source bundle validation, and browser verification. Add crash tests against real SQLite plus actual filesystem transactions, not mocks of the commit protocol. Record tested image digest, commit, host resources, file count, bytes hashed, timings, extra RSS and API latency. Repeating previously passing suites requires new changes or unresolved failures.

## unRAID pilot

1. Record the current image and actual `/config` and `/downloads` mappings. Stop active work and pause scheduled and monitored starts. Preserve current appdata, manifest, receipts and a consistent inventory backup if one exists.
2. Deploy the feature test image with the reconciliation flag disabled, retaining the original mount mappings. Do not run another application instance against the same writable state.
3. Enable reconciliation for one project with known completed 1080p files and historical failed 720p queue entries. Confirm actual paths and a valid root marker. Keep all video files in place.
4. Run discovery and preview only. Check that no video content was read in metadata mode, no videos changed, and no downloads started.
5. Check counts and episode details against your known files. Choose selected strict verification for a small sample and observe the configured read budget. Test a copy of an intentionally truncated fixture, never alter a real completed video for this test.
6. Apply only the reviewed pilot rows. Confirm all start paths exclude satisfied content. Try the pilot's remaining items only, never Start all during validation.
7. Cancel and restart a test job, reload the UI, and restart the container at a supported checkpoint. Verify the result and durable journal recovery. Perform fault injection on disposable fixture state rather than on your live 4.6 TB library.
8. Run full metadata discovery and matching. Review unmatched and ambiguous counts. Selective verification may follow; a full byte scan is never implicitly selected.
9. Start a staged catalog rebuild only after the pilot succeeds. Preview fresh scans against the preserved inventory and aliases. Confirm exclusions, selected sections, quality choices and historical completion.
10. Verify the backup, commit the rebuild, and inspect representative project counts before resuming automatic work explicitly. Retain the old generation and backup until you approve the result.

## Rollback

Stop the test image before restoring state. Save the current state and any newly completed download records before a restore. Restore a matching complete metadata snapshot and prior image, keeping videos untouched. If new downloads occurred after the snapshot, retain their receipts and evidence for reconciliation rather than overwriting them with old records. A rollback is not accomplished by deleting only the new SQLite database or changing only the Docker tag.

## Release gates

All acceptance criteria need recorded evidence. No full library apply before the pilot passes. No completion claim for unknown partial files. No release while state recovery, stale preview rejection, or shared queue eligibility fails. Publishing a versioned test image and updating the installed NAS remain separate deployment actions after implementation, not part of this planning task.


## Observed validation, 30 November 2026

The runtime source used for this pilot is an uncommitted working tree on `feature/react-typescript-ui`, based on `3f51c76`. It is not a published release.

* Backend: `.venv/bin/python -m unittest discover -s tests` passed 232 tests in 35.916 seconds. Running the same suite inside the restricted sandbox first failed five integration tests because sockets and Chromium could not start. The complete run with those capabilities enabled passed without code changes.
* Frontend: 29 tests, TypeScript checking, production build and formatting checks passed before freezing the source bundle.
* Real browser fixtures: `tests/e2e.py` and `tests/e2e_reconciliation.py` passed. Screenshots are under `/tmp/hi10-scroll-e2e` and `/tmp/hi10-reconciliation-e2e`. The reconciliation fixture exercised preview evidence, reload, apply, no download side effects, project choices, dark theme and mobile layout.
* Main scrolling: the actual unRAID UI at `http://10.0.1.100:8091` was opened in Chromium. Scrolling the inner main element changed its scroll position while `window.scrollY` remained zero and the header and footer bounding boxes stayed unchanged. Screenshot: `/tmp/hi10-nas-main-scroll.png`.
* Synthetic inventory: 100,000 disposable files took 15.63 seconds, added 5.8 MiB peak RSS and read zero video bytes. Sampled status operation p95 was 83.37 milliseconds. This measures the local inventory operation, not HTTP response latency or the full NAS library.
* Fresh context code review: `docs/reviews/2026-11-30-reconciliation.md` records the fixes and final approval. Different writer and reviewer model identity was not independently established, so this does not claim that stronger review gate.

### Installed pilot image

Image: `hi10-downloader:reconciliation-test-688a96cc807f`

Image ID: `sha256:630198e8426b2dcf6f8fffb417e0af071a096b4b863d6ddf6ca49406c31ab600`

Source archive SHA256: `688a96cc807ff21fb8bd3456d199266c594ae75774ad8d4a5d55a1a9d3df6de1`

Private external backup: `/mnt/user/appdata/hi10-backups/before-reconciliation-20261130-142233`

Retained stopped original container: `hi10-downloader-before-reconciliation-20261130-142233`

The original `/config` and `/downloads` mappings, port 8091, user and container security settings were preserved. The existing unRAID template now references the test image. The container reported healthy. One resource sample during initial library restoration reported 40.41 percent CPU and 109.1 MiB memory; this is not a sustained load benchmark.

Full library discovery, a fresh catalog rebuild, full library apply, live fault injection and resuming automatic work have not been performed. The existing 2,540 project catalog and video library remain in place. Full acceptance and stable release gates remain open.


### Performance regression found during the pilot

The first live apply succeeded, but the following status request timed out because apply cleared all cached project summaries even for a single selected project. A reproduction test, `test_scoped_apply_preserves_unaffected_project_summaries`, failed before the fix. Scoped apply now retains unrelated summaries because the corresponding associations are copied unchanged into the new generation. Rebuilds and unscoped applies still invalidate all affected summaries.

After the fix, all 233 backend tests passed in 35.944 seconds, including 39 reconciliation tests. The replacement source bundle passed checksum and private state exclusion validation.

Replacement image: `hi10-downloader:reconciliation-test-1c28a625f5b1`

Replacement image ID: `sha256:04d1c3e776e1bb35a4e16a365374925ce62b2e2ee3f750ea68895eb673860dfa`

Replacement source archive SHA256: `1c28a625f5b1f81e328e653a0837aa5b7a5254aad6966c1f7e2a90f530d52b00`

The initial pilot found 20 recorded complete files, consisting of 13 regular episodes and seven specials, all selected at 1080p. Discovery read zero video bytes. Selected strict verification then read 133,984,885 bytes for episode 13, capped at 25 MiB/s, and matched its historical SHA256 checksum. The reviewed metadata transaction completed with no pending recovery journal. The next status poll exposed the cache regression described above, so an updated deployment and another scoped apply check follow before claiming the pilot complete.


The replacement image passed all 39 reconciliation tests on its own Python 3.12 runtime on unRAID, using disposable fixtures, `--network none`, and no live library or appdata mounts. Runtime: 31.056 seconds. A focused followup review found no issue with scoped invalidation and reran four targeted cache, subtree, crash recovery and rebuild tests successfully.

The corrective deployment retained a second private metadata snapshot at `/mnt/user/appdata/hi10-backups/before-reconciliation-20261130-143258` and the first test container as `hi10-downloader-before-reconciliation-20261130-143258`. The original prefeature backup and container from 14:22 remain available separately. Both images use port 8091 and the same existing mount mappings, with only the current container running.


### Final scoped pilot result

The corrected image completed the repeated scoped discovery and apply in 18.291 seconds after catalog restoration finished. The first actual HTTP state request after apply returned in 0.041 seconds. This is one observed request, not a p95 measurement.

The resulting Amagami SS Plus project had 20 selected files, 20 complete, zero remaining, zero eligible missing and zero needing verification. Nineteen records retained historical completion evidence and one retained strict checksum verification. The 13 alternate 720p links did not become selected downloads. The catalog still contained 2,540 projects, the queue remained empty and automatic work remained held.

All 20 video path, size, inode and modification time fingerprints were unchanged across the final pilot. The complete manifest SHA256 was unchanged from before the first discovery. The pilot did not move, overwrite or download media. Only the selected episode 13 sample was read for strict verification, as recorded above. Result metadata is saved privately on the NAS at `/config/reconciliation-pilot-result.json`.

Initial catalog restoration on the NAS took several minutes and remained visible in the UI. This pilot does not establish a fast startup bound for the entire library, full apply latency, complete verification of 4.6 TB, or a stable release gate. The root marker and completion index remain protected app metadata and must accompany backups after activation.
