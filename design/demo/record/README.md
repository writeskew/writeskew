# The README recording

Task S5-E-01. Owner: Javeria (lane E). The shot list is [`../storyboard.md`](../storyboard.md) (S4-E-04).

**Output:**

- [`../readme.gif`](../readme.gif): 30 s, 800 × 450, 8 fps, 0.17 MB. It sits at the top of the README; GitHub shows a README GIF up to 5 MB.
- [`../readme.mp4`](../readme.mp4): the same cut at 1920 × 1080, 30 fps, H.264, 1.84 MB, captions burned in.
- [`../clips/`](../clips/): the 1080p backup clips for the live demo ([`../clips/README.md`](../clips/README.md)).

## What is real, and what is scripted

| Part | Source |
|---|---|
| Terminal output and its timing | **Real.** [`casts/scan.cast`](casts/scan.cast) and [`casts/verify.cast`](casts/verify.cast) were recorded by [`record.py`](record.py) from a real run on a fresh copy of `racebench/apps/bookshop/planted` (30 Nov 2026, Docker 29.9, after the S5-C-01 defaults). The scan took 12.2 s and printed "20 requests at once ... At once: 12 rows". After the one-line fix, verify took 17.2 s and printed "Fix verified 0 of 50 bursts". The format is asciicast v2, so asciinema can play the casts too. |
| Typed command lines | Scripted, as `vhs` types them. |
| Waits | Sped up, and the clock in the corner says "sped up" until the real duration appears. |
| Long SQL lines | Cut at 78 columns with "…". Nothing else is changed. |
| Report pictures | Screenshots of the real report from that scan ([`stills.cjs`](stills.cjs)). |
| The fix | The real line 23 of `app/checkout.py`, and the real fix (the clean twin's line). |
| Captions | Burned in, 29 px on an 800 px frame (about 13 px on a 360 px phone). |

The count at once changes from run to run (see the storyboard). On 30 Nov three takes printed 2, 12 and 2 rows. In two of them the 20-request impact burst missed, so the scan showed its 2-request detection burst instead (`pipeline.py` does this on purpose). As the storyboard allows, the clearest take, take 2, is used, and this paragraph says so. The cut says whatever the recorded scan printed: `make.cjs` reads it from the cast, so a new take updates the caption by itself.

## Make it again

Needs Docker, Node with Playwright, and uv.

```bash
cp -R racebench/apps/bookshop/planted /tmp/rec-bookshop && rm -rf /tmp/rec-bookshop/.writeskew
uv run python design/demo/record/record.py design/demo/record/casts/scan.cast --cwd /tmp/rec-bookshop \
  --typed "writeskew scan --route 'POST /checkout'" -- uv run --project "$PWD" writeskew scan --route 'POST /checkout' .
uv run writeskew report /tmp/rec-bookshop
node design/demo/record/stills.cjs /tmp/rec-bookshop/.writeskew/writeskew-report.html "$PWD/design/demo/record/stills" 2.4
sed -i '' 's/db.get(Book, body.book_id)$/db.get(Book, body.book_id, with_for_update=True)/' /tmp/rec-bookshop/app/checkout.py
uv run python design/demo/record/record.py design/demo/record/casts/verify.cast --cwd /tmp/rec-bookshop \
  --typed "writeskew verify WS-001" -- uv run --project "$PWD" writeskew verify WS-001 .
node design/demo/record/make.cjs /tmp/rec-frames 8
uv run --with pillow python design/demo/record/gif.py /tmp/rec-frames design/demo/readme.gif 8
node design/demo/record/make.cjs /tmp/rec-mp4 30 2.4
swift design/demo/record/mp4.swift /tmp/rec-mp4 30 design/demo/readme.mp4 2
# the backup clips: one frames folder per clip, then one MP4 each (see ../clips/README.md)
node design/demo/record/clips.cjs /tmp/rec-clips /tmp/rec-bookshop/.writeskew/writeskew-report.html 30
for c in b1-race-window b2-scan b3-report b2b-verify; do swift design/demo/record/mp4.swift /tmp/rec-clips/$c 30 design/demo/clips/$c.mp4 2; done
```

Before the fix, copy the report somewhere: `writeskew report` after the fix would describe the fixed app. `mp4.swift` uses macOS AVFoundation, so no ffmpeg is needed. Playwright's own recorder writes only WebM, so every video here is made from screenshots: each frame is drawn for its exact time, then captured.

| File | What it does |
|---|---|
| `record.py` | Runs a command in a pseudo-terminal and writes an asciicast v2 file. |
| `stage.cjs` | Builds the stage page from `player.html`, the casts, the stills, the real `app/checkout.py`, the fonts and the mark. |
| `make.cjs` | The 30-second cut, frame by frame (8 fps at 800 × 450 for the GIF, 30 fps at 2.4× for the MP4). |
| `clips.cjs` | The backup clips, frame by frame. |
| `stills.cjs` | The two report pictures, from the real report. |
| `gif.py`, `mp4.swift` | Frames to GIF (Pillow, fails above 5 MB), frames to H.264 MP4. |

## Checks

- **GIF on a phone.** Not checked on a real phone. On a 360 px phone, GitHub shows the GIF about 328 px wide, so the 29 px caption is about 12 px high and the terminal text about 7 px. The caption carries the story; the terminal is legible from the MP4. Check by hand on GitHub once this is merged.
- **MP4.** Frames pulled back out of each file with AVFoundation, at 10, 16 and 28 s for the README cut and at several times for each clip: every frame decodes, and the durations are as written.
