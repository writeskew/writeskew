# Slide decks

One builder for the writeskew decks: the CCA presentation (`course/presentation/`, S5-E-05) and the 6 December demo deck (`design/demo/slides/`, S5-E-04). It writes each deck three ways:

| File | Use it for |
|---|---|
| `<name>.html` | Presenting. One file with the brand fonts embedded. It loads its figures from the repository, so open it inside a checkout. |
| `<name>.pdf` | The backup. One page per slide, 1280 × 720, everything embedded. Works on any machine. |
| `<name>.pptx` | Editing in PowerPoint, Keynote or Google Slides. Real text boxes, tables and speaker notes, one section per speaker. |

## Build

```bash
# once, in a scratch folder outside the repo (neither is a project dependency)
npm install pptxgenjs@3.12.0 playwright@1.62.1 && npx playwright install chromium
export NODE_PATH=<that folder>/node_modules

node design/deck/build.cjs course/presentation/deck.cjs
node design/deck/build.cjs course/presentation/deck.cjs --preview /tmp/slides   # also one PNG per slide
```

Figure crops use macOS `sips`. Change the content in the deck file (`deck.cjs`), never in the outputs: they are rebuilt from it.

## Present

Open the HTML in Chrome, press `F` for full screen. Arrows, space or a click move between slides. `N` shows the speaker notes. Click a figure to see it full size, and click again to close it. `#7` at the end of the URL opens slide 7.

## How it is made

- **One layout, two renderers.** `layout()` places every element on a 1280 × 720 px slide. The HTML renderer draws the list with absolute positions; the PPTX renderer draws the same list at 96 px to the inch and 0.75 pt to the px. So the two decks match. Checked by exporting the PPTX from Keynote to PDF and comparing it with the HTML, slide by slide.
- **Paper, like the report.** Light tokens from `design/tokens.css`: ink on paper, the brand inks only in the mark and in large numbers, `--failure` only on a missed target, `--pass` only on a met one. Square bullets are the mark's cell. No shadows and no gradients, as in `design/brand.md`.
- **Fonts.** The HTML embeds the Atkinson Hyperlegible subsets from `site/fonts/`. The PPTX uses Arial and Courier New, because teammates' laptops do not have Atkinson installed and a missing font would reflow the text. To use the brand font in the PPTX, install Atkinson Hyperlegible Next (SIL OFL) and change the theme fonts in one place: PowerPoint's Design, Variants, Fonts.
- **Figures.** The HTML and PDF use the course diagrams where they are and crop with CSS, so the repository holds each picture once. The PPTX embeds cropped copies at most 1800 px wide.
- **Accessibility.** Every figure has alt text, in both the HTML and the PPTX. Each HTML slide is a labelled group, and tables have header cells. Text is at least 13 px (10 pt).

## Slide kinds

`title`, `end`, and content slides made of: `lead`, `points`, `stats` (`[value, label, tone]`), `figure` or `figures` (`{src, alt, caption, crop}`), `code` (`layout: "terminal"` for a wider one), `table` (`{head, widths, rows}`) and `columns` (`[{head, items}]`). Every slide has `who`, `section` and `notes`.
