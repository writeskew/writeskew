# The README recording

Task S5-E-01. Owner: Javeria (lane E). The shot list is [`../storyboard.md`](../storyboard.md) (S4-E-04).

**Output:** [`../readme.gif`](../readme.gif), 30 s, 800 × 450, 8 fps, 0.17 MB (GitHub shows a README GIF up to 5 MB).

## What is real, and what is scripted

| Part | Source |
|---|---|
| Terminal output and its timing | **Real.** [`casts/scan.cast`](casts/scan.cast) and [`casts/verify.cast`](casts/verify.cast) were recorded by [`record.py`](record.py) from a real run on a copy of `racebench/apps/bookshop/planted` (26 Nov 2026, Docker 29.7): the scan took 11.6 s and printed "At once: 17 rows"; after the one-line fix, verify took 16.9 s and printed "Fix verified 0 of 50 bursts". The format is asciicast v2, so asciinema can play the casts too. |
| Typed command lines | Scripted, as `vhs` types them. |
| Waits | Sped up, and the clock in the corner says "sped up" until the real duration appears. |
| Long SQL lines | Cut at 78 columns with "…". Nothing else is changed. |
| Report pictures | Screenshots of the real report from that scan ([`stills.cjs`](stills.cjs)). |
| The fix | The real line 23 of `app/checkout.py`, and the real fix (the clean twin's line). |
| Captions | Burned in, 29 px on an 800 px frame (about 13 px on a 360 px phone). |

The count at once changes from run to run (see the storyboard). The cut says whatever the recorded scan printed: `make.cjs` reads it from the cast, so a new take updates the caption by itself.

## Make it again

Needs Docker, Node with Playwright, and uv.

```bash
cp -R racebench/apps/bookshop/planted /tmp/rec-bookshop && rm -rf /tmp/rec-bookshop/.writeskew
uv run python design/demo/record/record.py design/demo/record/casts/scan.cast --cwd /tmp/rec-bookshop \
  --typed "writeskew scan --route 'POST /checkout'" -- uv run --project "$PWD" writeskew scan --route 'POST /checkout' .
uv run writeskew report /tmp/rec-bookshop
node design/demo/record/stills.cjs /tmp/rec-bookshop/.writeskew/writeskew-report.html "$PWD/design/demo/record/stills"
sed -i '' 's/db.get(Book, body.book_id)$/db.get(Book, body.book_id, with_for_update=True)/' /tmp/rec-bookshop/app/checkout.py
uv run python design/demo/record/record.py design/demo/record/casts/verify.cast --cwd /tmp/rec-bookshop \
  --typed "writeskew verify WS-001" -- uv run --project "$PWD" writeskew verify WS-001 .
node design/demo/record/make.cjs /tmp/rec-frames 8
uv run --with pillow python design/demo/record/gif.py /tmp/rec-frames design/demo/readme.gif 8
```

## Left for day 2 (1 Dec)

- **MP4 export and the 1080p backup clips B1 to B6** (storyboard). They need ffmpeg, which is not installed on this laptop; Playwright's own recorder writes only WebM.
- **Put the GIF at the top of the README**, and look at it on a phone.
- Record again after the S4-E-03 template fixes are merged, so the report stills match the shipped report.
