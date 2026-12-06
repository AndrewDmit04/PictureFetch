# PictureFetch

**Web pictures → DaVinci Resolve timeline.** Search for pictures from inside Resolve, keep only the transparent ones (or only the solid ones), and drop the one you want straight onto your timeline. It also lands in your Pictures folder and the Media Pool.

The sister plugin of [FetchFX](../FetchFX), which does the same for sound effects.

> macOS only · built for DaVinci Resolve Studio 21.2

---

## What it does

- **Search or paste**: type something like `fire png` or `arrow`, or paste a direct link to a picture.
- **Two sources**:
  - **Web (DuckDuckGo)**: pictures from all over the internet.
  - **Openverse**: openly licensed pictures (Creative Commons / public domain) with the license and creator shown.
- **Background filter**: *Any background*, *Transparent only* or *Solid only*. PictureFetch downloads each picture and checks its pixels, so a "transparent PNG" with a fake checkerboard painted in won't fool it.
- **Size filter**: Any, Large, Medium or Small.
- **Thumbnail grid** of 12 per page. See-through areas show a checkerboard, and each caption gives the size and says *transparent* where it applies.
- **One click, three places** (or just **double-click** a thumbnail):
  1. saved into your **Pictures folder** (in the sub-folder you pick, e.g. `overlays/`)
  2. imported into the **Media Pool** bin `Pictures / <sub-folder>`
  3. placed on the **timeline at the playhead**, for the number of seconds you choose, on the first free video track **above** the clips already there, so it's never hidden
- **Ready for Resolve**: WebP, GIF, AVIF and other formats are converted to PNG (transparency kept). PNG, JPG and TIFF are saved untouched.
- **Credits kept**: the source page goes into the clip's *Comments*. Openverse credit lines also go into `PictureFetch credits.txt` in your Pictures folder.
- **Cleans up after itself**: thumbnails and downloaded-but-unused pictures are deleted when you start a new search and when you close the window.

## Quick install

```bash
cd PictureFetch
./install.sh
```

The installer checks for ffmpeg (offering to install it with Homebrew) and copies the plugin into Resolve's Scripts folder.

Then in Resolve: **Workspace ▸ Scripts ▸ PictureFetch**

For the full step-by-step guide, see **[INSTALL.md](INSTALL.md)**.

## Using it

1. Open **Workspace ▸ Scripts ▸ PictureFetch**.
2. Pick a **source** and a **background** (e.g. *Transparent only*), type what you're looking for and press **Enter**.
3. Thumbnails fill in as each picture is checked. Use **Next ▶** for more.
4. Click a thumbnail to see it larger, with its size, site and license. **Source page ↗** opens where it came from.
5. Check the **Name**, pick a **Save to** folder and how many **sec** it should last.
6. Press **⬇ Download & place on timeline**, or simply **double-click** the thumbnail.

Your source, filters, folder, length and the two checkboxes (**Place at playhead**, **Add to Media Pool**) are remembered between sessions.

## Where things live

| What | Location |
|---|---|
| The plugin | `~/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Utility/PictureFetch.py` |
| Settings | `~/Library/Application Support/PictureFetch/settings.json` |
| Temporary files (auto-deleted) | `~/Library/Caches/PictureFetch/` |
| Your downloads | your Pictures folder (shown at the bottom of the window; change it with **Change…**). If you use FetchFX it starts next to your SFX folder (e.g. `editing/SFX` → `editing/Pictures`), otherwise `~/Pictures/PictureFetch`. |
| Openverse credits | `PictureFetch credits.txt` in your Pictures folder |

`~/Library` is hidden in Finder. Use **Go ▸ Go to Folder…** (⇧⌘G) and paste the path.

## Project layout

```
PictureFetch/
├── README.md              ← you are here
├── INSTALL.md             ← full install guide + troubleshooting
├── CHANGELOG.md
├── install.sh             ← one-command installer
├── uninstall.sh           ← removes the plugin (and optionally its settings)
├── src/
│   └── PictureFetch.py    ← the plugin (one self-contained Python file)
├── docs/
│   └── HOW-IT-WORKS.md    ← architecture and internals
└── tests/                 ← offline test harness (fake Resolve + fake web)
```

## A note on rights

Pictures on the web belong to the people who made them. **Web** results can be anything, so only use those you have the rights to use (your own, ones you've licensed, or ones the owner allows). **Source page ↗** helps you check. **Openverse** results are openly licensed, but most licenses still ask you to credit the creator, and some don't allow commercial use (*NC*) or changes (*ND*). The license is shown on each picture, and the credit line is saved for you.
