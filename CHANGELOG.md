# Changelog

## 1.0.0: first release

PictureFetch is FetchFX's sister plugin: the same "search, preview, one click onto the timeline" idea, for pictures instead of sound.

### Features
- **Search pictures** from inside Resolve, from two sources:
  - **Web (DuckDuckGo)**: pictures from all over the internet, no account needed.
  - **Openverse**: openly licensed pictures (Creative Commons and public domain) from Flickr, Wikimedia Commons and others, with the license and creator shown.
- **Paste a picture link** to load that one picture instead.
- **Background filter**: *Any*, *Transparent only* or *Solid only*. Every picture is downloaded and checked for real see-through pixels, so fake "transparent" PNGs with a checkerboard baked in are caught.
- **Size filter**: Any, Large, Medium, Small.
- **Thumbnail grid**, 12 per page, with a checkerboard behind transparent areas and a caption (size, format, "transparent").
- **Preview card** with a larger picture, title, site, size, format and license, plus a **Source page ↗** button.
- **One click does it all** (or **double-click** a thumbnail): saves into your Pictures folder (sub-folder of your choice), imports into the Media Pool bin `Pictures/<sub-folder>`, and places the picture at the playhead for the length you choose, on the first free video track **above** whatever is already there.
- WebP, GIF, AVIF, BMP and other formats are converted to PNG (keeping transparency). PNG, JPG and TIFF are saved untouched.
- Transparent pictures get Resolve's alpha mode set to *Straight* if Resolve didn't detect it.
- The picture's source page (and Openverse credit line) is written into the clip's **Comments**. Openverse credits are also collected in `PictureFetch credits.txt` in your Pictures folder, ready to paste into a video description.
- Remembers your source, filters, Pictures folder, sub-folder, length and options.
- Pictures that won't download, aren't really pictures, or are blocked by their site never show up in the grid, so every thumbnail you see is ready to place.

### Under the hood
- Same non-blocking process handling as FetchFX: up to 6 pictures are downloaded and checked at once while the window stays responsive.
- The grid only downloads what it needs to fill the current page and the next one.
- Drop-frame-aware playhead → frame conversion.
- If Resolve refuses the custom still length, the picture is placed at Resolve's standard still length and the status line says so.
