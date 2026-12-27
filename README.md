# FreeformLabel

A simple label maker for Linux and Windows.

Type your text on the label, style it the way you like, then print it or save it
as a PDF. There are no templates and no databases.

![FreeformLabel with a jam label](docs/screenshot.png)

## Features

- **What you see is what you get.** You type directly on the label.
- **Mixed styles.** Each word can have its own font, size, bold, italic or underline.
- **Same text, different labels.** Choose another label size and the text is
  resized to fit.
- **Known label sizes.** DYMO (11354, 99010, 99012 and more), Brother DK, or your
  own size.
- **PDF export.** The page is the size of the label.
- **Direct printing** on Linux and Windows, made for label printers such as the DYMO
  LabelWriter 450.
- **Copy and paste.** Text from a browser or word processor keeps its style.
- **Markdown.** Open and export `.md` files.

## Start

### Windows, without Python

1. Open the **Actions** tab on GitHub and click the latest successful
   **Windows package** run.
2. Download `FreeformLabel-windows` (you must be signed in to GitHub).
3. Unzip it and start `FreeformLabel.exe`. Keep all the files together.

Windows may show a warning because the program is not signed. Choose
**More info**, then **Run anyway**.

### Linux or Windows, from the source

Install [uv](https://docs.astral.sh/uv/), then run this in the project folder:

```
uv run freeformlabel
```

## How to use

1. Choose your label at the top left.
2. Type your text. Select words to change their style.
3. Click **Fit text** to make the text as large as possible.
4. Click **Print** or **Export PDF**.

Use **File → Save** to keep the label and edit it later.

| Keys | Action |
|---|---|
| Ctrl+B, Ctrl+I, Ctrl+U | Bold, italic, underline |
| Ctrl+T | Fit text |
| Ctrl+Shift+V | Paste without style |
| Ctrl+E | Export PDF |
| Ctrl+P | Print |

## Good to know

- **Auto-fit** resizes the text when you change the label size. Turn it off to
  keep your font sizes.
- Label printers cannot print right up to the edge. The print window warns you if
  some text would be cut off.
- When you print a PDF, choose the right label in the printer settings and print at
  100% or "actual size".
- Markdown files do not keep fonts, sizes or alignment. Save a `.label` file if you
  want to edit the label again.

## For developers

Run the tests:

```
uv run pytest
```

Build the Windows program on Windows. The result is in `dist\FreeformLabel`:

```
uv run --group build pyinstaller --windowed --name FreeformLabel freeformlabel/__main__.py
```

GitHub builds it on every push to `main`. To publish a release, push a version tag
such as `v0.1.0`.

To add a label size, edit `freeformlabel/labels.py`.
