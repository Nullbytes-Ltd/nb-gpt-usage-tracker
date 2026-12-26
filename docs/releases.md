# Token Cat release signing

The publisher signs one manifest for three packages from the tested commit. The packaged updater holds only the Ed25519 public key in `desktop/release_auth.py`. The release workflow and GitHub repository never receive private key material.

1. Match the version in the app, UI, bundles and release tag. Require successful CI, desktop builds and replacement checks for the same commit.
2. On the trusted Windows publisher account, verify the artifact digests and compare both DMGs with their build logs. Put the final release files together under their exact names, such as `token-cat-v0.3.0-windows-x64.zip`, `token-cat-v0.3.0-macos-arm64.dmg` and `token-cat-v0.3.0-macos-x86_64.dmg`.
3. With the desktop dependencies installed, run `python desktop/sign_release.py --tag v0.3.0 --folder <release-directory>`, changing the version for each release. The tool checks the pinned public key, then signs and verifies all entries before writing `token-cat-update.json`.
4. Attach that file, the exact binaries and checksums to the same GitHub release. Check the public downloads, GitHub asset digests and manifest again after publication. Never rebuild a binary after signing its manifest.

## Key custody

The publisher's key is protected by current-user Windows DPAPI outside the project. Restrict signing to the trusted publisher session. Protect the Windows account and maintain a tested secure recovery strategy for the profile and DPAPI material. Copying the encrypted blob alone to another account is insufficient. Neither the key nor the encrypted file belongs in source control, release assets, logs or CI secrets.

For a new independent fork only, create its key once using `python desktop/sign_release.py --init` in a separate publisher profile, configure its repository coordinates and embed its own public key before distributing a trusted first build. Never initialize over the production key. Rotation requires a transition build signed with the previous key. Losing access to it requires a separately authenticated manual upgrade. After a compromise, suspend publication and re-establish trust through an independent channel.
