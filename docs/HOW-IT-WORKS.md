# How PictureFetch works

PictureFetch is one self-contained Python file, `src/PictureFetch.py`. DaVinci Resolve runs it from **Workspace ▸ Scripts**. Everything runs locally: there is no server and no account. It's built the same way as FetchFX, so the two files share most of their plumbing (the `Proc` class, the timer loop, Media Pool import and playhead handling).

## The pieces

| Piece | Used for |
|---|---|
| **Resolve scripting API** (`resolve`, `bmd` globals) | Media Pool import, clip metadata, timeline placement, reading the playhead |
| **Fusion UIManager** (`fusion.UIManager`, `bmd.UIDispatcher`) | The window: search box, filters, the 4 × 3 thumbnail grid, preview card, buttons |
| **curl** (built into macOS) | Searching DuckDuckGo and Openverse, downloading pictures |
| **ffprobe** | Reading each download's real format and size (and rejecting anything that isn't a picture) |
| **ffmpeg** | Measuring transparency, making thumbnails and previews, converting to PNG |
| **open / pbpaste / osascript** (macOS) | Source page button, Paste button, folder picker |

## Flow

```
words ─► DuckDuckGo:  GET duckduckgo.com/?q=…            → vqd token
                       GET duckduckgo.com/i.js?q=…&vqd=…&f=… → 100 results (+ "next")
      └► Openverse:   GET api.openverse.org/v1/images/?q=…   → 20 results (+ page_count)
link  ─► one result, the link itself

each result (up to 6 at once, only as many as the grid needs) ─► FETCH_SCRIPT
  curl the picture (browser user agent, its page as referer, 40 MB cap)
  ffprobe   → codec,width,height        (not a known picture codec → dropped)
  ffmpeg    → alpha plane, ≤256 px, raw  (≥4 pixels below 250/255 → transparent)
  ffmpeg    → 288×192 thumbnail + 420×280 preview, checkerboard behind see-through parts
  passes the Background filter? ─► appended to the grid

⬇ Download (or double-click) ─► picture is already downloaded and checked
  PNG / JPG / TIFF → copied as is      others → ffmpeg → PNG (alpha kept)
  ├► <Pictures folder>/<sub-folder>/<Name>.png     (never overwrites: "Name (2).png")
  ├► MediaPool.ImportMedia → bin Pictures/<sub-folder>, Comments = source / credit
  ├► MediaPool.AppendToTimeline at the playhead, on top, for N seconds
  └► Openverse credit → "PictureFetch credits.txt"
```

### Searching
- **DuckDuckGo** has no official image API. PictureFetch does what its web page does: fetch a `vqd` token for the search words, then ask `i.js` for results. The filter string `f=` is `time,size,color,type,layout,license`, so *Transparent only* sends `,,,type:transparent,,` and *Large* sends `,size:Large,,,,`. *Solid only* sends no type, because solid graphics (charts, clip art) aren't photos. Each picture's pixels decide instead. A failed results request gets one retry with a fresh token. Because this isn't an official API, DuckDuckGo may change it or turn away automatic searches. When that happens PictureFetch says so and suggests Openverse.
- **Openverse** is an official API from WordPress.org. Without an account it allows 20 results per page and a limited number of searches per minute (HTTP 429 → a plain message). *Transparent only* asks for `extension=png`, size filters map to `size=large|medium|small`, and SVGs and files over 40 MB are skipped.

### Checking each picture
Search engines guess whether a picture is transparent from its name or its file type, and many "transparent PNGs" online are ordinary pictures with a checkerboard painted in. PictureFetch downloads every candidate and looks at the pixels:

1. `ffprobe` must report a known picture codec (`png`, `mjpeg`, `webp`, `gif`, `tiff`, `bmp`, `av1`/AVIF…) with a real width and height. An error page saved as `.png` gets dropped here. ffprobe will happily "read" an HTML page as some odd format, so the list of allowed codecs matters.
2. `ffmpeg … format=rgba,alphaextract` writes the alpha plane, scaled to at most 256 px, as raw bytes. Converting to `rgba` first means a picture with no alpha channel reads as fully opaque (all 255). A picture counts as **transparent** when at least 4 of those pixels are below 250. An opaque PNG that merely *has* an alpha channel counts as solid.
3. One `ffmpeg` call makes both the grid thumbnail and the preview from a single `filter_complex`. A `geq` checkerboard is generated at the size of the scaled picture and the picture is overlaid on it, so only see-through parts show the checkerboard. Then it's padded to the tile with dark grey.

