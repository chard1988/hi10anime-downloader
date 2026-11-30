# 0002. Project catalog controls and dashboard charts

**Date**: 2026-11-30
**Status**: In Progress

## Summary

You can back up and remove every project from the UI, then fetch a fresh list from Hi10. Downloaded videos and their completion evidence remain available. The theme uses an icon menu and project metrics use shadcn area charts. Storage uses a pie chart with an honest mixed library category because Shoko owns movie and series classification.

## Context

The existing catalog supports refresh and staged rebuild but has no explicit clear command. Metrics have current counts only. Existing storage has no authoritative movie or series category. The user confirmed files are mixed and Shoko handles separation.

## Requirements

* AC-1: A Sheet requires the exact phrase REMOVE PROJECTS before catalog removal. A metadata backup must succeed first. Active work blocks removal. Videos, manifests, receipts, completion associations, preferences, exclusions, monitoring configuration and queue history survive.
* AC-2: After removal the list is empty. Refresh fetches current Hi10 projects with scan results cleared, stable folders and saved preferences preserved. Existing stale detail files cannot silently restore old scan results after restart.
* AC-3: Light, Dark and System are radio choices in an accessible icon button dropdown menu. Persistence and system media changes continue to work.
* AC-4: Four existing counts remain visible and gain area charts using actual hourly recorded observations. History persists across restarts, is bounded to 90 days, and is not fabricated before the first observation. Partial restoration does not become a history sample.
* AC-5: Storage refresh is an explicit cancellable background metadata walk, never a walk during ordinary state polling. It does not follow symlinks, read video contents or count partial files as complete. Errors retain the previous result and are visible.
* AC-6: Storage pie categories are Anime files (mixed), other used space and free space from the download filesystem. It names its measurement scope and timestamp. Movies and Series are not guessed. Inconsistent filesystem accounting shows an explanation rather than an incorrect pie.
* AC-7: Existing scroll behavior, responsive layout and themes remain usable. Authenticated routes reject invalid input and destructive actions without confirmation.

## Decision

Implementation skills: architect and develop. Extend the current Python service and React UI in place. Use the official shadcn Chart component and Recharts, existing Sheets, cards and dropdown components. Keep reconciliation enabled as the prerequisite for catalog reset so its backup and automatic work hold can be reused. No Shoko integration or stable release is part of this slice.

## Feature design

| Value | Source |
| --- | --- |
| Current project and file counts | The same selected project summaries currently rendered in the library |
| Historical series | Private dashboard-history.json, one actual observation per UTC hour, last 90 days, maximum 2160 observations |
| Anime bytes | Explicit descriptor based walk of existing .mkv files under the configured download root, unique device/inode, excluding temporary suffixes |
| Used, free and total bytes | Download filesystem disk_usage, cached briefly, with measurement scope disclosed |
| Other used bytes | Reported used bytes minus measured Anime bytes, only when compatible |
| Catalog reset backup | Existing reconciliation metadata backup with its backup identifier returned in job status |
| Fresh entries and labels | Hi10 project listing after explicit Refresh projects |
| Stable folders and saved preferences | Reset project stubs retained in private project detail files |

Reset runs as library maintenance and holds automatic work. It backs up before replacing each detail record with an unscanned settings stub and clearing active catalog entries in the existing durable JSON transaction. It leaves the completion generation and video files intact. The UI recommends Refresh projects, Scan all pages, and Library tools review afterward. No reset is executed against the NAS by development tests.

## Build plan

1. Add persisted metric history and cached storage measurement routes, with bounded inputs and background cancellation (AC-4 through AC-6).
2. Add backed up catalog clear and fresh refresh behavior with retained settings stubs (AC-1, AC-2, AC-7).
3. Build theme icon menu, chart cards, storage chart and reset Sheet (AC-1 through AC-7).
4. Run meaningful backend, frontend, build and browser checks on disposable state (AC-1 through AC-7).

## Options considered

A staged rebuild remains available for keeping the active catalog during scanning. The requested explicit removal is added separately. Pure decorative sparklines were rejected because they imply nonexistent history. Guessing Movies from titles or filenames was rejected because it conflicts with Shoko as the classification authority.

## Rationale

Reuse the existing safety and UI primitives while keeping filesystem work out of frequent polling. Preserve original completion evidence for the user's large existing library.

## Consequences

History starts on first use. A filesystem walk costs metadata I/O and happens only when requested. The mixed storage category cannot provide a Movies and Series split without a future Shoko integration. Filesystem totals on unRAID describe what the download mount reports, not a claim about the physical array's full capacity.

## Follow-up

Optional Shoko integration for authoritative movie and series storage classification. No dependency on that integration for these controls and charts.

## References

* https://ui.shadcn.com/charts/area
* https://ui.shadcn.com/charts/pie
* https://ui.shadcn.com/docs/components/base/chart


## Validation record

Validation used disposable state and fixture videos, with no catalog removal on unRAID.

* Backend suite: 242 tests passed in 36.714 seconds, including reset confirmation, failed backup, active downloads, fresh refresh after restart, committed reset recovery, public storage cancellation, actual hourly observations, retained measurement on failure, no video reads, no followed symlinks, hard link deduplication and no directory walk on status polling.
* Frontend: 32 tests passed, TypeScript and production build passed, and formatting checks passed.
* Real Chromium: `tests/e2e.py` passed mouse theme selection, saved theme after reload, live System changes, existing queue actions, mobile layout and main content scroll checks. `tests/e2e_reconciliation.py` passed discovery and apply, storage refresh, mixed storage legend, exact removal confirmation, empty catalog and unchanged fixture videos. No browser errors or CSP violations remained. Screenshots are under `/tmp/hi10-dashboard-e2e` and `/tmp/hi10-dashboard-reconciliation-e2e`.
* Focused code review identified missing storage stop support and committed reset recovery status. Both were fixed with regression tests. Followup verdict: Approve. This was a separate read only reviewer, without independently establishing a different writer model identity.

Unexercised: deployment of this slice on unRAID, measurement of the entire real media tree, a live catalog reset and fresh site scan. No stable release or git push was performed. History begins on first use; there is no fabricated earlier history. Movies and Series separation remains a future Shoko integration.


## Dashboard page adjustment

The owner requested a dedicated Dashboard on 30 November 2026. It is the default landing page, with its own sidebar navigation and lazy loaded chart bundle. Projects retains project controls, quality preference and the project table, without metrics or charts. Partially downloaded means `complete > 0` and `remaining > 0` among selected files. It is a display status and dedicated filter, while Ready to download continues to include all eligible missing items. Excluded, restoring and active scan states retain precedence. The existing file evidence and completion resolver remain the source of counts.
