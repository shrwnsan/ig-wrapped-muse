# ig-wrapped-muse

Instagram never gave you a Wrapped. This makes one.

A deterministic renderer (Pillow + ffmpeg) for a 25.5s, 1080x1920
Instagram Wrapped Reel, driven by one paste into your Muse.
Procedural soundtrack/SFX, no samples. Avatar is an input slot only.

## Use it

Copy the one-paste prompt in [`package/PROMPT.md`](package/PROMPT.md),
paste it into your Muse, approve your numbers and Top 3, approve
the Reel. Nothing to install or edit yourself.

## Verify before running

Your Muse should check, before executing anything:

- SHA-256 of `package/SHA256SUMS.txt` is
  `5966258e689ed8841ce56b25be0c3b9e517fc2f78fd71506cc2309417a14f9bd`
- Every file matches `SHA256SUMS.txt` (`sha256sum -c SHA256SUMS.txt`
  inside `package/`)
- It has read `package/README.md`, `package/render.py`, and
  `package/make_audio.py`

The scripts make no network calls. They read your config/media and
write the Reel. If a copy does anything else, do not run it.

## Layout

- `package/` — renderer, agent instructions, sample config, font
- `dist/ig-wrapped-package-v1.0.2.zip` — same package, one download
  (also attached to the v1.0.2 release)

## Licence

MIT, see [LICENSE](LICENSE). Bundled Noto Sans Black is SIL OFL 1.1,
see `package/fonts/OFL.txt`.
