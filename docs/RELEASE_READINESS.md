# v0.1.0-beta publication gate

The owner approved AGPL-3.0-only for original project code within their licensing authority, the 46 inherited failures and the untested second Windows login for this beta. Distribute the source-only application and checksum. Do not upload installed packages, private backups, credential files or review material. See [release notes](../ui/RELEASE_NOTES.md) and [notices](../ui/THIRD_PARTY_NOTICES.md).

## Separate Windows login

For future validation on an authorized test host, use a standard test login and sign into it. Keep the installed household and its credentials inaccessible. The local UI requires an available loopback port 8765, so use a separate Windows machine or close any idle UI listener on the test host first. Use the candidate ZIP and checksum alone, per-user Python 3.14 x64 and new, independently authorized test accounts. Test the Hebrew path with spaces on a private fixed disk. Verify onboarding, private data selection, both mailbox identities, manual synthetic PDF import, explicit annual scan, current-year Delta replay, portable exports, history and persistence after restart. Verify opt-in and time editing. Test actual scheduling only on a dedicated test host with no existing operational schedule. Disable the test schedule after the test. Do not use a developer-profile simulation as acceptance.

Synced installations and data directories are unsupported. An intermittent Windows access denial occurred during atomic state replacement on a synced development path. The locking process was not identified.

## Delivery

Use an ordinary reviewed branch of the existing repository. Retain the existing guard and test harness. Review each exact image and source exception before updating its digest. A previous generic-key alert in production-source-manifest.json at commit 7ba63e26 matched the SHA-256 of the stored gmail_auth.py source blob. No credential was identified there.

Confirm the release allowlist and checksum, repeat privacy checks and obtain UI acceptance before publishing. Push the reviewed branch, open the PR against main and await green hosted checks. After approval and merge, tag that exact accepted revision v0.1.0-beta. Mark the GitHub release as a prerelease, attach the verified UI ZIP and checksum and verify both downloads. Do not package the working checkout or upload operational data.
