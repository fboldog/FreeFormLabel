# FreeformLabel

A simple label maker for Linux and Windows.

Type your text on the label, style it the way you like, then print it or save it
as a PDF. There are no templates and no databases.

![FreeformLabel with a jam label](docs/screenshot.png)

## Features

- **What you see is what you get.** You type directly on the label.
- **Mixed styles.** Each word can have its own font, size, bold, italic or underline.
- **Text alignment.** Left, center, right or justified, for each paragraph.
- **Same text, different labels.** Choose another label size and the text is
  resized to fit.
- **Known label sizes.** DYMO (11354, 99010, 99012 and more), Brother DK, or your
  own size.
- **Margins for each side.** Set one margin for all sides, or four different ones.
- **PDF export.** The page is the size of the label.
- **Printing** on Linux and Windows, made for label printers such as the DYMO
  LabelWriter 450.
- **No DYMO driver needed.** The app can drive a LabelWriter 450
  [by itself](#print-without-the-dymo-driver).
- **Calibration from a photo.** Print a test label, take a photo of it, and the app
  [sets the position and margins](#calibrate-the-printer).
- **Copy and paste.** Text from a browser or word processor keeps its style.
- **Markdown.** Open and export `.md` files.

## Start

### Windows, without Python

1. Open the [latest release](https://github.com/fboldog/FreeFormLabel/releases/latest).
2. Download `FreeformLabel-windows.zip`.
3. Unzip it and start `FreeformLabel.exe`. Keep all the files together.

Windows may show a warning because the program is not signed. Choose
**More info**, then **Run anyway**.

The Windows program can update itself. When a new version is out, a button appears at the
bottom right. Click it to download the update, install it and restart. The app first makes
sure that the download is not damaged, and asks before it closes an unsaved label.

It asks GitHub for the newest version when it starts, about once a day, and sends nothing
about you or your labels. To stop this, turn off **Help → Check automatically**. You can
still use **Help → Check for updates**.

### Arch Linux

This builds and installs a package from the newest version on GitHub:

```
cd packaging/arch
makepkg -si
```

FreeformLabel is then in your start menu, uses your desktop's theme and opens
`.label` files. To remove it, run `sudo pacman -R freeformlabel-git`.

### Linux or Windows, from the source

Install [uv](https://docs.astral.sh/uv/), then run this in the project folder:

```
uv run freeformlabel
```

### Linux, from the source with your desktop theme

Started with `uv`, the app has a neutral look, because it brings its own copy of Qt.
To use your desktop's theme, install PySide6 and markdown-it-py from your
distribution. On Arch Linux:

```
sudo pacman -S pyside6 python-markdown-it-py
```

Then run this in the project folder:

```
/usr/bin/python3 -m freeformlabel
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
| Ctrl+L, Ctrl+Shift+C, Ctrl+R, Ctrl+J | Align left, center, right, justify |
| Ctrl+T | Fit text |
| Ctrl+Shift+V | Paste without style |
| Ctrl+E | Export PDF |
| Ctrl+P | Print |

## Print without the DYMO driver

The app can drive a DYMO LabelWriter 450 itself. This gives you more control over the
print, and DYMO's software is not needed.

![The print window with direct printing turned on](docs/print.png)

1. Click **Print** and choose your LabelWriter.
2. Turn on **Print directly, without the DYMO driver**.
3. Click **Calibrate…** the first time you use a label size.
4. Click **Print**.

| Setting | What it does |
|---|---|
| Darkness | From light to dark |
| Quality | Fast, or fine for small text |
| Move right, Move down | Moves the print a little. Use a minus sign for left or up. |

The position is remembered for each label size.

Direct printing is tested with the LabelWriter 450. The LabelWriter 400 uses the same
commands, but is not tested. The 4XL, 550 and 5XL are not supported.

### Windows without DYMO software

Windows still needs a printer entry to send the data to. Connect the printer, open
PowerShell **as administrator**, and find its USB port:

```
Get-PrinterPort | Where-Object Name -like "USB*"
```

Then create the entry. Change `USB001` if your port has another name:

```
Add-PrinterDriver -Name "Generic / Text Only"
Add-Printer -Name "DYMO 450 direct" -DriverName "Generic / Text Only" -PortName "USB001"
```

Choose **DYMO 450 direct** in the app's print window. Do not print to it from other
programs: they would send plain text.

These steps are not tested yet on a computer that never had DYMO's software.

## Calibrate the printer

Every printer places the print a little differently. Calibration centres it and finds the
smallest margins, so you can use as much of the label as possible. It works with direct
printing. Do it once for each label size.

![The app has found the edges of a label in a photo](docs/calibrate.png)

*The green lines mark the edges the app found. This example uses a simulated photo.*

1. In the print window, click **Calibrate…**, then **Print test pattern**.
2. Lay the label flat, best on something dark, and take a photo from straight above.
3. Copy the photo to your computer as JPEG or PNG.
4. Click **Measure from a photo…**, open the photo and click the four round targets, in
   any order.
5. The app marks the edges of the label. Drag a line if it is not on the edge.
6. Click **Use this**, then **Apply**.

The app sets the position and the margins, and uses them again the next time you choose
this label size. Each computer keeps its own settings.

**Without a photo:** measure the four gaps between the frame and the edges of the label
with a ruler, and type them in. Small labels, under 30 mm wide or 20 mm high, have no room
for the targets, so use a ruler for those.

**Reading the test pattern:** each ruler starts at the label edge, with a mark every 1 mm
and a number at 5 mm. Missing marks show where the printer cannot print.

## Good to know

- **Auto-fit** resizes the text when you change the label size. Turn it off to
  keep your font sizes.
- Label printers cannot print right up to the edge. The print window warns you if
  some text would be cut off, and shows the smallest margins you can use. Calibration
  sets them for you. To enter them yourself, turn off **Same on all sides**.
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
uv run --group build pyinstaller --windowed --name FreeformLabel --icon packaging/freeformlabel.ico --add-data freeformlabel/icon.png:freeformlabel --copy-metadata freeformlabel freeformlabel/__main__.py
```

GitHub builds it on every push to `main`. To publish a release, change the version
in `pyproject.toml`, run `uv lock`, commit both files, and push a version tag such as
`v0.3.0`.

To add a label size, edit `freeformlabel/labels.py`.
