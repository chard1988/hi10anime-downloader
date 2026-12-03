# Hi10 Download Manager

A self-hosted Hi10 project scanner and MKV download manager with a React/TypeScript web interface and a Python CLI. Discover projects, choose video quality, manage a persistent queue, and reconcile files you already downloaded.

**Current version: 0.4.0-beta.2, Linux/amd64 testing prerelease.** Security findings and embedded-browser compatibility limitations remain disclosed in the [release reports](https://github.com/chard1988/hi10anime-downloader/releases/tag/v0.4.0-beta.2). This is not a stable release or a Community Applications listing. Use a private LAN/Tailnet or an appropriately configured HTTPS reverse proxy. ARM and integrated unRAID Tailscale hooks are not advertised as validated.

This project is independent of Hi10. Use it only for content you are authorized to access and download. Supported direct HTTP(S) MKV links and recognized wrappers can be resolved; unsupported hosts, announcement pages, archives, or changed website markup may require additional resolver support.

## Contents

- [Install and open the application](#install-and-open-the-application)
- [First download: quick start](#first-download-quick-start)
- [Navigation and themes](#navigation-and-themes)
- [Connect your Hi10 account](#connect-your-hi10-account)
- [Dashboard and storage charts](#dashboard-and-storage-charts)
- [Manage projects](#manage-projects)
- [Manage downloads](#manage-downloads)
- [Download link validation and repair](#download-link-validation-and-repair)
- [Monitor projects for new episodes](#monitor-projects-for-new-episodes)
- [Recognize existing downloads](#recognize-existing-downloads)
- [Clear or rebuild the project catalog](#clear-or-rebuild-the-project-catalog)
- [Background work, stopping, and restarts](#background-work-stopping-and-restarts)
- [Update, back up, and restore](#update-back-up-and-restore)
- [Troubleshooting and common questions](#troubleshooting-and-common-questions)
- [Command-line usage](#command-line-usage)
- [Development and further documentation](#development-and-further-documentation)

## Install and open the application

### Docker and unRAID

Published versioned image:

```sh
docker pull ghcr.io/chard1988/hi10anime-downloader:0.4.0-beta.2
```

Follow the [unRAID installation and upgrade guide](docs/UNRAID_INSTALL.md) for the template, installation commands, and existing-container updates. You do not need to uninstall the app or delete appdata to upgrade.

| Container setting | Purpose |
| --- | --- |
| `/config` | Private, persistent appdata: session, project catalog, queue, settings, completion index, and backups. |
| `/downloads` | Your actual download library, project folders, manifest, and receipts. |
| Container port `8080` | Web interface. Map it to an unused host port. |
| `HI10_WEB_PASSWORD` | Password for unlocking the app, separate from your Hi10 website password. |
| `HI10_RECONCILIATION=1` | Enable Library tools for existing-file discovery, reviewed completion recovery, and catalog reset/rebuild. |

The image runs as UID `99`, GID `100`. Both mappings must be writable by that user. A documented `--user` override is supported when its config, downloads, and `HOME` are writable. Existing host folders are not recursively chowned by the installer.

Recommended container parameters:

```text
--init --shm-size=1g --stop-timeout=75 --cap-drop=ALL --security-opt=no-new-privileges
```

Open `http://<server-ip>:<host-port>`. For example, if host port `8091` maps to container port `8080`, use `http://<server-ip>:8091`.

If `HI10_WEB_PASSWORD` is blank, the app generates a password in `/config/web-password.json`, available through your private host appdata mapping. It is not printed in logs. Never share that file or publish appdata.

The source bundle's `install.sh` pulls the published image and installs an unRAID template. It preserves existing templates and data; `--build-local` is an explicit source-testing option. Only beta and versioned images are published, with no `latest` or stable channel. If an anonymous pull is denied, see the guide's package-visibility instructions rather than placing a token in a public template.

### Docker Compose

Create writable `appdata` and `downloads` directories, copy `.env.example` to a private `.env`, and set a unique `HI10_WEB_PASSWORD`. Then run:

```sh
docker compose up -d
```

The provided Compose configuration binds the WebUI to `127.0.0.1:8080`. Choose a deliberate LAN binding or reverse proxy if you need remote access.

To enable Library tools, add `HI10_RECONCILIATION: "1"` under the service's `environment` mapping and recreate the service. Setting it only in `.env` does not pass it into the supplied Compose service automatically.

To build from source instead of pulling the published image:

```sh
docker compose -f compose.yaml -f compose.build.yaml up -d --build
```

A local build can differ from the published image digest.

### Local source installation

The tested release target is Linux and Python 3.12. Build the frontend using Node 24 and pnpm 11.25.0 before starting the Python service:

```sh
pnpm --dir frontend install --frozen-lockfile
pnpm --dir frontend build
python3 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements.lock
.venv/bin/pip install --no-deps --no-build-isolation -e .
.venv/bin/python -m playwright install chromium
.venv/bin/hi10-web --host 127.0.0.1 --port 8080
```

Open `http://127.0.0.1:8080`. Default local appdata is `.hi10`, including `.hi10/web-password.json`. To enable Library tools, start the same service with `HI10_RECONCILIATION=1` in its environment. Other platforms and Python versions remain development conveniences until separately validated.

## First download: quick start

1. Open the WebUI and unlock it with the **application password**.
2. Open **Account & session**, import a working Hi10 session, and confirm that the session is connected.
3. Open **Projects** (the sidebar calls it **Project library**) and click **Refresh projects**.
4. Select a few project checkboxes and click **Scan selected pages**. Wait for the scan to finish.
5. Review the default/project quality preference and open **Review files** for section and individual-file choices.
6. If you already have downloads, [reconcile those files](#recognize-existing-downloads) before starting a new batch.
7. Select the projects you want and click **Add to queue**. This opens Downloads but does not start a manual batch.
8. In **Downloads**, use **Settings** if needed, then click **Start downloads**, or select individual file rows and click **Start selected**.
9. Review failed rows, repair links where necessary, and retry only the affected files.

Start with a small project when testing an installation or recovering an existing library. Keep the container running for downloads, monitoring, and schedules to work.

## Navigation and themes

| Page | What you do there |
| --- | --- |
| **Dashboard** | View current metrics, recorded history, and download-filesystem storage usage. This is the landing page. |
| **Project library** | Refresh the project list, scan pages, select quality and sections, monitor/exclude projects, reconcile local files, and add items to the queue. |
| **Downloads** | Inspect the grouped queue, start/stop work, set limits and schedules, retry failures, edit links, and remove queue entries. |
| **Account & session** | Import, verify, capture, or remove the saved Hi10 website session. |

The header's theme icon opens a dropdown with **Light**, **Dark**, and **System**. The choice is saved in that browser. System follows live operating-system theme changes. Main content scrolls independently of the application header and footer.

**Lock interface** signs out that WebUI session. It does not cancel server-side work or remove your saved Hi10 session.

## Connect your Hi10 account

Your application password unlocks this manager. Your Hi10 website session authorizes access to Hi10 pages and downloads. They are separate credentials.

### Recommended: import your existing browser session

1. Sign in to Hi10 in your normal Chrome or Edge browser.
2. Follow the [Hi10 session exporter instructions](browser-extension/hi10-session-export/README.md) to export that browser profile's session as `session.json`.
3. In the app, open **Account & session → Import session** and select the JSON file.
4. Wait for verification and check the session status before scanning or downloading.

The app saves the imported session in persistent appdata. Closing your browser does not remove it. Website expiration or browser/IP binding can still make a saved session unusable; use **Verify session**, then export/import a fresh session if needed.

Treat exported session files like passwords. `document.cookie` and Save page as do not reliably capture the protected authentication cookies needed for session import.

### Embedded login browser

If the server supports sandboxed Chromium:

1. Choose **Open login browser** in Account & session.
2. Use **Fill login fields**, or enter your credentials in the website view.
3. Complete any CAPTCHA and click the website's **Log In** button yourself. Filling fields does not submit the form.
4. Once signed in, click **Save session** and wait for the app to verify it.
5. Close the embedded browser when finished.

CAPTCHA is not bypassed. Hardened embedded-browser startup remains a beta limitation on some hosts. If it cannot start, use session import; do not enable Privileged or weaken container protections just to make login work.

**Remove saved session** removes website authentication from the server, while retaining the catalog, queue, and downloaded files. It is not needed for a routine project refresh.

## Dashboard and storage charts

The Dashboard shows:

- **Projects in library**: the current catalog size.
- **Downloaded projects**: projects whose selected files are all satisfied, with a nonzero file count and no applicable verification/scan issue.
- **Ready for download projects**: included projects with eligible missing files.
- **Ready to download**: the number of eligible missing files, not the number of projects.

Area charts use actual recorded observations in hourly buckets, with **7**, **30**, and **90 day** views. History persists in appdata and starts with the first observation. A new installation may show only a point until more observations exist. Partial startup restoration is not recorded as a completed library observation.

### Storage measurement

Click **Refresh storage** to run an explicit background measurement. **Stop measurement** requests cancellation. Opening the Dashboard or refreshing the browser does not walk your entire media collection.

The storage donut shows measured **Anime files (mixed)**, **Other used space**, and **Free space**, with reserved/unavailable space when reported. Before measuring, used space is unclassified. The measurement:

- Counts allocated filesystem bytes for `.mkv` files, without reading video contents.
- Skips symlinks and temporary suffixes and avoids double-counting hard links.
- Shows its measurement time; it is not a live per-file inventory or proof of download completeness.
- Retains the last successful result if a new measurement is cancelled or fails.

Capacity describes the configured download filesystem. On unRAID, its reported capacity can differ from the physical array's capacity. If the stored Anime measurement does not fit current filesystem totals, the chart falls back to unclassified used space until refreshed.

Movies and Series are not guessed from filenames. If your files are mixed and Shoko performs classification, a separate Movies/Series storage breakdown requires Shoko metadata, which is not currently integrated.

## Manage projects

### Refresh the list versus scan project pages

| Action | Result |
| --- | --- |
| **Refresh projects** | Fetches Hi10's current project listing. Adds new listed projects and retains existing scan data for projects still listed. It does not scan every project page or download files. Projects removed from the upstream listing may leave the active catalog. |
| **Scan selected pages** | Scans the checked, included projects for supported download links and quality/section information. |
| **Scan all pages** | Scans all included projects in the current catalog. Excluded projects are skipped. |

When Hi10 adds new projects, use **Refresh projects → Not scanned filter → select projects → Scan selected pages**. You do not need to remove the catalog first. Monitoring existing projects does not automatically discover every new project added to Hi10's global list.

Scanning and downloading can run alongside one another. Use **Stop scan** in the operation bar to stop a scan independently of **Stop batch**. Some settings and maintenance actions require the current work to finish first.

### Project statuses

| Status | Meaning and next action |
| --- | --- |
| **Not scanned** | No page scan yet. Scan the project to discover files. |
| **Restoring** | Saved project summaries are being loaded. Let startup restoration finish. |
| **Scanning** | The project's page is currently being scanned. |
| **No files** | The scan found no supported direct MKV files. Inspect the page; it may be an announcement, unsupported link layout, or access issue. |
| **Ready** | Files remain for download. This does not mean every download URL has been tested. |
| **Partially downloaded** | At least one selected file is complete and at least one selected file remains. For example, 13 of 14 episodes completed and episode 14 failed. Review remaining files or failed queue rows. |
| **Downloaded** | All selected files are satisfied and there is at least one selected file. Disabled sections do not have to be downloaded. |
| **Needs attention** | A scan, monitoring, identity, or local-file verification issue needs review. Inspect details or Library tools. |
| **Excluded** | The project is excluded from scanning and queueing. Include it again to resume normal use. |

Excluded, restoring, and actively scanning states take precedence over the ordinary completion label. An included project with both complete and remaining files can display Partially downloaded even when its remaining files need review.

Use the filter combobox for Ready to download, Partially downloaded, Downloaded, Not scanned, Needs attention, Monitored, or Excluded. Ready to download excludes excluded projects. Search, sorting, pagination, and the row-count selector control the visible table; the page checkbox selects that page's rows, not the entire catalog.

### Quality, seasons, and collections

The default is **Highest available**. You can override it per project, per detected section/season, or per file in **Review files**. More specific file choices take priority over section/project/default choices. If a preferred resolution is not available, selection can fall back to the highest available resolution; stale or ambiguous saved choices can instead require review.

Within supported grouping, the app selects one quality for a logical episode and keeps seasons, collection sections, specials, and editions distinct. Detected season/collection folders sit inside the parent project folder. Expand a Downloads row to see the actual full destination rather than assuming a particular folder spelling.

Saved project folders are retained when a later scan changes the page title. Recognized higher-quality completion can satisfy a Highest available selection; explicit quality choices keep their requested-quality semantics. New higher-resolution targets are not automatically satisfied by lower-resolution local copies.

**Quality selection fallback is different from mirror failure:** if all links for the selected quality fail at download time, the mirror checker does not silently switch to a lower resolution.

### Exclude announcements or unwanted projects

Select project checkboxes and click **Exclude selected**. Exclusions persist, skip scans and queueing, suspend monitoring, and remove pending queue records for those projects. Completed files remain on disk.

To undo this, choose **Excluded**, select the projects, and click **Include selected**. Change exclusions while idle. Exclusion is separate from removing a queue entry or clearing the project catalog.

## Manage downloads

### Queue without starting immediately

In Projects, select scanned projects and click **Add to queue**. Manually queued entries wait until you choose **Start downloads**, **Start selected**, or a schedule becomes due. Adding to the queue alone does not start a manual download batch.

Downloads groups files by project. Click a project row to expand its files, then click a filename to expand destination, transfer details, held reason, and the saved failure message. Search and status filters operate across the queue; pagination limits what is loaded and displayed. Row-count controls choose the number of project groups or files shown.

### File selection versus project selection

| Selection/action | Scope |
| --- | --- |
| File checkbox | Selects that file for **Start selected** or **Remove selected**. The file header checkbox selects loaded file rows. |
| Project/group checkbox | Selects whole queue projects for **Remove selected projects** or **Exclude selected projects**, including their files on other item pages. |
| **Clear completed downloads** | Removes completed queue entries only. Failed and pending entries remain, and downloaded files remain on disk. |
| **Remove selected projects** | Removes those projects' entries from the download queue. It does not remove the projects from the library or delete videos. |
| **Exclude selected projects** | Excludes matching library projects and removes their pending queue entries, without deleting completed videos. |

File selections can persist across pages. **Clear selection** resets them. Removing queue history does not erase the separate manifest/completion evidence used to recognize existing files.

### Start, stop, retry, and progress

- **Start downloads** starts the eligible pending queue; **Start selected** starts eligible checked files.
- **Stop batch** requests cancellation of active transfers and leaves pending entries available for a later start.
- The clicked Start button shows a spinner and processed/total count. Processed includes failed attempts, not only successful downloads.
- **Overall speed** is the combined recent incoming video rate across active workers, independent of the current filter/page. A stall can make it decay to zero.
- Filter **Failed** to inspect failures. Use a file's retry icon to retry that item, or select the affected files and use Start selected.
- Hover or focus icon buttons to identify **Retry download**, **View download link**, **Open in new tab**, and **Remove from queue**.

Queue statuses include Queued, Downloading, Failed, Interrupted, and Complete. With Library tools enabled, **Superseded or held** also exposes entries that are already satisfied, no longer match the chosen quality, or need local-file review. Resolve the reason rather than repeatedly retrying a held entry.

Failed rows retain the saved cause and retry count. Older generic errors gain more specific details only after another attempt. Interruptions currently restart the affected transfer from the beginning; byte-range resume is not implemented. Completed files remain recorded.

### Download settings and schedules

Open **Downloads → Settings**:

| Setting | Operation |
| --- | --- |
| Download destination | Shows the container path. Change the host folder through Docker/unRAID's `/downloads` mapping, not through this readout. |
| Download speed limit | Total budget shared by all workers, in decimal **kbps** (kilobits/second). `0` means unlimited. `8,000 kbps` is about `1 MB/s`, not `8,000 KB/s`. |
| Maximum parallel downloads | Choose **1–8** files. Default is one; more workers use more network, memory, and disk resources. |
| **Save transfer settings** | Saves limits for the next batch, including scheduled and monitored batches. It does not start a batch. Stop and restart a running batch to use new limits. |
| Start at a later date and time | Choose a future time in the displayed browser timezone, then click **Schedule start**. |
| **Cancel schedule** | Removes the saved scheduled start. |

Schedules and transfer settings persist across restarts. The container must be running to act on a schedule; an overdue schedule may run after startup. Library maintenance can hold scheduled and monitored starts until you explicitly resume automatic work. Review saved schedules before resuming.

## Download link validation and repair

**Project scanning discovers links; local-file reconciliation matches files. Neither operation tests every remote URL.** Ready or Partially downloaded describes completion, not verified link availability.

When a file has multiple known mirrors for the same selected release and quality, download startup probes those alternatives using the authenticated client. It requests a short byte range and checks for a Matroska/EBML prefix, rejecting HTTP errors, documents instead of video, connection failures, and certificate errors. The first working alternative is used; another validated same-quality alternative can be tried if transfer fails.

A file with one known link has no separate precheck: errors are detected during the actual download. A successful small probe proves availability at that moment, not that an entire future transfer will succeed. If all selected-quality alternatives fail, the item remains failed rather than falling back to a lower quality. Failed links can be retried later; they are not permanently blacklisted.

A hostname mismatch for a mirror such as `masrur.hi10anime.com` is a TLS certificate failure. The app does not disable verification or automatically rewrite that hostname. It can use a valid known alternative, or you can repair the direct URL:

1. Stop running work before editing.
2. In Downloads, expand the affected project and open the file's **View download link** icon.
3. Replace **File URL** with a direct MKV URL for the same episode, edition, and selected quality.
4. Click **Save URL**. The filename and destination stay unchanged; saving marks the item queued without starting it.
5. Retry that file or use Start selected when ready.

Manual URL overrides persist and bypass automatic alternative selection for that entry. You can also rescan the project to discover updated upstream links; pending entries can be refreshed when queued again. Private or expiring URLs and authentication data should not be shared in public diagnostics.

## Monitor projects for new episodes

1. In Projects, use the project's **Monitor** icon, or select project checkboxes and choose **Monitor selected**.
2. Open **Monitoring** in the page header.
3. Choose a check interval, set pause/resume as needed, and save the settings. Use **Check now** for an immediate check of monitored projects.
4. Use the **Monitored** filter to find included monitored projects.

Monitoring can download **existing missing files as well as future additions**, using the project's quality and section choices. The default interval is 60 minutes; the supported interval is 15 minutes to 7 days. Limits are 200 monitored projects and 100,000 tracked file identities.

The container must stay running with a valid session. Monitoring checks small batches sequentially and can run alongside downloads. Only new queue entries owned by monitoring auto-start; existing manual entries remain manual. A saved download schedule takes priority. Failed/interrupted attempts need manual Retry.

**Stop batch** on a monitoring-started batch pauses monitoring. Resume it in Monitoring settings when ready. Exclusions suspend checks/starts. Unmonitoring stops future automatic starts; a transfer already in progress may finish. Re-enabling monitoring resets its handled-history tracking, while verified local files and existing queue entries remain available to prevent duplicates.

If Library tools reports an automatic-work hold, its **Resume automatic work** control must also be used after review. Unpausing monitoring alone does not clear that maintenance hold.

## Recognize existing downloads

Use this before starting a batch against a large existing library or after rebuilding your catalog. Keep `/downloads` pointing at the same library and retain appdata, `hi10-manifest.json`, receipts, and the completion index.

### Enable and run Library tools

Library tools is opt in through `HI10_RECONCILIATION=1`. Add it as an unRAID container variable, pass it through Compose's environment mapping, or set it when starting the local service. Back up appdata first. After reviewed results activate metadata format 4, Library tools stays enabled and the matching SQLite completion index is required, even if the flag is later removed.

1. Refresh the project list if necessary, then scan the relevant pages so the app knows their selected files.
2. Select project checkboxes for a limited review, or leave none selected to use all scanned projects.
3. Open **Library tools** and confirm that `/downloads` contains the correctly mounted existing library.
4. Optionally enter an exact relative subfolder to limit filesystem discovery; leave it blank to use the full download root.
5. Click **Discover and match** and wait for the review results. Discovery reads metadata, not all video contents.
6. Review paths, filenames, evidence, missing items, and ambiguous matches. Resolve uncertainty before applying.
7. Where trusted historical checksums exist, select a small sample and use **Verify selected**. Review expected read bytes and the read-rate cap first.
8. Click **Back up and apply reviewed results**. This creates a private metadata backup and applies the reviewed completion/hold records without starting downloads or moving videos.
9. Check project counts and the Superseded or held queue filter. Test a small batch of genuinely missing files before resuming automatic work.

### Understand the evidence

| Review result | Meaning |
| --- | --- |
| **Recorded complete** | Historical completion evidence matches the original path and size. This is not a newly performed full checksum verification. |
| **Verified complete** | Selected verification matched the file against trusted historical checksum evidence. |
| **Needs verification** | Completeness is not established. The file stays held rather than being automatically completed or replaced. |
| **Incomplete** | Known temporary/empty content or failed trusted size/checksum evidence. It is not complete. |
| **Ambiguous** | More than one plausible assignment or uncertain identity needs review. |
| **Unreadable** | The mount/file is unavailable or has changed. Investigate access/mount state before applying. |
| **Missing** | No satisfying local match was found for that selected item. |
| **Unmatched** | A discovered local file has no unique scanned-item assignment. |
| **Owner accepted** | You explicitly accepted an eligible unknown file. This is a distinct assurance level, not proof that its download completed. |

A filename, nonzero size, playable sample, MKV header, or newly generated local hash alone does **not** prove completeness. A partial file with an ordinary `.mkv` extension can remain Needs verification. Known partial, temporary, or empty files cannot be accepted as complete.

For moved files, review the proposed project/path assignment explicitly. A checksum match alone does not approve a file's project identity. Use **Assign an inventoried path** where appropriate. Project-scoped title aliases can reconcile known title differences; saving an alias requires fresh discovery to produce a new preview.

**Accept existing files…** is an explicit owner decision for eligible unknown stable files without failed trusted evidence. It is not a substitute for historical verification. Do not accept an entire uncertain collection merely because the filenames look right.

If catalog, queue, mount, or files change after preview, applying can be rejected as stale. Run discovery again. Use **Cancel** for an active library job. **Restart interrupted job** is available for supported interrupted discovery/verification work; an interrupted catalog removal may require reviewing the backup and explicitly starting removal again.

Library maintenance holds automatic monitoring/scheduled starts while keeping their settings. After reviewing the result and any saved schedule, choose **Resume automatic work** when ready.

## Clear or rebuild the project catalog

**Adding new projects only needs Refresh projects.** You do not need either reset workflow for normal updates. Both workflows require Library tools, preserve downloaded videos and completion evidence, and are separate from deleting appdata.

### Option A: remove all projects, then fetch a fresh list

1. Stop active scans/downloads and back up your metadata.
2. In Projects, choose **Remove Projects → Remove all**.
3. Read the Sheet, type **REMOVE PROJECTS**, and click **Back up and remove projects**.
4. Wait for the background removal to finish. A metadata backup must succeed before the catalog is cleared.
5. Click **Refresh projects** to fetch Hi10's current list, then **Scan all pages** or scan selected projects.
6. Use Library tools to discover, review, and apply existing-file matches before resuming downloads or automatic work.

This clears active project entries and old scan results. Stable download folders, saved preferences, exclusions, session, monitoring configuration, queue history, manifest, receipts, and completion associations are retained. Automatic work stays held. Refresh alone does not scan episodes or fully reconcile the filesystem.

To remove only certain projects, check their rows and choose **Remove Projects → Remove selected**. Review the selected names and confirm with **REMOVE PROJECTS**. The app backs up metadata first and keeps unselected projects and their scan results. The same file/history protections and automatic-work hold apply. **Refresh projects** can bring removed projects back if Hi10 still lists them; use **Exclude** to keep projects out of scans and downloads instead.

### Option B: stage a replacement catalog while keeping the old one active

1. Open Library tools and confirm the download mount.
2. Choose **Rebuild project catalog**.
3. Type **REBUILD** and start staging. A working Hi10 session is required to fetch and scan included project pages.
4. Wait for staging and matching, then review the proposed catalog and local-file evidence.
5. Use **Discard staged catalog** to retain the active catalog, or **Back up and apply reviewed results** to activate the reviewed replacement.
6. Review counts and explicitly resume automatic work when ready.

No replacement becomes active merely because staging starts. This is useful when you want a fresh scan without first showing an empty library. Try a limited reconciliation pilot before a full-library rebuild.

## Skip project downloads without removing the queue

On **Downloads**, check the project group rows and choose **Disable selected projects**. The entire project queue, including files on other item pages, stays visible with a **Disabled** badge. Failed entries keep their actual errors and progress. Start downloads, Start selected, Retry, schedules and automatic monitoring downloads skip disabled projects, including files added to their queues later. The setting survives restarts.

To resume eligibility, check those groups and choose **Enable selected projects**. Existing scan settings and completed files remain unchanged. Scans continue to work; **Exclude selected projects** is the separate action that excludes library projects and removes unfinished queue entries. Stop an active scan or batch before changing download enablement.

## Background work, stopping, and restarts

| Situation | Behavior |
| --- | --- |
| Close the browser or lock the interface | Server-side jobs continue. Reopen the WebUI to inspect their status. |
| **Stop scan** | Requests cancellation of the scan. It does not stop an independent download batch. |
| **Stop batch** | Requests cancellation of downloads. Pending entries and completed evidence are retained. |
| **Stop measurement** / Library tools **Cancel** | Cancels the corresponding maintenance work at a safe boundary. A slow OS/network operation can delay acknowledgement. |
| Restart/stop the container | Running transfers are interrupted; unfinished work may need a manual restart. Downloaded evidence and saved settings persist through the mapped volumes. |
| **Restoring library** after startup | Loads saved summaries and verifies the session. A large library can take several minutes. Allow it to finish before destructive maintenance. |

The app supports one library operation and one download batch. Scans/monitoring checks can run alongside downloads, but session changes, reconciliation, catalog reset, and some settings need idle work. Do not run multiple app instances or a concurrent CLI against the same config/download directories.

Unscheduled manual queues do not auto-start after restart. Monitoring and saved schedules can start work when eligible unless paused or held. Interrupted transfers do not provide byte-range resume.

## Update, back up, and restore

### Update an existing installation

1. Stop active work and record the installed image version/digest.
2. Stop the container and back up all appdata, the manifest, and receipts. Back up videos separately.
3. Pull the intended published version and recreate using the **same** `/config`, `/downloads`, web-port mapping, and app password. On unRAID, edit the Repository field and Apply; keep your existing paths.
4. Start the app, open the WebUI, and hard-refresh with **Ctrl+Shift+R** if old assets appear.
5. Let restoration finish, verify the saved session, and inspect project counts, queue, schedules, and the automatic-work hold before starting a batch.

For the provided Compose service, after updating its image reference:

```sh
docker compose pull hi10
docker compose up -d hi10
```

Use the [unRAID guide](docs/UNRAID_INSTALL.md) for exact installation/upgrade commands. An image update does not itself clear the catalog, scan every page, measure the media tree, or start an unscheduled manual queue.

### What to retain

Back up the **entire private `/config` mapping**, including project detail files, queue/settings/session files, `library-index.sqlite3` when activated, and `library-backups`. Also preserve `/downloads/hi10-manifest.json`, recovery receipts, and the `.hi10-library-root.json` mount marker when present. Metadata backups do not replace backups of the video collection.

Do not publish exported sessions, passwords, appdata, backup contents, signed URLs, `.bak`/`.corrupt` recovery files, or transaction journals. For a manual consistent copy, stop the app first; copying a live SQLite file alone is not a complete backup.

### Roll back

Stop the newer container, preserve its current metadata and any receipts for downloads completed since the backup, then restore a matching complete metadata snapshot and the prior exact image. Keep videos in place. Do not downgrade an activated format-4 library merely by deleting SQLite, removing the feature flag, or changing the image tag. See the [administration guide](docs/ADMIN_GUIDE.md) for recovery and deployment limits.

## Troubleshooting and common questions

| Symptom/question | What to do |
| --- | --- |
| New Hi10 projects are missing | Refresh projects, filter Not scanned, then scan the new projects. Do not clear the catalog just to add new listings. |
| A browser page has links but the scan shows 0 files | Verify the session, retry the scan, and inspect whether links use supported direct MKV targets/wrappers. An unsupported layout may need a parser update. Announcements can be excluded. |
| Ready project fails to download | Ready means missing files, not tested URLs. Expand the failed queue row and inspect its error; repair a stale URL or rescan for updated alternatives. |
| TLS certificate/hostname mismatch | Use a valid same-quality mirror or repair the direct URL. Do not disable TLS verification or blindly substitute mirror hostnames. |
| “Could not download or verify this file” | This can be an older generic saved error. Expand the row and retry the affected file after checking its URL, session, destination permissions, and free space to obtain current details. |
| Completed files show as missing after a fresh catalog scan | Check the original `/downloads` mapping and preserved manifest/index. Run Library tools discovery/review rather than starting a full download batch immediately. |
| Existing file is untracked, changed, or needs verification | Use Library tools; uncertain files are preserved and held. Do not delete a valid file simply to get past the message. |
| No Library tools or Remove Projects button | Enable `HI10_RECONCILIATION=1` in the container/service environment and recreate/restart with the same persistent mappings. |
| Verifying session or Restoring library is visible | Inspect progress and allow startup work to finish. Re-import an expired session if verification fails. Do not delete the catalog/appdata as a login fix. |
| Embedded browser or reCAPTCHA login fails | Import a working desktop browser session. Fill login fields does not submit the website form or bypass CAPTCHA. |
| Start button is disabled or queued items are skipped | Check active jobs, session status, selection, exclusions, local-file holds, saved quality choices, and whether the file is already satisfied. |
| Schedule/monitoring does not start | Check the container, session, schedule time, monitoring pause, and Library tools automatic-work hold. |
| Chart has only one point or no earlier history | History starts with real observations after installation, not fabricated past data. Wait for more observations or change the time range. |
| Movie/Series storage categories are absent | Files are mixed; authoritative Shoko classification is not integrated. The chart labels mixed Anime usage instead. |
| Can I clear completed queue entries safely? | Yes. Clear completed downloads removes queue history while retaining files and separate completion records. |
| Does a healthy Docker status prove Hi10 access works? | No. `/healthz` checks the app service, not the external website session. |
| Can I move the download root or switch to older images? | Preserve metadata and use the reviewed mount/reconciliation or full-backup rollback process. Do not silently replace an unavailable mount with an empty directory. |

For support, include the app version, operation, redacted error, and available request/job ID. Avoid sharing credentials, session JSON, private backups, or full signed download links. Technical deployment settings and limits are in the [administration guide](docs/ADMIN_GUIDE.md).

## Command-line usage

The CLI is an alternative to the WebUI, not a second process to run concurrently against the same data. Stop the web service before CLI work that shares its state or output folders. CLI plans/session files are private. Web transfer limits and scheduling are managed through the WebUI; the example CLI download processes its plan sequentially.

Inspect supported commands:

```sh
.venv/bin/hi10 --help
.venv/bin/hi10 scan --help
.venv/bin/hi10 download --help
```

For a manual login on a graphical desktop:

```sh
.venv/bin/hi10 --state .hi10/session.json login
```

Complete login in the opened browser, then return to the terminal when prompted to verify/save. On a desktop where bundled Chromium cannot start its sandbox, an installed Google Chrome can be selected with `login --browser chrome`; importing an existing session remains an alternative.

Create a reviewable plan for one project, then download only after reviewing it:

```sh
.venv/bin/hi10 --state .hi10/session.json scan \
  --project https://hi10anime.com/archives/85321 \
  --plan plan.json

.venv/bin/hi10 --state .hi10/session.json download \
  --plan plan.json \
  --output downloads
```

Replace the project URL with your intended project. Repeat `--project` for multiple projects, or omit it to scan the site listing. `scan --limit 5` limits a listing scan. `--delay` controls time between projects/files, and `download --retries` controls retry attempts. Inspect the plan's errors, selected files, and quality before downloading. A scan can save a plan and still report issues.

CLI and WebUI reuse recorded completion evidence where supported. Existing changed/untracked files are preserved rather than overwritten. A format-4 state requires the corresponding completion index in the state directory; use the matching config, session, and library rather than mixing unrelated folders.

## Development and further documentation

The released interface uses React, TypeScript, Vite, shadcn Base UI components, Lucide icons, and the Velocity theme. Docker builds/tests the frontend in a separate pinned Node stage; the runtime remains Python/Waitress, with no separate Node frontend server.

```sh
pnpm --dir frontend install --frozen-lockfile
pnpm --dir frontend test
pnpm --dir frontend build
.venv/bin/python -m unittest discover -s tests -q
.venv/bin/python tests/benchmark.py
.venv/bin/python tests/e2e.py
.venv/bin/python tests/e2e_reconciliation.py
```

Tests use disposable fixtures without live website credentials. Container validation runs checks in the exact built image. HTTPX/httpcore are hash-locked because the outbound transport pins validated DNS addresses. Regenerate Python locks under Python 3.12, including `--allow-unsafe` for pinned build dependencies.

- [unRAID installation and upgrades](docs/UNRAID_INSTALL.md)
- [Administration, security configuration, operational limits, and recovery](docs/ADMIN_GUIDE.md)
- [Browser session exporter](browser-extension/hi10-session-export/README.md)
- [Frontend setup, components, theme provenance, and architecture](docs/FRONTEND.md)
- [Reconciliation pilot/testing notes](docs/RECONCILIATION_TESTING.md) (includes historical source-testing instructions)
- [Release procedure and stable-release gates](docs/RELEASE_GUIDE.md)
- [Distribution readiness audit](docs/DISTRIBUTION_READINESS_AUDIT.md) and [historical hardening progress](docs/HARDENING_PROGRESS.md)
- [Security reporting](SECURITY.md), [contributing](CONTRIBUTING.md), and [changelog](CHANGELOG.md)
- [MIT license](LICENSE) and [third-party notices](THIRD_PARTY_NOTICES.md)

The release workflow publishes explicit beta refs to GHCR and GitHub prereleases. Strict stable-readiness checks remain separate; beta publication does not waive their findings. Community Applications submission and stable/latest publishing remain disabled. Preserve upstream software notices and never include media or private runtime state in release artifacts.
