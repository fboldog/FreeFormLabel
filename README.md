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
- **Margins for each side.** Set one margin for all sides, or four different ones.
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
| Ctrl+T | Fit text |
| Ctrl+Shift+V | Paste without style |
| Ctrl+E | Export PDF |
| Ctrl+P | Print |

## Print without the DYMO driver

A DYMO LabelWriter 450 can be driven by the app itself, so DYMO's software is not
needed. In the print window, turn on **Print directly, without the DYMO driver**.
You can then also set:

- **Darkness**, from light to dark
- **Quality**: fast, or fine for small text
- **Position**: move the text a little if it is not centred. This is remembered for
  each label size.

**Calibrate…** centres the print and finds the best margins. Do it once for each label
size:

1. Print the test pattern from the calibration window.
2. Lay the label flat, best on something dark, and take a photo from straight above.
3. Click **Measure from a photo…**, open the photo and click the four round targets.
4. The app marks the edges of the label. Drag a line if it is not on the edge.
5. Click **Use this**, then **Apply**.

You can also measure the four gaps between the frame and the edges of the label with a
ruler and type them in. Labels shorter than 30 mm or lower than 20 mm have no room for
the targets, so use a ruler there.

The app then sets the position and the margins, and uses them again the next time you
choose this label size.

On the test pattern, each ruler starts at the label edge, with a mark every 1 mm and a
number at 5 mm. Missing marks show where the printer cannot print.

This works for the LabelWriter 400 and 450, but not for the 4XL, 550 or 5XL.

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

## Good to know

- **Auto-fit** resizes the text when you change the label size. Turn it off to
  keep your font sizes.
- Label printers cannot print right up to the edge. The print window warns you if
  some text would be cut off, and shows the smallest margins you can use. To set
  them, turn off **Same on all sides** and enter each one.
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
uv run --group build pyinstaller --windowed --name FreeformLabel --icon packaging/freeformlabel.ico --add-data freeformlabel/icon.png:freeformlabel freeformlabel/__main__.py
```

GitHub builds it on every push to `main`. To publish a release, push a version tag
such as `v0.1.0`.

To add a label size, edit `freeformlabel/labels.py`.
