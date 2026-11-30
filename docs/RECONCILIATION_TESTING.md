# Test existing download reconciliation on unRAID

This is a development feature on `feature/react-typescript-ui`, not a new published release. The review spec is `docs/specs/0001-existing-download-reconciliation/index.md`. Do not remove your current project library or manifest before testing.

## Enable the feature

Build the current source bundle into a distinct local image tag, for example `hi10-downloader:reconciliation-test`. Existing registry beta tags do not include this working tree automatically. The bundle can be transferred from the desktop with:

```sh
scp /home/chard1988/Developer/hi10anime/dist/hi10-unraid.tar.gz root@10.0.1.100:/tmp/hi10-reconciliation.tar.gz
```

On unRAID:

```sh
(
set -eu
build_dir="/mnt/user/appdata/hi10-builds/reconciliation-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$build_dir"
cd "$build_dir"
tar -xzf /tmp/hi10-reconciliation.tar.gz
cd hi10-unraid
sha256sum -c SHA256SUMS
docker build --build-arg VCS_REF=reconciliation-working-tree \
  -t hi10-downloader:reconciliation-test .
)
```

After the build succeeds, pause monitoring and scheduled starts, stop downloads and scans, then stop the existing container. Back up all current appdata and `hi10-manifest.json`, retaining receipt files and the old image reference. Keep the backup outside the active appdata directory. Preserve all videos and the current `/config` and `/downloads` mappings.

Edit the existing unRAID container. Set Repository to `hi10-downloader:reconciliation-test` and add a Variable with Key `HI10_RECONCILIATION` and Value `1`. Keep existing ports, password and security parameters. Apply and hard refresh the WebUI. Never run two containers against the same writable library or appdata.

Discovery alone does not upgrade the private state format. Applying a reviewed result activates format 4, which requires the new completion index. The app will then refuse to start if that index is missing. Removing the feature flag does not revert activated state.

## One project pilot

1. Confirm the original MKVs and `hi10-manifest.json` are present under the container's `/downloads` mapping.
2. Select one known project, preferably Amagami SS Plus, then open Library tools.
3. Confirm the mount and choose Discover and match. A relative subfolder can limit discovery. No video data is hashed by default.
4. Review recorded complete, needs verification, incomplete, ambiguous, missing and unmatched results. Recorded complete means the historical path and size match, not a new full checksum verification.
5. For selected files with trusted original checksums, use Verify selected. Review the expected bytes and read cap first. Files without a historical checksum cannot be proven complete by generating a new checksum.
6. Unknown files stay held. Optional owner acceptance is explicit and retains a distinct assurance label. Known incomplete files cannot be accepted as complete.
7. Resolve ambiguous candidates by choosing an actual inventoried path. For title variations, select one result and save a project scoped title alias, then restart discovery to obtain a new preview.
8. Back up and apply reviewed results. This is a background operation. It records completion or holds uncertain items; it does not start downloads or move files.
9. Check the project's counts. Under Highest available, a trusted 1080p episode should suppress its old 720p queue entry. Specials must remain separate. A new higher resolution target is not satisfied by a lower resolution local file.
10. Test only the genuinely remaining selected items before resuming monitoring or scheduling.

Closing the browser does not stop a job. Cancellation retains previous completion records. After an interrupted verification, Restart interrupted job retains completed per file verification results and rechecks remaining files. An interrupted directory walk restarts discovery safely. Unavailable or changed mount markers require investigation, not a full download batch.

## Rebuild after reconciliation

Use Rebuild project catalog only after the pilot succeeds. Type REBUILD and stage the new catalog. The old active catalog stays available while project pages are scanned into staging. Discard staged catalog leaves it active. Activation requires a reviewed preview and a successful private metadata backup. Preferences, exclusions, session, monitoring configuration, completed history and videos are retained. No downloads start automatically.

Do not delete appdata to simulate a rebuild. Keep `library-index.sqlite3`, the manifest, receipts, and `library-backups` as part of your protected metadata.

## Rollback

Stop the new container first. Save its current metadata and any records of downloads completed since the backup. Restore the matching complete appdata and manifest snapshot, then recreate using the old exact image. Videos remain in place. Do not downgrade by deleting only SQLite or changing only the Docker tag. New receipts and records from after the snapshot must be preserved for later reconciliation.

## Autonomous NAS access

Local implementation and tests do not require SSH. Deployment and a test against your actual library do. If SSH reports Permission denied, configure access from your desktop terminal rather than pasting a password or private key into chat. Where your existing public key is appropriate, `ssh-copy-id root@10.0.1.100` installs it after you authenticate. Confirm local key based access before asking the agent to retry. unRAID SSH key persistence across server reboots must be configured on the server as appropriate for your installation.
