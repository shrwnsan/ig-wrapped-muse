IG Wrapped package v1.0.5

Deterministic renderer (Pillow + ffmpeg) for a 25.5s, 1080x1920
Instagram Wrapped Reel, driven by one paste into your Muse.
Procedural soundtrack/SFX, no samples. Avatar is an input slot only.

Changes from v1.0.4: zero-input start. The prompt now tells your
Muse to detect your connected Instagram handle itself and use 2026
(the current year) by default, showing both at approval and asking
only if multiple accounts are connected or the handle is ambiguous.
No handle/year fields to fill in.

Verify before running: fetch the pinned commit named in the recipe
page prompt, confirm HEAD equals it, SHA-256 of
package/SHA256SUMS.txt must be 395879b0c2b7c51a13cb2befa77e55c9dee439df6cede92fff550011e5b2168d, then
`sha256sum -c SHA256SUMS.txt` inside package/. Read the README safety
section and both scripts before executing anything.

Zip SHA-256: 2bc33e297de7a152f795370497d7c48079daa83fe186b197301d991657e42d2c (convenience copy only)
