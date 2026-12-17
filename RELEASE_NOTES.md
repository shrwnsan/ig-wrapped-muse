IG Wrapped package v1.0.3

Deterministic renderer (Pillow + ffmpeg) for a 25.5s, 1080x1920
Instagram Wrapped Reel, driven by one paste into your Muse.
Procedural soundtrack/SFX, no samples. Avatar is an input slot only.

Changes from v1.0.2: safest-fetch method. Canonical fetch is now a
pinned full commit SHA with second-channel checksum, not a branch,
tag, or zip. No renderer behaviour change.

Verify before running: fetch the pinned commit named in the recipe
page prompt, confirm HEAD equals it, SHA-256 of
package/SHA256SUMS.txt must be d4a9118d8f7f10c835384eee0d16348f24f433bf3addad12951e1c9666a5f694, then
`sha256sum -c SHA256SUMS.txt` inside package/. Read the README safety
section and both scripts before executing anything.

Zip SHA-256: f2d2df0b883fa369e93ef039d629e93e425ae6f40071c537651d9a356f52571d (convenience copy only)