In *Transparent only* mode, results whose link ends in `.jpg`/`.jpeg` are skipped without downloading, since JPEG has no transparency.

### Keeping the window responsive
Exactly like FetchFX: every external tool runs as a child process with a non-blocking pipe, and a 120 ms UI timer reads their output and calls completion handlers. The same tick runs the **scheduler**, which:

- starts downloads (at most 6 at once) until there are enough checked pictures for **this page and the next one**, so **Next ▶** is usually instant. In filtered modes it looks 1.5× further ahead, since some pictures won't pass.
- asks the search engine for the next page of results once every result so far has been started, until it runs dry, reaches 400 results, or 3 pages in a row add nothing new.

The grid list is **append-only**: a picture is added when its check finishes and passes the filter, so thumbnails never shuffle under your mouse. Every search bumps a generation number, and late answers from an older search are ignored.

### Placing on the timeline
1. Read the playhead with `Timeline.GetCurrentTimecode()` and convert it to a frame number (drop-frame aware).
2. Find the highest video track with a clip between the playhead and the end of the new picture, then use the first track **above** it that isn't locked or switched off. If there isn't one, add a video track. Pictures always land on top and never overwrite anything.
3. `MediaPool.AppendToTimeline([{mediaPoolItem, mediaType: 1, trackIndex, recordFrame, startFrame: 0, endFrame: N-1}])`, where N is the length in seconds × the timeline frame rate. If Resolve refuses the custom length, it retries without it (Resolve's standard still length). If the placed clip's length differs, the status line says so.
4. Put the playhead back where it was. Resolve moves it to the end of the new clip.

For transparent pictures, if the clip's *Alpha mode* reads `None`, it's set to `Straight` (PNG alpha is straight, not premultiplied).

### File names
New files never overwrite: a second `Logo.png` becomes `Logo (2).png`. The brackets are deliberate. Resolve can treat `Logo 2.png`, `Logo 3.png` as frames of one image sequence, and brackets avoid that.

### Temporary files
Everything temporary lives in `~/Library/Caches/PictureFetch/`:

| Folder | What | Deleted when |
|---|---|---|
| `images/` | downloaded originals (`<hash>.img`) | new search · closing the window · next launch |
| `tiles/` | grid thumbnails and previews | new search · closing the window · next launch |
| `search/` | raw search responses | new search · closing the window · next launch |
| `convert-*.png` | a picture being converted to PNG | as soon as it's moved into your Pictures folder |

## Settings

`~/Library/Application Support/PictureFetch/settings.json` stores the Pictures folder, source, background and size filters, last sub-folder, length and the two checkboxes. On first run, PictureFetch reads FetchFX's settings to put the Pictures folder next to your SFX folder.

## Developing

- The file runs from Resolve's menu as-is. To load it without opening the window (for testing), set `_PICTUREFETCH_NO_RUN = True` in the globals before `exec`, then create `PictureFetch()` yourself.
- **Tests**: `tests/` holds an offline harness with a fake UIManager, a fake Media Pool and timeline, and a local web server that imitates DuckDuckGo, Openverse and a picture host (including broken links, error pages disguised as PNGs and fake-checkerboard JPEGs). It runs the real curl/ffmpeg code paths:
  ```bash
  cd tests
  ./make_fixtures.sh        # once: makes the test pictures with ffmpeg
  python3 run_tests.py
  ```
  The fake UI raises an error if the plugin ever *reads* a widget's `Icon`, since that crashes Resolve.
- UIManager tips learned with FetchFX still apply:
  - **Don't put icons on tree (list) items.** Reading back an item's `Icon` crashes Resolve 21.2. PictureFetch's grid uses **buttons** with icons. It only ever *sets* `Icon` (and only when the file changes), never reads it.
  - **Widgets only send their default event** (`Clicked` for a Button, `CurrentIndexChanged` for a ComboBox). `ReturnPressed` and `EditingFinished` on the search box are switched on with `"Events": {…}`.
  - Buttons have no double-click event by default, so a double-click is two `Clicked` events on the same tile within 0.45 s.
  - Events fired by changing a widget from code are delivered later, inside `RunLoop()`. That's why a filter change compares the new settings with the last search before searching again.
- Resolve's own Python logs: **Workspace ▸ Console ▸ Py3**.
