# Site and release operations

The Pages source should be GitHub Actions. Deploy the default branch only. The publishing job needs repository contents write permission and uses the ephemeral token for noziro. The deploy job has Pages and OIDC permissions. No cross-repository secret is needed. The upstream repository must remain publicly readable.

On a default branch push, manual run or four-hour schedule, the workflow tests the mirror and checks up to 100 recent public releases in xxxcess/argos-osint. It selects the newest eligible stable desktop release, skips prereleases, drafts and releases without a version 2 release.json inventory, and never automatically downgrades a mirrored version. Maintain the upstream release order and immutable tags. The workflow assumes the default branch is master or main.

The mirror uses the current combined desktop naming convention. It checks inventory identity, target, version, revision, profile, clean source state, checksum and file hashes before publishing. It never executes a downloaded binary. It includes the original release.json as provenance, even though only native packages, corresponding manifests and checksums are mirrored. It compares GitHub asset digests against local hashes on the draft before publication. The destination tag points to the website repository commit. The engineering revision is recorded in desktop.json.

If verification fails, review the failed run and any unpublished draft. Resolve the source issue or remove only the incomplete draft before rerunning. Never replace a public tag in place. The Pages artifact contains only site/, with catalog/index.json generated at build time. The committed empty catalog is for local preview. A failed sync leaves the previous Pages deployment intact.

This is a download listing, not a trusted native updater. Checksums verify consistency with upstream, not the identity of an independent signer. The existing unsigned builds must not be advertised as notarized. Add an independently verified signed metadata chain and separate application identities before unattended installation. No app models, server images or nightly builds are pulled separately.

## Verification

Run `python3 -m unittest discover -s scripts` and `node --check site/site.js`. Check the published homepage and catalog under the /noziro/ prefix. Confirm that each link resolves to the same tag and SHA-256 as upstream. A catalog without a stable release should have an empty packages array. Re-running with the same stable tag must leave the existing release unchanged.
