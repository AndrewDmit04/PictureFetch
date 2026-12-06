# Installing PictureFetch

PictureFetch is a Python script that DaVinci Resolve runs from its **Workspace ▸ Scripts** menu. It uses `curl` (built into macOS) to search and download, and `ffmpeg` to check transparency, make thumbnails and convert pictures.

- [Requirements](#requirements)
- [Option A: install with the script (recommended)](#option-a-install-with-the-script-recommended)
- [Option B: install by hand](#option-b-install-by-hand)
- [Your Pictures folder](#your-pictures-folder)
- [Check that it works](#check-that-it-works)
- [Updating](#updating)
- [Uninstalling](#uninstalling)
- [Troubleshooting](#troubleshooting)

---

## Requirements

| Needed | Why | How to get it |
|---|---|---|
| **macOS** | PictureFetch uses macOS tools (`curl`, `pbpaste`, `open`, Finder dialogs). | – |
| **DaVinci Resolve** | The host app. Built for **Resolve Studio 21.2**. Menu scripts also run in the free version, but that hasn't been tested. | [blackmagicdesign.com](https://www.blackmagicdesign.com/products/davinciresolve) |
| **Python 3** | Resolve 21.1 and newer bring their own. Older versions need the python.org installer. | [python.org/downloads/macos](https://www.python.org/downloads/macos/) |
| **Homebrew** | Easiest way to install ffmpeg. | [brew.sh](https://brew.sh) |
| **ffmpeg** | Checks transparency, makes thumbnails, converts WebP/GIF/AVIF to PNG. If you installed FetchFX, you already have it. | `brew install ffmpeg` |

`curl`, `pbpaste`, `open` and `osascript` are built into macOS. No account or API key is needed for either search source.

---

## Option A: install with the script (recommended)

1. Open **Terminal** and go to the PictureFetch folder:
   ```bash
   cd ~/Desktop/job/projects/PictureFetch
   ```
2. Run the installer:
   ```bash
   ./install.sh
   ```
   It will:
   - check for DaVinci Resolve and Python 3
   - check for ffmpeg and offer to install it with Homebrew if it's missing
   - copy `src/PictureFetch.py` into Resolve's Scripts folder

   Add `--yes` to answer "yes" to every question automatically: `./install.sh --yes`

3. If Resolve was open, restart it once so the new menu item appears.

> If macOS says *permission denied*, make the scripts executable first: `chmod +x install.sh uninstall.sh`

---

## Option B: install by hand

1. Install ffmpeg:
   ```bash
   brew install ffmpeg
   ```
2. Copy the plugin into Resolve's Scripts folder:
   ```bash
   mkdir -p ~/Library/Application\ Support/Blackmagic\ Design/DaVinci\ Resolve/Fusion/Scripts/Utility
   cp src/PictureFetch.py ~/Library/Application\ Support/Blackmagic\ Design/DaVinci\ Resolve/Fusion/Scripts/Utility/
   ```
   Scripts in the **Utility** folder show up in **Workspace ▸ Scripts** on every page.
3. Restart Resolve.

---

## Your Pictures folder

The bottom of the PictureFetch window shows **Pictures folder: …**. On first run PictureFetch picks one for you:

- If you use **FetchFX**, it goes next to your SFX folder (for example `~/Desktop/editing/SFX` → `~/Desktop/editing/Pictures`).
- Otherwise `~/Pictures/PictureFetch`.

The folder is created the first time you download something. Click **Change…** to pick another one. Its sub-folders (`overlays`, `logos`, `backgrounds`, …) appear in the **Save to** list. Type a new name there to create a new sub-folder.

---

## Check that it works

1. **Workspace ▸ Scripts ▸ PictureFetch** opens a window titled *PictureFetch — Pictures → Timeline*.
2. Set the background to **Transparent only**, type `fire` and press **Enter**. Within a few seconds, thumbnails with a checkerboard behind them start filling the grid.
3. Click one. The larger preview, title, size and site show up, and the **Name** field fills in.
4. Open a project with a timeline, put the playhead where you want the picture, and press **⬇ Download & place on timeline** (or double-click the thumbnail). The status line turns green and says which track it went on.

---

## Updating

Copy or pull the new version, then run `./install.sh` again. Your settings are kept.

---

## Uninstalling

```bash
./uninstall.sh
```

This removes the plugin from Resolve, deletes its temporary files and asks whether to also delete its settings. It **never** touches your Pictures folder, the pictures you downloaded, or your Resolve projects.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| **PictureFetch isn't in Workspace ▸ Scripts** | Restart Resolve. Check the file is at `~/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Utility/PictureFetch.py`. |
| **Clicking PictureFetch does nothing** | Open **Workspace ▸ Console** and pick **Py3** to see the error. On Resolve older than 21.1, install Python 3 from python.org. |
| **"ffmpeg is needed"** | `brew install ffmpeg`, then close and reopen the PictureFetch window. |
| **"DuckDuckGo didn't answer / refused the search"** | DuckDuckGo sometimes turns away automatic searches for a few minutes. Wait a minute and search again, or switch the source to **Openverse**. |
| **"Openverse's free search limit is used up"** | Openverse limits searches without an account. Wait a few minutes, or switch to **Web**. |
| **Few results with *Transparent only*** | Many pictures labelled "transparent" online aren't really. PictureFetch hides those. Try words like `png`, `cutout`, `sticker`, `logo` or `icon`, or press **Next ▶** to check more. |
| **A pasted link says "it isn't a picture"** | You copied the page, not the picture. In your browser, right-click the picture → **Copy Image Address**, then paste that. |
| **Picture is too short/long on the timeline** | Change the **sec** box before downloading. If the status line says *Resolve made it … long*, Resolve used its standard still length (Preferences ▸ User ▸ Editing ▸ *Standard still duration*). Trim the clip by hand. |
| **Transparent picture shows a black background** | Select the clip in the Media Pool ▸ right-click ▸ **Clip Attributes** ▸ *Alpha Mode* ▸ **Straight**. PictureFetch tries to do this automatically. |
| **Picture landed on a new video track** | That's on purpose. PictureFetch puts pictures above everything at the playhead and never covers or overwrites a clip, so it adds a track when the top ones are busy, locked or switched off. |
| **Want to start over** | Delete `~/Library/Application Support/PictureFetch/settings.json`. |

Still stuck? See [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md) for how each step works under the hood.
