# Site and release operations

The default branch of `xxxcess/noziro` serves GitHub Pages from the Actions artifact. A push, a manual dispatch or the four-hour schedule runs the checks and mirror before uploading `site/`. Only the publication step receives the ephemeral destination token. Engineering releases must remain publicly readable. No cross-repository secret, signing material or execution of downloaded packages is needed.

## Existing desktop

The legacy mirror follows all release pages and compares numeric versions. It ignores drafts, prereleases and releases without a format-2 `release.json`. For each selected desktop archive it checks inventory identity, target, version, revision, profile, clean source state, checksum and hashes. The destination tag points at the website commit. `desktop.json` retains the engineering revision and the original `release.json` accompanies the download.

The combined desktop remains available via `catalog/index.json`. These archives may be unsigned. Their checksums establish byte consistency only. They are ineligible for native automatic installation.

## Enable a product channel

1. Enable GitHub immutable releases on Noziro **before** the first signed mirror. Publication checks GitHub's immutable flag for new product releases and checkpoints. If the setting is off, a release may become public but will fail the deployment check. Do not reuse that version.
2. Use a separate protected TUF repository for each channel. Only approved engineering releases from `main` enter `stable`. Use `dev` for opt-in previews and `nightly` for nightly builds. Never promote PR artifacts. For private qualification, use a private staging repository and endpoints. This public mirror exposes releases even when rollout is paused.
3. Review the TUF root out of band and compare its fingerprint with the one embedded in Venture. Commit the same reviewed public bootstrap bytes to `trust/<channel>.root.json` here and `crates/fleetworks-updater/trust/<channel>.root.json` in engineering. Channels without a bootstrap stay disabled. Never download the initial trust root at runtime. Keep the original pin through rotation. Publish successive numbered roots with both old and new threshold signatures.
4. Publish signed top-level metadata under `https://xxxcess.github.io/argos-osint/tuf/<channel>/metadata/` and the signed inventory target under `targets/`. Include independent SHA-256 and length entries for `products.json` and each package basename in the top-level targets role. With consistent snapshots use versioned metadata and the SHA-256 prefix for inventory bytes. Retain old roots, refresh before expiry and bump timestamp version whenever any metadata changes. The production signer stays outside this workflow.
5. The format-3 inventory is a full channel view. Preserve unchanged entries, include every platform for each product and order dependencies first. Each product has its own version, engineering SHA, OS and architecture, package type, release URL, sizes, SHA-256, TUF target name, compatibility bounds, schema version, requirements and notes. See `scripts/products.py` and `scripts/test_products.py` for the contract and working fixtures. Mac packages cover Intel and Apple silicon. Linux x86_64 uses both .deb and .run for Venture. Vigil and BBK use .zip on all targets. Use `paused` to disable availability. Only a separately approved, newly signed inventory can enable `active` rollout.

## Venture suite Nightly

With both stable catalogs empty, the site offers a manual preview from the public engineering release. Each installer includes local BBK and Vigil packages. Embedded and Assistant remain separate. Mac previews use ad hoc signatures and lack Apple notarization. A SHA-256 check confirms the download bytes and does not establish Apple approval. These links never authorize unattended updates.

The fallback probe checks recent public platform tags on a five-minute GitHub Actions schedule. If a Nightly push is active, one runner continues checking every 45 seconds for up to five hours. It checks once more when the run ends. Each new tag triggers an independent check, with a ten-minute retry interval for the same unverified tag during a watch. To follow an already-running build immediately, dispatch **Check for Venture installers** on master. When a platform has a newer candidate, a separate job requests the normal distribution workflow. GitHub may delay scheduled runs. To refresh immediately, run **Fleetworks distribution** on master with redeploy disabled. The page keeps the last verified package for each platform until its replacement passes verification.

The four-hour sync also checks public prereleases from `.github/workflows/venture-nightly.yml` on the engineering `nightly` branch. To pin a release manually, run `python3 scripts/pin_suite.py <tag>` with its full tag. The command only reads public metadata and downloads. Review and commit the resulting catalog to set a minimum build.

| Tag | Catalog | Required publication |
| --- | --- | --- |
| `venture-platform-<target>-vX.Y.Z-nightly.N.gSHA` | `site/catalog/venture-platforms.json` | Successful **Publish / <target>** job in the matching Venture Nightly push. Other platforms may still be running or have failed. |
| `venture-suite-vX.Y.Z-nightly.N.gSHA` | `site/catalog/venture-nightly.json` | Successful push workflow and all three installers. |

For a platform release, use `aarch64-apple-darwin`, `x86_64-apple-darwin` or `x86_64-unknown-linux-gnu`. Each entry in the format-1 `platforms` map holds a format-1 suite record with exactly one package. The mirror checks the Actions bot, push run number N, full tag revision SHA, `suite.json`, GitHub asset sizes and digests, then hashes each new installer. The site offers the newer verified platform or suite download for each system, hiding the preview link if neither catalog verifies. The pinned suite baseline is Nightly 4. The older desktop workflow has separate run numbers. Only catalogs are mirrored. These direct engineering downloads stay separate from stable and TUF.

The mirror takes the newest committed or deployed pin for each platform. Missing or invalid new releases cannot displace that pin. A warning identifies a skipped candidate while other platforms continue. Check the publishing job and assets before retrying. Conflicting same-build pins, corrupt checkpoints and Pages errors other than a missing catalog stop deployment. Redeploy mode restores the latest pins without fetching engineering.

## Optional Embedded and Assistant packs

A channel may omit packs entirely. To offer them, run the engineering splitter on verified combined builds and the offline signer with the independently approved digest of `packs.json`. Include both ZIPs for each of Intel Mac, Apple silicon and Linux x86_64. All six archives must share a channel version and engineering revision. This version can differ from the current app releases. Publish the ZIPs together on an immutable engineering release at `https://github.com/xxxcess/argos-osint/releases/download/v<version>/<signature>` before advancing TUF metadata.

The mirror checks each TUF target against the inventory, GitHub asset length and digest, tag revision and release status. It validates file ownership, paths and sizes, then publishes the authenticated inventory under `tuf/<channel>/targets/` with both plain and SHA-256-prefixed filenames. Only the inventory enters the immutable checkpoint. ZIPs stay on engineering releases, outside Pages and the public application listing. Venture downloads them on request and verifies the actual bytes against the signed metadata.

An unexpired checkpoint supports recovery without an engineering connection. To revoke new downloads, omit both the inventory and its ZIP targets from a newer signed snapshot. The last authenticated pack version remains the minimum for reintroduction. A different payload requires a newer version.

## Publication and recovery

The mirror verifies the historical root chain, signatures, metadata links and inventory digest before using a checkpoint for rollback comparisons. Python TUF then refreshes from the pinned root, enforces expiry and checks each asset against the authenticated target. Expired records can establish a minimum version for a new refresh. They cannot be redeployed. When adding a product, the mirror checks the engineering tag, SHA and format-2 release plan for a publishing push to the channel branch. It verifies the selected product against the published format-3 inventory, permitting only a separately signed rollout change. The pinned platform receipts must identify a release build, the same package bytes and the approved macOS team. A preview receipt cannot qualify a package. It validates the selected bytes before publishing any new package for that channel.

- To retain rollback eligibility, pass the previous signed targets and each approved BBK or Vigil package basename to the offline engineering signer. Only a previously authorized, byte-identical target with an immutable mirror release and unchanged storage schema can be retained. These older packages appear only in signed targets. Omission revokes rollback eligibility. Subsequent updates must carry forward the authorization explicitly.
- Product tags use `<product>-v<version>`. Checkpoints use `catalog-<channel>-<timestamp version>` and contain the signed inventory, roles and rotation history. Existing tags are never edited. A rerun resumes a matching draft by uploading only missing assets. On a conflict, investigate source provenance and the draft bytes. Never clobber a mismatched upload. Issue a new version after correcting a published release.
- Native clients authenticate `/noziro/tuf/<channel>/metadata/` and `targets/` against their embedded roots. The display catalogs `catalog/products.json`, `catalog/products-dev.json` and `catalog/products-nightly.json` add mirror URLs and expiry for web display. They cannot authorize code installation. Only the stable product catalog appears on the homepage. When both stable catalogs are empty, selecting a platform offers a labeled nightly archive directly from the public engineering release. The empty committed catalogs support local previews.
- Failed validation leaves the current Pages deployment in place. If deployment failed after publication, rerun the failed Pages job or manually dispatch with **redeploy** enabled. That mode checks existing destination assets and revalidates unexpired checkpoints with no upstream fetch or release mutation. If a checkpoint has expired, renew trusted metadata and run a normal sync. Never bypass expiry or delete rollback state.
- After promotion, anonymously download every advertised target on its supported clean host. Confirm its bytes, SHA-256, platform signatures, launch and retained records. Archive the source and site SHAs separately. Production approval and evidence collection are separate from running local tests.

## Local verification

Use Python 3.12 in a virtual environment.

```sh
python3 -m pip install -r scripts/requirements.txt
python3 -m unittest discover -s scripts
node --check site/site.js
```

For an optional offline rendering check, install Playwright for Python and Chromium, then run `python3 scripts/check_site.py`. It uses synthetic catalogs and intercepts all requests at three viewport sizes. Local tests never publish.

With a trusted local engineering checkout beside this repository, run `PYTHONPATH=../argos-osint/scripts python3 scripts/check_signer.py` to verify that the engineering inventory generator, pack splitter, signer and Noziro agree on the signed metadata bytes, independent updates, retained rollback packages and recovery. This check generates temporary keys and uses a simulated release service.
