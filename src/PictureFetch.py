#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PictureFetch  -  Pictures from the web for DaVinci Resolve (macOS)

Open it from:  Workspace > Scripts > PictureFetch

Search the web (or Openverse's library of free-to-use pictures), keep only the
transparent ones (or only the solid ones), click a picture to preview it, then
download it. The plugin
  1. saves it into your Pictures folder (in the sub-folder you pick)
  2. imports it into the Media Pool bin  Pictures / <sub-folder>
  3. drops it on the current timeline at the playhead, on the first free video
     track above whatever is already there, for the length you choose

Double-click a picture to do all of that in one go.

Requirements: ffmpeg (Homebrew: brew install ffmpeg). curl ships with macOS. See INSTALL.md.
Only use pictures you have the rights to use.
"""

__version__ = "1.0.0"

import glob
import hashlib
import html
import json
import math
import os
import re
import shutil
import struct
import subprocess
import time
import zlib
from urllib.parse import parse_qs, urlencode, urlparse, unquote

APP_NAME = "PictureFetch"
WIN_ID = "PictureFetchWin"
TIMER_ID = "PictureFetchTick"

HOME = os.path.expanduser("~")
SUPPORT_DIR = os.path.join(HOME, "Library", "Application Support", APP_NAME)
SETTINGS_PATH = os.path.join(SUPPORT_DIR, "settings.json")
FETCHFX_SETTINGS_PATH = os.path.join(HOME, "Library", "Application Support", "FetchFX",
                                     "settings.json")
CACHE_DIR = os.path.join(HOME, "Library", "Caches", "PictureFetch")   # no spaces: used in <img src>
IMG_DIR = os.path.join(CACHE_DIR, "images")      # downloaded originals, already checked
TILE_DIR = os.path.join(CACHE_DIR, "tiles")      # grid thumbnails and preview pictures
SEARCH_DIR = os.path.join(CACHE_DIR, "search")   # raw search responses
EMPTY_TILE = os.path.join(CACHE_DIR, "empty.png")
LOADING_TILE = os.path.join(CACHE_DIR, "loading.png")

COLS, ROWS = 4, 3
TILES = COLS * ROWS
TILE_W, TILE_H = 144, 96            # grid thumbnails (files are made at 2x for Retina screens)
PREVIEW_W, PREVIEW_H = 210, 140     # preview card picture
MAX_FETCHES = 6                     # pictures downloaded and checked at the same time
MAX_IMAGE_BYTES = 40 * 1024 * 1024
MAX_RESULTS = 400
DOUBLE_CLICK_SECONDS = 0.45
DEFAULT_LENGTH = 5.0
ROOT_CATEGORY = "Pictures (main folder)"
MEDIA_POOL_BIN = "Pictures"

BROWSER_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
API_UA = "PictureFetch/%s (DaVinci Resolve plugin)" % __version__
DDG_URL = "https://duckduckgo.com/"
DDG_IMAGES_URL = "https://duckduckgo.com/i.js"
OPENVERSE_URL = "https://api.openverse.org/v1/images/"
OPENVERSE_PAGE_SIZE = 20            # the most Openverse allows without an account

SOURCES = [
    ("web", "Web  (DuckDuckGo)"),
    ("openverse", "Openverse  (free to use)"),
]
BACKGROUNDS = [
    ("any", "Any background"),
    ("transparent", "Transparent only"),
    ("solid", "Solid only"),
]
SIZES = [
    ("", "Any size"),
    ("large", "Large"),
    ("medium", "Medium"),
    ("small", "Small"),
]

EXTRA_BIN_DIRS = ["/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin"]
# What ffprobe calls the formats we accept. Anything else (a web page, an error page, a
# video...) is not a picture, even if ffprobe manages to read something out of it.
IMAGE_CODECS = {"png", "apng", "mjpeg", "jpegls", "webp", "gif", "tiff", "bmp", "av1",
                "jpeg2000", "targa", "qoi", "jpegxl"}
# Formats Resolve reads as they are. Everything else is converted to PNG.
KEEP_AS_IS = {"png": ".png", "apng": ".png", "mjpeg": ".jpg", "tiff": ".tif"}
FORMAT_NAMES = {"png": "PNG", "apng": "PNG", "mjpeg": "JPG", "jpegls": "JPG", "webp": "WEBP",
                "gif": "GIF", "tiff": "TIFF", "bmp": "BMP", "av1": "AVIF", "jpeg2000": "JP2",
                "targa": "TGA", "qoi": "QOI", "jpegxl": "JXL"}
SKIP_EXTS = (".svg", ".svgz", ".ico", ".pdf", ".eps", ".ai", ".psd", ".heic", ".heif",
             ".mp4", ".mov", ".webm", ".html", ".htm", ".php")
IMAGE_URL_RE = re.compile(r"\.(png|jpe?g|gif|webp|avif|bmp|tiff?)(\?|#|$)", re.I)
VQD_RE = re.compile(r"""vqd=["']?([\w-]+)""")
OPENVERSE_LICENSES = {"cc0": "CC0 (public domain)", "pdm": "Public domain",
                      "by": "CC BY", "by-sa": "CC BY-SA", "by-nd": "CC BY-ND",
                      "by-nc": "CC BY-NC", "by-nc-sa": "CC BY-NC-SA", "by-nc-nd": "CC BY-NC-ND",
                      "sampling+": "CC Sampling+", "nc-sampling+": "CC NC-Sampling+"}

# Downloads one picture, checks it really is a picture, measures its transparency and makes
# its thumbnail + preview. Arguments: ffmpeg ffprobe file alpha-file tile preview filter,
# then the whole curl command (which writes to "file").
FETCH_SCRIPT = r'''
ffmpeg="$1"; ffprobe="$2"; out="$3"; araw="$4"; tile="$5"; prev="$6"; fc="$7"; shift 7
rm -f "$out" "$araw" "$tile" "$prev"
code=$("$@")
rc=$?
echo "PFHTTP $code"
if [ $rc -ne 0 ]; then echo "PFFAIL curl $rc"; rm -f "$out"; exit 3; fi
case "$code" in 2*) ;; *) echo "PFFAIL http $code"; rm -f "$out"; exit 4 ;; esac
info=$("$ffprobe" -v error -select_streams v:0 -show_entries stream=codec_name,width,height -of csv=p=0 "$out" 2>/dev/null | head -n 1)
echo "PFINFO $info"
[ -n "$info" ] || exit 5
"$ffmpeg" -nostdin -y -v error -i "$out" -frames:v 1 -vf "scale=w='min(256,iw)':h='min(256,ih)':force_original_aspect_ratio=decrease:flags=area,format=rgba,alphaextract" -f rawvideo -pix_fmt gray "$araw" </dev/null || echo "PFNOALPHA"
"$ffmpeg" -nostdin -y -v error -i "$out" -filter_complex "$fc" -map "[t]" -frames:v 1 "$tile" -map "[p]" -frames:v 1 "$prev" </dev/null && echo "PFTILE"
'''


# --------------------------------------------------------------------------
# Resolve / Fusion handles
# --------------------------------------------------------------------------

def get_resolve():
    g = globals()
    if g.get("resolve"):
        return g["resolve"]
    if g.get("app"):
        try:
            return g["app"].GetResolve()
        except Exception:
            pass
    import DaVinciResolveScript as dvr  # external / fallback
    return dvr.scriptapp("Resolve")


def get_bmd():
    g = globals()
    if g.get("bmd"):
        return g["bmd"]
    import DaVinciResolveScript as dvr
    return dvr


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def load_settings():
    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_settings(data):
    try:
        os.makedirs(SUPPORT_DIR, exist_ok=True)
        with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception:
        pass


def tool_env():
    env = dict(os.environ)
    dirs = list(EXTRA_BIN_DIRS) + env.get("PATH", "").split(os.pathsep)
    dirs += ["/usr/bin", "/bin", "/usr/sbin", "/sbin"]
    seen, clean = set(), []
    for d in dirs:
        if d and d not in seen:
            seen.add(d)
            clean.append(d)
    env["PATH"] = os.pathsep.join(clean)
    # Resolve's embedded Python sets these; child processes don't need them.
    for k in ("PYTHONHOME", "PYTHONPATH", "PYTHONEXECUTABLE"):
        env.pop(k, None)
    return env


def find_tool(name):
    for d in EXTRA_BIN_DIRS + tool_env()["PATH"].split(os.pathsep):
        p = os.path.join(d, name)
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return None


def run_quick(cmd, timeout=20):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           env=tool_env(), stdin=subprocess.DEVNULL)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return -1, str(e)


def sanitize_name(name):
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', " ", name or "")
    name = re.sub(r"\s+", " ", name).strip().strip(".")
    return name[:100]


def clean_name(name):
    """A file name without a picture extension on the end ('logo.png' -> 'logo')."""
    name = sanitize_name(name)
    stripped = re.sub(r"\.(png|jpe?g|gif|webp|avif|bmp|tiff?|svg)$", "", name, flags=re.I).strip()
    return stripped or name


def unique_path(path):
    """'cat.png' -> 'cat (2).png' if taken. Brackets rather than a bare number, so Resolve never
    mistakes two pictures for frames of one image sequence."""
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    n = 2
    while os.path.exists("%s (%d)%s" % (base, n, ext)):
        n += 1
    return "%s (%d)%s" % (base, n, ext)


def pretty_path(p):
    return p.replace(HOME, "~", 1) if p.startswith(HOME) else p


def write_png(path, w, h, rgb):
    """Writes a plain one-colour PNG (used for empty grid slots) without needing ffmpeg."""
    row = b"\x00" + bytes(rgb) * w
    raw = row * h

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)

    data = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(data)


def url_ext(url):
    try:
        return os.path.splitext(unquote(urlparse(url).path))[1].lower()
    except Exception:
        return ""


def site_name(url):
    try:
        host = urlparse(url).netloc.lower()
    except Exception:
        return ""
    return host[4:] if host.startswith("www.") else host


def to_int(v):
    try:
        return int(float(v))
    except Exception:
        return 0


def result_key(url):
    return hashlib.sha1(url.encode("utf-8", "replace")).hexdigest()[:16]


def name_from_url(url):
    base = os.path.splitext(os.path.basename(unquote(urlparse(url).path)))[0]
    return re.sub(r"[_\-+]+", " ", base).strip() or "picture"


def image_filter():
    """ffmpeg filter that makes the grid thumbnail [t] and the preview [p] from one picture.
    Transparent areas get a checkerboard, so you can see what is see-through."""
    def chain(src, w, h, sq, label):
        ck = "if(mod(floor(X/%d)+floor(Y/%d),2),214,170)" % (sq, sq)
        return ("[{src}]scale={w}:{h}:force_original_aspect_ratio=decrease:flags=lanczos,"
                "format=gbrap,split[{l}i][{l}c];"
                "[{l}c]geq=r='{ck}':g='{ck}':b='{ck}':a='255'[{l}k];"
                "[{l}k][{l}i]overlay=format=auto,format=rgb24,"
                "pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=0x1b1b1b[{l}]"
                ).format(src=src, w=w, h=h, ck=ck, l=label)
    return ("[0:v]format=rgba,split=2[s1][s2];"
            + chain("s1", TILE_W * 2, TILE_H * 2, 10, "t") + ";"
            + chain("s2", PREVIEW_W * 2, PREVIEW_H * 2, 12, "p"))


def curl_cmd(url, out, ua, headers=(), timeout=20, referer="", max_bytes=0):
    """A curl command that saves the response to `out` and prints the HTTP status."""
    curl = "/usr/bin/curl" if os.access("/usr/bin/curl", os.X_OK) else (find_tool("curl") or "curl")
    cmd = [curl, "-sS", "-L", "--compressed", "--max-time", str(timeout), "-A", ua,
           "-o", out, "-w", "%{http_code}\\n"]
    if referer:
        cmd += ["-e", referer]
    if max_bytes:
        cmd += ["--max-filesize", str(max_bytes)]
    for h in headers:
        cmd += ["-H", h]
    return cmd + ["--url", url]


def http_status(lines):
    for line in reversed(lines):
        m = re.match(r"^(?:PFHTTP\s+)?(\d{3})$", line.strip())
        if m:
            return int(m.group(1))
    return 0


def read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def read_text(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception:
        return ""


def remove_quietly(*paths):
    for p in paths:
        if p:
            try:
                os.remove(p)
            except Exception:
                pass


def tc_to_frames(tc, fps, drop):
    parts = [int(x) for x in re.split(r"[:;.,]", tc.strip()) if x != ""]
    while len(parts) < 4:
        parts.insert(0, 0)
    h, m, s, f = parts[-4:]
    nom = int(round(fps))
    frames = (h * 3600 + m * 60 + s) * nom + f
    if drop and nom in (30, 60):
        d = 2 if nom == 30 else 4
        total_min = 60 * h + m
        frames -= d * (total_min - total_min // 10)
    return frames


def fmt_seconds(sec):
    sec = float(sec)
    return ("%g s" % round(sec, 2)) if sec < 60 else ("%d:%04.1f" % (sec // 60, sec % 60))


def parse_length(text):
    try:
        v = float((text or "").strip().replace(",", ".").rstrip("s").strip())
    except Exception:
        return None
    return v if 0.04 <= v <= 3600 else None


# --------------------------------------------------------------------------
# Search sources: turning their answers into one common shape
# --------------------------------------------------------------------------

def new_result(image, title="", page="", site="", width=0, height=0, **extra):
    r = {"key": result_key(image), "image": image, "title": (title or "").strip(),
         "page": page or "", "site": site or site_name(page or image),
         "width": to_int(width), "height": to_int(height),
         "license": "", "creator": "", "attribution": "",
         "state": "new",          # new -> fetching -> ok | bad   (or skipped)
         "alpha": None, "codec": "", "full": "", "tile": "", "preview": "", "error": ""}
    r.update(extra)
    if not r["title"]:
        r["title"] = name_from_url(image)
    return r


def usable_image_url(url):
    return (isinstance(url, str) and url.startswith(("http://", "https://"))
            and url_ext(url) not in SKIP_EXTS)


def ddg_result(d):
    image = d.get("image")
    if not usable_image_url(image):
        return None
    page = d.get("url") or ""
    return new_result(image, d.get("title"), page, site_name(page) or d.get("source") or "",
                      d.get("width"), d.get("height"))


def openverse_result(d):
    image = d.get("url")
    if not usable_image_url(image):
        return None
    if (d.get("filetype") or "").lower() in ("svg", "svgz"):
        return None
    if to_int(d.get("filesize")) > MAX_IMAGE_BYTES:
        return None
    lic = (d.get("license") or "").lower()
    label = OPENVERSE_LICENSES.get(lic, ("CC " + lic.upper()) if lic else "")
    ver = d.get("license_version") or ""
    if ver and lic not in ("cc0", "pdm"):
        label += " " + ver
    site = d.get("source") or d.get("provider") or site_name(d.get("foreign_landing_url") or "")
    return new_result(image, d.get("title"), d.get("foreign_landing_url") or "",
                      site.replace("_", " "), d.get("width"), d.get("height"),
                      license=label, creator=d.get("creator") or "",
                      attribution=d.get("attribution") or "")


def ddg_filter(bg, size):
    """DuckDuckGo's f= value: time,size,color,type,layout,license"""
    s = "size:%s" % size.capitalize() if size else ""
    t = "type:transparent" if bg == "transparent" else ""     # "solid" is checked per picture
    return ",%s,,%s,," % (s, t)


# --------------------------------------------------------------------------
# Media Pool + timeline
# --------------------------------------------------------------------------

def get_or_make_bin(mp, parent, name):
    for f in parent.GetSubFolderList() or []:
        if f.GetName() == name:
            return f
    return mp.AddSubFolder(parent, name)


def import_clip(mp, path, category, use_bin):
    real = os.path.realpath(path)
    target = mp.GetCurrentFolder() or mp.GetRootFolder()
    if use_bin:
        root = mp.GetRootFolder()
        pic_bin = get_or_make_bin(mp, root, MEDIA_POOL_BIN) or root
        target = (get_or_make_bin(mp, pic_bin, category) if category else pic_bin) or pic_bin
    for clip in target.GetClipList() or []:
        try:
            if os.path.realpath(clip.GetClipProperty("File Path") or "") == real:
                return clip, target
        except Exception:
            pass
    previous = mp.GetCurrentFolder()
    mp.SetCurrentFolder(target)
    items = mp.ImportMedia([path]) or []
    if previous:
        mp.SetCurrentFolder(previous)
    return (items[0] if items else None), target


def track_has_clip(tl, kind, idx, start, end):
    for it in tl.GetItemListInTrack(kind, idx) or []:
        try:
            if it.GetStart() < end and it.GetEnd() > start:
                return True
        except Exception:
            pass
    return False


def find_track_on_top(tl, start, end):
    """The first video track above every clip between start and end, so the picture is never
    hidden under existing footage. Locked or switched-off tracks are skipped; a new track is
    added when there is no room."""
    count = tl.GetTrackCount("video") or 0
    top = 0
    for i in range(1, count + 1):
        if track_has_clip(tl, "video", i, start, end):
            top = i
    for i in range(top + 1, count + 1):
        try:
            if tl.GetIsTrackLocked("video", i):
                continue
        except Exception:
            pass
        try:
            if tl.GetIsTrackEnabled("video", i) is False:
                continue
        except Exception:
            pass
        return i
    return tl.GetTrackCount("video") if tl.AddTrack("video") else None


def place_on_timeline(project, mp, item, seconds):
    tl = project.GetCurrentTimeline()
    if not tl:
        names = set()
        for i in range(1, (project.GetTimelineCount() or 0) + 1):
            t = project.GetTimelineByIndex(i)
            if t:
                names.add(t.GetName())
        name, n = "Pictures Timeline", 2
        while name in names:
            name, n = "Pictures Timeline %d" % n, n + 1
        tl = mp.CreateEmptyTimeline(name)
        if not tl:
            return None, "couldn't create a timeline"
        project.SetCurrentTimeline(tl)
    try:
        fps = float(str(tl.GetSetting("timelineFrameRate")).split()[0])
    except Exception:
        fps = 24.0
    cur_tc = tl.GetCurrentTimecode() or ""
    drop = (";" in cur_tc) or \
        str(tl.GetSetting("timelineDropFrameTimecode")).strip().lower() in ("1", "true")
    rec = tc_to_frames(cur_tc or "00:00:00:00", fps, drop)
    if rec < tl.GetStartFrame():
        rec, cur_tc = tl.GetStartFrame(), ""
    frames = max(1, int(round(seconds * fps)))
    v_idx = find_track_on_top(tl, rec, rec + frames)
    if not v_idx:
        return None, "couldn't find or add a free video track"
    clip = {"mediaPoolItem": item, "mediaType": 1, "trackIndex": v_idx, "recordFrame": rec}
    placed = mp.AppendToTimeline([dict(clip, startFrame=0, endFrame=frames - 1)]) or []
    if not placed:
        placed = mp.AppendToTimeline([clip]) or []   # Resolve's standard still length instead
    if cur_tc:
        try:
            tl.SetCurrentTimecode(cur_tc)   # Resolve moves the playhead; put it back
        except Exception:
            pass
    if not placed:
        return None, "Resolve refused to place the picture on the timeline"
    note = ""
    try:
        got = int(placed[0].GetDuration() or 0)
        if got and abs(got - frames) > 1:
            note = " (Resolve made it %s long)" % fmt_seconds(got / fps)
    except Exception:
        pass
    return placed, "V%d at %s%s" % (v_idx, cur_tc or tl.GetStartTimecode(), note)


def mark_alpha(item):
    """Makes sure Resolve treats a transparent picture as transparent. PNG alpha is straight."""
    for key in ("Alpha mode", "Alpha Mode"):
        try:
            cur = item.GetClipProperty(key)
        except Exception:
            cur = None
        if cur:
            if str(cur).strip().lower() == "none":
                try:
                    item.SetClipProperty(key, "Straight")
                except Exception:
                    pass
            return


# --------------------------------------------------------------------------
# Child processes
# --------------------------------------------------------------------------

class Proc(object):
    """A child process whose output is read without blocking, polled by the UI timer."""

    def __init__(self, cmd, kind, on_done, on_line=None):
        self.kind, self.on_done, self.on_line = kind, on_done, on_line
        self.lines, self.buf = [], b""
        self.p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  stdin=subprocess.DEVNULL, env=tool_env(), cwd=CACHE_DIR)
        os.set_blocking(self.p.stdout.fileno(), False)

    def pump(self):
        """Reads what is available. Returns True once the process has finished."""
        eof = False
        while True:
            try:
                chunk = os.read(self.p.stdout.fileno(), 65536)
            except BlockingIOError:
                break
            except (OSError, ValueError):
                eof = True
                break
            if not chunk:
                eof = True
                break
            self.buf += chunk
        parts = re.split(rb"[\r\n]", self.buf)
        self.buf = parts.pop()
        for part in parts:
            self._line(part)
        if eof and self.p.poll() is not None:
            if self.buf.strip():
                self._line(self.buf)
            self.buf = b""
            try:
                self.p.stdout.close()
            except Exception:
                pass
            return True
        return False

    def _line(self, raw):
        line = raw.decode("utf-8", "replace").strip()
        if not line:
            return
        self.lines.append(line)
        del self.lines[:-400]
        if self.on_line:
            self.on_line(line)

    def kill(self):
        try:
            self.p.kill()
            self.p.wait(timeout=2)
        except Exception:
            pass
        try:
            self.p.stdout.close()
        except Exception:
            pass


# --------------------------------------------------------------------------
# The window
# --------------------------------------------------------------------------

BTN_CSS = ("QPushButton { background-color: #2f6fd0; color: white; font-size: 14px; "
           "font-weight: bold; border: none; border-radius: 6px; padding: 6px; }"
           "QPushButton:hover { background-color: #3b7ce3; }"
           "QPushButton:disabled { background-color: #3a3a3a; color: #8a8a8a; }")
SMALL_BTN_CSS = ("QPushButton { padding: 3px 10px; border-radius: 4px; }"
                 "QPushButton:disabled { color: #666; }")
TILE_CSS = ("QPushButton { background-color: #1b1b1b; border: 2px solid #2b2b2b; "
            "border-radius: 6px; padding: 1px; }"
            "QPushButton:hover { border-color: #5a5a5a; }"
            "QPushButton:disabled { border-color: #232323; }")
TILE_SEL_CSS = ("QPushButton { background-color: #1b1b1b; border: 2px solid #2f6fd0; "
                "border-radius: 6px; padding: 1px; }")
CAPTION_CSS = "QLabel { color: #8c8c8c; font-size: 11px; }"
THUMB_CSS = "QLabel { background-color: #1b1b1b; color: #6f6f6f; border-radius: 6px; }"
STATUS_COLORS = {"ok": "#62c27b", "error": "#e5756f", "muted": "#9a9a9a", "info": "#d0d0d0"}
GREEN = "#62c27b"


class PictureFetch(object):

    def __init__(self):
        self.resolve = get_resolve()
        self.fusion = self.resolve.Fusion()
        self.ui = self.fusion.UIManager
        self.disp = get_bmd().UIDispatcher(self.ui)
        self.settings = load_settings()
        self.procs = []
        self.gen = 0                  # bumped by every new search; stale answers are ignored
        self.results = []             # every result of the current search, in search order
        self.by_key = {}
        self.visible = []             # keys of checked pictures that pass the filter (append-only)
        self.page = 0
        self.sel_key = None
        self.query = ""
        self.search_sig = None        # (words, source, background, size) of the shown search
        self.source = "web"
        self.bg = "any"
        self.size = ""
        self.direct = False           # showing a pasted picture link, not a search
        self.searching = False        # waiting for the first answer of a search
        self.loading_more = False     # waiting for the next page of answers
        self.source_done = True       # the search engine has nothing more to give
        self.empty_loads = 0
        self.ddg_vqd = ""
        self.ddg_next = None
        self.ov_next = None
        self.busy = False             # a download is being finished
        self.pending_download = None
        self.auto_name = ""
        self.last_query = ""
        self.last_enter = ("", 0.0)
        self.last_click = (-1, 0.0)
        self.empty_reported = False
        self.dirty = True
        self._ui_cache = {}
        if not self.settings.get("pictures_folder"):
            self.settings["pictures_folder"] = self.guess_pictures_folder()

    # ---- setup -----------------------------------------------------------------
    @staticmethod
    def guess_pictures_folder():
        """Next to your FetchFX SFX folder if you use it (e.g. editing/SFX -> editing/Pictures),
        otherwise ~/Pictures/PictureFetch."""
        plain = {HOME, os.path.join(HOME, "Desktop"), os.path.join(HOME, "Movies"),
                 os.path.join(HOME, "Music"), os.path.join(HOME, "Documents"),
                 os.path.join(HOME, "Pictures")}
        try:
            with open(FETCHFX_SETTINGS_PATH, "r", encoding="utf-8") as f:
                sfx = (json.load(f) or {}).get("sfx_folder") or ""
        except Exception:
            sfx = ""
        parent = os.path.dirname(sfx.rstrip("/")) if sfx else ""
        if parent and os.path.isdir(parent) and parent not in plain:
            return os.path.join(parent, "Pictures")
        editing = os.path.join(HOME, "Desktop", "editing")
        if os.path.isdir(editing):
            return os.path.join(editing, "Pictures")
        return os.path.join(HOME, "Pictures", "PictureFetch")

    def build(self):
        ui = self.ui
        lbl = [58, 0]
        muted = "QLabel { color: #8c8c8c; }"
        grid_rows = []
        for row in range(ROWS):
            cells = []
            for col in range(COLS):
                i = row * COLS + col
                cells.append(ui.VGroup({"Weight": 0, "Spacing": 2}, [
                    ui.Button({"ID": "Tile%d" % i, "Text": "", "Weight": 0,
                               "Icon": ui.Icon({"File": EMPTY_TILE}),
                               "IconSize": [TILE_W, TILE_H],
                               "MinimumSize": [TILE_W + 8, TILE_H + 8],
                               "MaximumSize": [TILE_W + 8, TILE_H + 8],
                               "StyleSheet": TILE_CSS, "Enabled": False}),
                    ui.Label({"ID": "Cap%d" % i, "Text": "", "Weight": 0, "StyleSheet": CAPTION_CSS,
                              "Alignment": {"AlignHCenter": True, "AlignTop": True},
                              "MinimumSize": [TILE_W + 8, 16], "MaximumSize": [TILE_W + 8, 16]}),
                ]))
            grid_rows.append(ui.HGroup({"Weight": 0, "Spacing": 8}, cells))

        self.win = self.disp.AddWindow(
            {"ID": WIN_ID, "WindowTitle": "PictureFetch  —  Pictures → Timeline",
             "Geometry": [260, 60, 680, 800]},
            ui.VGroup({"Spacing": 8}, [
                ui.HGroup({"Weight": 0}, [
                    ui.LineEdit({"ID": "Query", "Weight": 1,
                                 "Events": {"TextChanged": True, "ReturnPressed": True,
                                            "EditingFinished": True},
                                 "PlaceholderText": "Search pictures (e.g. “fire png”) and press Enter, or paste a picture link",
                                 "StyleSheet": "QLineEdit { padding: 6px; font-size: 13px; }"}),
                    ui.Button({"ID": "Search", "Text": "Search", "Weight": 0, "MinimumSize": [80, 30]}),
                    ui.Button({"ID": "Paste", "Text": "Paste", "Weight": 0, "MinimumSize": [64, 30]}),
                ]),
                ui.HGroup({"Weight": 0}, [
                    ui.ComboBox({"ID": "Source", "Weight": 3,
                                 "ToolTip": "Web: pictures from all over the internet (check the rights).\n"
                                            "Openverse: openly licensed pictures you're allowed to use."}),
                    ui.ComboBox({"ID": "Background", "Weight": 3,
                                 "ToolTip": "Transparent only: pictures with a see-through background "
                                            "(checked on the real file, not just the name)."}),
                    ui.ComboBox({"ID": "Size", "Weight": 2}),
                ]),
                ui.VGroup({"Weight": 1, "Spacing": 4}, grid_rows),
                ui.HGroup({"Weight": 0}, [
                    ui.Button({"ID": "Prev", "Text": "◀  Previous", "Weight": 0,
                               "StyleSheet": SMALL_BTN_CSS}),
                    ui.Label({"ID": "PageInfo", "Text": "", "Weight": 1, "StyleSheet": muted,
                              "Alignment": {"AlignHCenter": True, "AlignVCenter": True}}),
                    ui.Button({"ID": "Next", "Text": "Next  ▶", "Weight": 0,
                               "StyleSheet": SMALL_BTN_CSS}),
                ]),
                ui.HGroup({"Weight": 0, "Spacing": 14}, [
                    ui.Label({"ID": "Preview", "Weight": 0, "StyleSheet": THUMB_CSS,
                              "Alignment": {"AlignHCenter": True, "AlignVCenter": True},
                              "MinimumSize": [PREVIEW_W, PREVIEW_H],
                              "MaximumSize": [PREVIEW_W, PREVIEW_H]}),
                    ui.VGroup({"Weight": 1, "Spacing": 5}, [
                        ui.Label({"ID": "Title", "Weight": 0, "WordWrap": True,
                                  "Alignment": {"AlignLeft": True, "AlignTop": True},
                                  "StyleSheet": "QLabel { font-size: 14px; font-weight: bold; }"}),
                        ui.Label({"ID": "Meta", "Weight": 0, "WordWrap": True,
                                  "Alignment": {"AlignLeft": True, "AlignTop": True},
                                  "StyleSheet": muted}),
                        ui.Label({"Text": "", "Weight": 1}),
                        ui.HGroup({"Weight": 0}, [
                            ui.Label({"Text": "Name", "Weight": 0, "MinimumSize": lbl}),
                            ui.LineEdit({"ID": "Name", "Weight": 1,
                                         "PlaceholderText": "Fills in from the picture's title"}),
                        ]),
                        ui.HGroup({"Weight": 0}, [
                            ui.Label({"Text": "Save to", "Weight": 0, "MinimumSize": lbl}),
                            ui.ComboBox({"ID": "Category", "Weight": 1, "Editable": True,
                                         "ToolTip": "A folder inside your Pictures folder. "
                                                    "Type a new name to create one."}),
                            ui.Label({"Text": "  for", "Weight": 0}),
                            ui.LineEdit({"ID": "Length", "Weight": 0, "MinimumSize": [46, 0],
                                         "MaximumSize": [56, 100],
                                         "ToolTip": "How long the picture stays on the timeline, in seconds"}),
                            ui.Label({"Text": "sec", "Weight": 0}),
                        ]),
                        ui.HGroup({"Weight": 0}, [
                            ui.CheckBox({"ID": "OptTimeline", "Text": "Place at playhead"}),
                            ui.CheckBox({"ID": "OptBin", "Text": "Add to Media Pool"}),
                            ui.Label({"Text": "", "Weight": 1}),
                            ui.Button({"ID": "OpenPage", "Text": "Source page ↗", "Weight": 0,
                                       "StyleSheet": SMALL_BTN_CSS,
                                       "ToolTip": "Open the page this picture comes from (to check who owns it)"}),
                        ]),
                    ]),
                ]),
                ui.Button({"ID": "Download", "Text": "Download", "Weight": 0,
                           "MinimumSize": [0, 42], "StyleSheet": BTN_CSS}),
                ui.Label({"ID": "Status", "Text": "", "Weight": 0, "WordWrap": True,
                          "Alignment": {"AlignHCenter": True, "AlignVCenter": True}}),
                ui.HGroup({"Weight": 0}, [
                    ui.Label({"ID": "FolderLabel", "Weight": 1,
                              "StyleSheet": "QLabel { color: #7a7a7a; font-size: 11px; }"}),
                    ui.Button({"ID": "ChangeFolder", "Text": "Change…", "Weight": 0, "Flat": True,
                               "StyleSheet": "QPushButton { color: #8c8c8c; font-size: 11px; border: none; }"}),
                ]),
            ]))
        self.timer = ui.Timer({"ID": TIMER_ID, "Interval": 120, "SingleShot": False})

        w = self.win
        getattr(w.On, WIN_ID).Close = self.on_close
        w.On.Query.TextChanged = self.on_query_changed
        w.On.Query.ReturnPressed = self.on_query_enter
        w.On.Query.EditingFinished = self.on_query_editing_finished
        w.On.Search.Clicked = self.on_search
        w.On.Paste.Clicked = self.on_paste
        for i in range(TILES):
            getattr(w.On, "Tile%d" % i).Clicked = self.tile_handler(i)
        w.On.Prev.Clicked = self.on_prev
        w.On.Next.Clicked = self.on_next
        w.On.Source.CurrentIndexChanged = self.on_filters_changed
        w.On.Background.CurrentIndexChanged = self.on_filters_changed
        w.On.Size.CurrentIndexChanged = self.on_filters_changed
        w.On.OptTimeline.Clicked = self.on_options_changed
        w.On.OpenPage.Clicked = self.on_open_page
        w.On.Download.Clicked = self.on_download
        w.On.ChangeFolder.Clicked = self.on_change_folder
        self.disp.On.Timeout = self.on_timer

        for combo, choices, key, default in (("Source", SOURCES, "source", "web"),
                                             ("Background", BACKGROUNDS, "background", "any"),
                                             ("Size", SIZES, "size", "")):
            box = self.item(combo)
            for _, label in choices:
                box.AddItem(label)
            keys = [c[0] for c in choices]
            val = self.settings.get(key, default)
            box.CurrentIndex = keys.index(val) if val in keys else 0
        try:
            length = float(self.settings.get("length", DEFAULT_LENGTH))
        except Exception:
            length = DEFAULT_LENGTH
        self.item("Length").Text = "%g" % length
        self.item("OptTimeline").Checked = self.settings.get("opt_timeline", True)
        self.item("OptBin").Checked = self.settings.get("opt_bin", True)
        self.refresh_folder_ui(self.settings.get("category"))
        self.on_options_changed(None)
        self.reset_preview()
        self.render()
        self.timer.Start()

        if not find_tool("ffmpeg") or not find_tool("ffprobe"):
            self.status("ffmpeg is needed. In Terminal run:  brew install ffmpeg", "error")
        else:
            self.status("Search for a picture, or paste a picture link.", "muted")
        clip = self.clipboard()
        if self.extract_url(clip) and IMAGE_URL_RE.search(urlparse(self.extract_url(clip)).path or ""):
            self.item("Query").Text = clip
            self.on_search(None)

    def item(self, ident):
        return self.win.Find(ident)

    def run(self):
        existing = self.ui.FindWindow(WIN_ID)
        if existing:
            existing.Show()
            existing.Raise()
            return
        self.prepare_cache()
        self.build()
        self.win.Show()
        self.disp.RunLoop()
        self.win.Hide()

    # ---- small helpers -----------------------------------------------------------
    def status(self, text, kind="info"):
        if not text:
            self.item("Status").Text = ""
            return
        self.item("Status").Text = '<span style="color:%s">%s</span>' % (
            STATUS_COLORS.get(kind, STATUS_COLORS["info"]), html.escape(text))

    def set_prop(self, ident, prop, value):
        """Sets a widget property only when it changes (this runs on every timer tick)."""
        key = (ident, prop)
        if self._ui_cache.get(key) != value:
            self._ui_cache[key] = value
            setattr(self.item(ident), prop, value)

    def set_icon(self, ident, path):
        key = (ident, "Icon")
        if self._ui_cache.get(key) != path:
            self._ui_cache[key] = path
            self.item(ident).Icon = self.ui.Icon({"File": path})

    def download_label(self):
        return ("⬇  Download & place on timeline" if self.item("OptTimeline").Checked
                else "⬇  Download")

    def combo_value(self, ident, choices):
        idx = int(self.item(ident).CurrentIndex or 0)
        return choices[max(0, min(idx, len(choices) - 1))][0]

    def categories(self):
        folder = self.settings["pictures_folder"]
        try:
            subs = [d for d in os.listdir(folder)
                    if not d.startswith((".", "_")) and os.path.isdir(os.path.join(folder, d))]
        except Exception:
            subs = []
        return sorted(subs, key=lambda s: s.lower())

    def refresh_folder_ui(self, keep=None):
        self.item("FolderLabel").Text = "Pictures folder:  " + pretty_path(self.settings["pictures_folder"])
        combo = self.item("Category")
        combo.Clear()
        cats = [ROOT_CATEGORY] + self.categories()
        for c in cats:
            combo.AddItem(c)
        if keep and keep in cats:
            combo.CurrentIndex = cats.index(keep)
        elif keep:
            combo.CurrentText = keep

    def selected_category(self):
        txt = (self.item("Category").CurrentText or "").strip()
        if not txt or txt == ROOT_CATEGORY:
            return ""
        return sanitize_name(txt)

    def remember(self):
        self.settings["source"] = self.combo_value("Source", SOURCES)
        self.settings["background"] = self.combo_value("Background", BACKGROUNDS)
        self.settings["size"] = self.combo_value("Size", SIZES)
        self.settings["category"] = self.selected_category() or ROOT_CATEGORY
        length = parse_length(self.item("Length").Text)
        if length:
            self.settings["length"] = length
        self.settings["opt_timeline"] = bool(self.item("OptTimeline").Checked)
        self.settings["opt_bin"] = bool(self.item("OptBin").Checked)
        save_settings(self.settings)

    @staticmethod
    def clipboard():
        rc, out = run_quick(["/usr/bin/pbpaste"], timeout=5)
        return (out or "").strip() if rc == 0 else ""

    @staticmethod
    def extract_url(text):
        m = re.search(r"https?://[^\s<>\"']+", (text or "").strip())
        return m.group(0) if m else ""

    @staticmethod
    def prepare_cache():
        """Removes temp files left over from an earlier session and makes the grid placeholders."""
        for d in (IMG_DIR, TILE_DIR, SEARCH_DIR):
            shutil.rmtree(d, ignore_errors=True)
            os.makedirs(d, exist_ok=True)
        for p in glob.glob(os.path.join(CACHE_DIR, "convert-*")):
            remove_quietly(p)
        try:
            if not os.path.isfile(EMPTY_TILE):
                write_png(EMPTY_TILE, TILE_W * 2, TILE_H * 2, (27, 27, 27))
            if not os.path.isfile(LOADING_TILE):
                write_png(LOADING_TILE, TILE_W * 2, TILE_H * 2, (40, 40, 40))
        except Exception:
            pass

    # ---- processes ---------------------------------------------------------------
    def start(self, cmd, kind, on_done, on_line=None):
        try:
            os.makedirs(CACHE_DIR, exist_ok=True)
            proc = Proc(cmd, kind, on_done, on_line)
        except Exception as e:
            self.status("Couldn't start %s: %s" % (os.path.basename(cmd[0]), e), "error")
            return None
        proc.gen = self.gen
        self.procs.append(proc)
        return proc

    def cancel(self, *kinds):
        for proc in [p for p in self.procs if p.kind in kinds]:
            proc.kill()
            self.procs.remove(proc)

    def running(self, kind):
        return sum(1 for p in self.procs if p.kind == kind)

    def on_timer(self, ev):
        if ev.get("who") not in (None, TIMER_ID):
            return
        for proc in list(self.procs):
            if not proc.pump():
                continue
            if proc in self.procs:
                self.procs.remove(proc)
            try:
                proc.on_done(proc.p.returncode, proc)
            except Exception as e:
                if proc.kind in ("search", "more"):
                    self.searching = self.loading_more = False
                    self.item("Search").Enabled = True
                    self.item("Search").Text = "Search"
                if proc.kind == "convert":
                    self.end_busy()
                self.status("Something went wrong: %s" % e, "error")
        self.schedule()
        if self.dirty:
            self.dirty = False
            self.render()

    # ---- search --------------------------------------------------------------------
    def on_query_changed(self, ev):
        text = (self.item("Query").Text or "").strip()
        if text and text != self.last_query and not self.searching:
            if self.extract_url(text):
                self.status("Press Enter to load that link.", "muted")
            else:
                self.status("Press Enter to search for “%s”." % text, "muted")

    def on_query_enter(self, ev):
        text = (self.item("Query").Text or "").strip()
        last_text, last_time = self.last_enter
        if text == last_text and time.time() - last_time < 1.0:
            return      # the same Enter, reported twice
        self.last_enter = (text, time.time())
        self.on_search(ev)

    def on_query_editing_finished(self, ev):
        text = (self.item("Query").Text or "").strip()
        if text and text != self.last_query:
            self.on_query_enter(ev)

    def on_paste(self, ev):
        clip = self.clipboard()
        if not clip:
            return
        self.item("Query").Text = clip
        self.on_search(None)

    def on_filters_changed(self, ev):
        self.remember()
        if not self.query or self.direct:
            return
        sig = (self.query, self.combo_value("Source", SOURCES),
               self.combo_value("Background", BACKGROUNDS), self.combo_value("Size", SIZES))
        if sig != self.search_sig:
            self.new_search(self.query)

    def on_search(self, ev):
        text = (self.item("Query").Text or "").strip()
        self.last_query = text
        if not text:
            self.status("Type something to search for, or paste a picture link.", "muted")
            return
        if not find_tool("ffmpeg") or not find_tool("ffprobe"):
            self.status("ffmpeg is needed. In Terminal run:  brew install ffmpeg", "error")
            return
        url = self.extract_url(text)
        if url:
            self.load_direct(url)
        else:
            self.new_search(text)

    def reset_results(self):
        """Forgets the current search: stops its downloads and deletes its temp files."""
        self.gen += 1
        self.cancel("search", "more", "fetch")
        keep = set()
        for p in self.procs:                       # a download being finished keeps its file
            job = getattr(p, "job", None)
            if job:
                keep.add(job.get("src"))
        for r in self.results:
            for k in ("full", "tile", "preview"):
                if r.get(k) and r[k] not in keep:
                    remove_quietly(r[k])
        for p in glob.glob(os.path.join(SEARCH_DIR, "*")):
            remove_quietly(p)
        self.results, self.by_key, self.visible = [], {}, []
        self.page, self.sel_key = 0, None
        self.searching = self.loading_more = False
        self.source_done, self.empty_loads, self.empty_reported = True, 0, False
        self.ddg_vqd, self.ddg_next, self.ov_next = "", None, None
        self.pending_download = None
        self.direct = False
        self.reset_preview()
        self.dirty = True

    def new_search(self, text):
        self.reset_results()
        self.query = text
        self.source = self.combo_value("Source", SOURCES)
        self.bg = self.combo_value("Background", BACKGROUNDS)
        self.size = self.combo_value("Size", SIZES)
        self.search_sig = (text, self.source, self.bg, self.size)
        self.remember()
        self.searching = True
        self.source_done = False
        self.item("Search").Enabled = False
        self.item("Search").Text = "Searching…"
        where = "the web" if self.source == "web" else "Openverse"
        self.status("Searching %s for “%s”…" % (where, text), "muted")
        if self.source == "web":
            self.ddg_token()
        else:
            self.openverse_page(1)

    def end_searching(self):
        self.searching = False
        self.item("Search").Enabled = True
        self.item("Search").Text = "Search"

    def search_failed(self, message):
        if self.searching:
            self.end_searching()
            self.source_done = True
            self.empty_reported = True
            self.status(message, "error")
        else:                                      # a later page failed: keep what we have
            self.loading_more = False
            self.source_done = True
        self.dirty = True

    # DuckDuckGo: first a token for the words, then the picture results (100 at a time).
    def ddg_token(self, retry=0):
        out = os.path.join(SEARCH_DIR, "ddg-%d-token.html" % self.gen)
        url = DDG_URL + "?" + urlencode({"q": self.query, "iax": "images", "ia": "images"})
        cmd = curl_cmd(url, out, BROWSER_UA, timeout=15,
                       headers=["Accept: text/html,application/xhtml+xml,*/*;q=0.8",
                                "Accept-Language: en-US,en;q=0.9"])
        proc = self.start(cmd, "search", self.after_ddg_token)
        if proc:
            proc.out, proc.retry = out, retry
        else:
            self.search_failed("Couldn't start curl.")

    def after_ddg_token(self, rc, proc):
        if proc.gen != self.gen:
            return
        code = http_status(proc.lines)
        m = VQD_RE.search(read_text(proc.out))
        if not m:
            if rc != 0 or code == 0:
                self.search_failed("Couldn't reach DuckDuckGo. Check your internet connection.")
            else:
                self.search_failed("DuckDuckGo didn't answer the search (it sometimes refuses "
                                   "automatic searches for a few minutes). Try again shortly, or "
                                   "switch the source to Openverse.")
            return
        self.ddg_vqd = m.group(1)
        self.ddg_page(None, proc.retry)

    def ddg_page(self, offset, retry=0):
        params = [("l", "us-en"), ("o", "json"), ("q", self.query), ("vqd", self.ddg_vqd),
                  ("f", ddg_filter(self.bg, self.size)), ("p", "1")]
        if offset:
            params.append(("s", str(offset)))
        out = os.path.join(SEARCH_DIR, "ddg-%d-%s.json" % (self.gen, offset or 0))
        cmd = curl_cmd(DDG_IMAGES_URL + "?" + urlencode(params), out, BROWSER_UA, timeout=15,
                       headers=["Referer: https://duckduckgo.com/",
                                "Accept: application/json, text/javascript, */*; q=0.01",
                                "Accept-Language: en-US,en;q=0.9",
                                "Sec-Fetch-Dest: empty", "Sec-Fetch-Mode: cors",
                                "Sec-Fetch-Site: same-origin"])
        proc = self.start(cmd, "more" if offset else "search", self.after_ddg_page)
        if proc:
            proc.out, proc.retry, proc.offset = out, retry, offset
        else:
            self.search_failed("Couldn't start curl.")

    def after_ddg_page(self, rc, proc):
        if proc.gen != self.gen:
            return
        data = read_json(proc.out)
        if not isinstance(data, dict) or "results" not in data:
            if not proc.offset and proc.retry == 0:
                self.ddg_token(retry=1)            # tokens expire: get a fresh one, once
                return
            if rc != 0 or http_status(proc.lines) == 0:
                self.search_failed("Couldn't reach DuckDuckGo. Check your internet connection.")
            else:
                self.search_failed("DuckDuckGo refused the search for now (it does that to "
                                   "automatic searches now and then). Try again in a minute, or "
                                   "switch the source to Openverse.")
            return
        nxt = data.get("next") or ""
        s = parse_qs(urlparse(nxt).query).get("s", [""])[0] if nxt else ""
        self.ddg_next = int(s) if s.isdigit() else None
        found = [ddg_result(d) for d in data.get("results") or [] if isinstance(d, dict)]
        self.got_results(found, self.ddg_next is not None)

    # Openverse: an official API, 20 results per page without an account.
    def openverse_page(self, page):
        params = {"q": self.query, "page": page, "page_size": OPENVERSE_PAGE_SIZE, "mature": "false"}
        if self.bg == "transparent":
            params["extension"] = "png"
        if self.size:
            params["size"] = self.size
        out = os.path.join(SEARCH_DIR, "ov-%d-%d.json" % (self.gen, page))
        cmd = curl_cmd(OPENVERSE_URL + "?" + urlencode(params), out, API_UA, timeout=20,
                       headers=["Accept: application/json"])
        proc = self.start(cmd, "more" if page > 1 else "search", self.after_openverse)
        if proc:
            proc.out, proc.page = out, page
        else:
            self.search_failed("Couldn't start curl.")

    def after_openverse(self, rc, proc):
        if proc.gen != self.gen:
            return
        code = http_status(proc.lines)
        data = read_json(proc.out)
        if code == 429:
            self.search_failed("Openverse's free search limit is used up for now. Wait a few "
                               "minutes, or switch the source to Web.")
            return
        if not isinstance(data, dict) or "results" not in data:
            if proc.page > 1 and code in (400, 401, 403):
                self.loading_more, self.source_done = False, True    # no deeper pages without an account
                self.dirty = True
                return
            if rc != 0 or code == 0:
                self.search_failed("Couldn't reach Openverse. Check your internet connection.")
            else:
                detail = (data or {}).get("detail") if isinstance(data, dict) else ""
                self.search_failed("Openverse search failed%s." % ((": %s" % detail) if detail
                                                                  else " (HTTP %d)" % code))
            return
        pages = to_int(data.get("page_count"))
        self.ov_next = proc.page + 1 if proc.page < pages else None
        found = [openverse_result(d) for d in data.get("results") or [] if isinstance(d, dict)]
        self.got_results(found, self.ov_next is not None)

    def got_results(self, found, has_more):
        added = 0
        for r in found:
            if not r or r["key"] in self.by_key or len(self.results) >= MAX_RESULTS:
                continue
            self.results.append(r)
            self.by_key[r["key"]] = r
            added += 1
        first = self.searching
        if first:
            self.end_searching()
        self.loading_more = False
        self.empty_loads = 0 if added else self.empty_loads + 1
        self.source_done = (not has_more or len(self.results) >= MAX_RESULTS or self.empty_loads >= 3)
        if first or (not self.results and self.source_done):
            if self.results:
                self.status("Click a picture to preview it. Double-click to download it straight "
                            "onto the timeline.", "muted")
            elif self.source_done:
                self.status("No pictures found for “%s”." % self.query, "error")
                self.empty_reported = True
        self.dirty = True

    def load_more(self):
        if self.source_done or self.searching or self.loading_more:
            return
        if self.source == "web" and self.ddg_next is not None and self.ddg_vqd:
            self.loading_more = True
            self.ddg_page(self.ddg_next)
        elif self.source == "openverse" and self.ov_next:
            self.loading_more = True
            self.openverse_page(self.ov_next)
        else:
            self.source_done = True
        self.dirty = True

    # A pasted link to one picture.
    def load_direct(self, url):
        self.reset_results()
        self.direct = True
        self.query = url
        self.search_sig = None
        r = new_result(url, name_from_url(url), "", site_name(url))
        self.results, self.by_key = [r], {r["key"]: r}
        self.status("Loading the picture…", "muted")
        self.start_fetch(r)

    # ---- checking pictures -----------------------------------------------------------
    def passes(self, r):
        if self.direct or self.bg == "any":
            return True
        return bool(r["alpha"]) == (self.bg == "transparent")

    def wanted(self):
        """How many more checked pictures we'd like: this page and the next one."""
        return (self.page + 2) * TILES - len(self.visible)

    def schedule(self):
        """Starts downloading/checking pictures until there are enough to fill this page and
        the next one, and asks the search engine for more when the list runs dry."""
        if self.direct or self.searching or not self.query:
            return
        need = self.wanted()
        if need <= 0:
            return
        fetching = self.running("fetch")
        # In filtered modes some pictures won't pass, so look a bit further ahead.
        ahead = need if self.bg == "any" else int(math.ceil(need * 1.5))
        inflight = sum(1 for r in self.results if r["state"] == "fetching")
        budget = ahead - inflight
        new_left = False
        for r in self.results:
            if r["state"] != "new":
                continue
            if self.bg == "transparent" and url_ext(r["image"]) in (".jpg", ".jpeg"):
                r["state"] = "skipped"            # a JPEG can't be transparent
                continue
            new_left = True
            if fetching >= MAX_FETCHES or budget <= 0:
                break
            self.start_fetch(r)
            fetching += 1
            budget -= 1
        if not new_left:
            self.load_more()                      # fetch the next page of answers in advance

    def start_fetch(self, r):
        ffmpeg, ffprobe = find_tool("ffmpeg"), find_tool("ffprobe")
        if not ffmpeg or not ffprobe:
            r["state"], r["error"] = "bad", "ffmpeg is missing"
            return
        for d in (IMG_DIR, TILE_DIR):
            os.makedirs(d, exist_ok=True)
        base = os.path.join(IMG_DIR, r["key"])
        r["full"] = base + ".img"
        r["tile"] = os.path.join(TILE_DIR, r["key"] + "_t.png")
        r["preview"] = os.path.join(TILE_DIR, r["key"] + "_p.png")
        araw = base + ".alpha"
        curl = curl_cmd(r["image"], r["full"], BROWSER_UA, timeout=30, referer=r["page"],
                        max_bytes=MAX_IMAGE_BYTES,
                        headers=["Accept: image/avif,image/webp,image/png,image/*;q=0.9,*/*;q=0.5"])
        cmd = ["/bin/sh", "-c", FETCH_SCRIPT, "sh", ffmpeg, ffprobe, r["full"], araw,
               r["tile"], r["preview"], image_filter()] + curl
        proc = self.start(cmd, "fetch", self.after_fetch)
        if not proc:
            r["state"] = "bad"
            return
        proc.key, proc.araw = r["key"], araw
        r["state"] = "fetching"
        self.dirty = True

    def after_fetch(self, rc, proc):
        r = self.by_key.get(proc.key) if proc.gen == self.gen else None
        if r is None:
            remove_quietly(proc.araw)
            return
        info = ""
        for line in proc.lines:
            if line.startswith("PFINFO"):
                info = line[6:].strip()
        parts = info.split(",")
        codec = parts[0].strip().lower() if parts else ""
        width = to_int(parts[1]) if len(parts) > 1 else 0
        height = to_int(parts[2]) if len(parts) > 2 else 0
        ok = (rc == 0 and codec in IMAGE_CODECS and width > 0 and height > 0
              and "PFTILE" in proc.lines and os.path.isfile(r["full"])
              and os.path.isfile(r["tile"]) and os.path.isfile(r["preview"]))
        if ok:
            alpha = False
            try:
                with open(proc.araw, "rb") as f:
                    data = f.read()
                alpha = sum(1 for b in data if b < 250) >= 4
            except Exception:
                pass
            r.update(state="ok", codec=codec, width=width, height=height, alpha=alpha)
        else:
            code = http_status(proc.lines)
            if code and not 200 <= code < 300:
                r["error"] = "the site refused to share it (HTTP %d)" % code
            elif any(l.startswith("PFFAIL curl") for l in proc.lines):
                r["error"] = "couldn't download it"
            else:
                r["error"] = "it isn't a picture"
            r["state"] = "bad"
            remove_quietly(r["full"], r["tile"], r["preview"])
        remove_quietly(proc.araw)
        if r["state"] == "ok" and self.passes(r) and r["key"] not in self.visible:
            self.visible.append(r["key"])
            if self.sel_key is None:
                self.select(r["key"])
        if self.direct:
            if r["state"] == "ok":
                self.status("Check the name, then hit Download.", "muted")
            else:
                self.status("Couldn't use that link: %s. In your browser, right-click the "
                            "picture → Copy Image Address, and paste that." % r["error"], "error")
        if self.pending_download == r["key"]:
            self.pending_download = None
            if r["state"] == "ok":
                self.on_download(None)
        self.dirty = True

    def more_coming(self):
        if self.direct:
            return any(r["state"] == "fetching" for r in self.results)
        return (self.searching or self.loading_more or self.running("fetch") > 0
                or any(r["state"] == "new" for r in self.results) or not self.source_done)

    # ---- the grid --------------------------------------------------------------------
    def caption(self, r):
        dims = "%d×%d" % (r["width"], r["height"])
        if r["alpha"]:
            return '<span style="color:%s">transparent</span> · %s' % (GREEN, dims)
        return "%s · %s" % (dims, FORMAT_NAMES.get(r["codec"], r["codec"].upper()))

    def render(self):
        start = self.page * TILES
        more = self.more_coming()
        for i in range(TILES):
            pos = start + i
            r = self.by_key.get(self.visible[pos]) if pos < len(self.visible) else None
            tid, cid = "Tile%d" % i, "Cap%d" % i
            if r:
                self.set_icon(tid, r["tile"])
                self.set_prop(cid, "Text", self.caption(r))
                self.set_prop(tid, "ToolTip", "%s\n%s" % (r["title"], r["site"]))
                self.set_prop(tid, "Enabled", True)
                self.set_prop(tid, "StyleSheet", TILE_SEL_CSS if r["key"] == self.sel_key else TILE_CSS)
            else:
                self.set_icon(tid, LOADING_TILE if more else EMPTY_TILE)
                self.set_prop(cid, "Text", "loading…" if more else "")
                self.set_prop(tid, "ToolTip", "")
                self.set_prop(tid, "Enabled", False)
                self.set_prop(tid, "StyleSheet", TILE_CSS)
        total = len(self.visible)
        pages = max(1, int(math.ceil(total / float(TILES))), self.page + 1)
        if self.direct:
            info = ""
        elif not self.query:
            info = "Results show up here"
        else:
            kind = {"transparent": "transparent ", "solid": "solid "}.get(self.bg, "")
            info = "Page %d of %d   ·   %d %spicture%s" % (
                self.page + 1, pages, total, kind, "" if total == 1 else "s")
            if more:
                info += "   ·   finding more…"
        self.set_prop("PageInfo", "Text", info)
        self.set_prop("Prev", "Enabled", self.page > 0)
        self.set_prop("Next", "Enabled", total > (self.page + 1) * TILES or
                      (more and total >= (self.page + 1) * TILES and not self.direct))
        if (self.query and not self.direct and not more and not total
                and not self.searching and not self.empty_reported):
            self.empty_reported = True
            kind = {"transparent": "transparent ", "solid": "solid "}.get(self.bg, "")
            self.status("No %spictures could be loaded for “%s”. Try other words%s."
                        % (kind, self.query, ", or set Background to Any" if kind else ""), "error")

    def tile_handler(self, i):
        def handler(ev):
            self.on_tile(i)
        return handler

    def on_tile(self, i):
        pos = self.page * TILES + i
        if pos >= len(self.visible):
            return
        key = self.visible[pos]
        last_i, last_t = self.last_click
        now = time.time()
        self.last_click = (i, now)
        if key == self.sel_key and last_i == i and now - last_t < DOUBLE_CLICK_SECONDS:
            self.last_click = (-1, 0.0)
            self.on_download(None)                 # double-click: straight onto the timeline
            return
        if key != self.sel_key:
            self.select(key)

    def on_prev(self, ev):
        if self.page > 0:
            self.page -= 1
            self.dirty = True

    def on_next(self, ev):
        total = len(self.visible)
        if total > (self.page + 1) * TILES or (self.more_coming() and total >= (self.page + 1) * TILES):
            self.page += 1
            self.dirty = True

    # ---- the selected picture (preview card) ---------------------------------------
    def reset_preview(self):
        self.auto_name = ""
        self.item("Preview").Text = "No picture selected"
        self.item("Title").Text = "Nothing selected"
        self.item("Meta").Text = "Search above or paste a picture link."
        self.item("OpenPage").Enabled = False

    def select(self, key):
        r = self.by_key.get(key)
        if not r or r["state"] != "ok":
            return
        self.sel_key = key
        self.item("Preview").Text = '<img src="%s" width="%d" height="%d">' % (
            html.escape(r["preview"], quote=True), PREVIEW_W, PREVIEW_H)
        title = r["title"] if len(r["title"]) <= 90 else r["title"][:88] + "…"
        self.item("Title").Text = html.escape(title)
        fmt = FORMAT_NAMES.get(r["codec"], r["codec"].upper())
        bg = ('<span style="color:%s">transparent background</span>' % GREEN if r["alpha"]
              else "solid background")
        bits = [html.escape(x) for x in (r["site"], "%d×%d %s" % (r["width"], r["height"], fmt)) if x]
        meta = "   •   ".join(bits + [bg])
        if r["license"]:
            lic = r["license"] + ((" · by " + r["creator"]) if r["creator"] else "")
            meta += "<br>" + html.escape(lic)
        self.item("Meta").Text = meta
        self.item("OpenPage").Enabled = bool(r["page"] or r["image"])
        self.auto_name = clean_name(r["title"]) or "picture"
        self.item("Name").Text = self.auto_name     # each picture gets its own name
        self.dirty = True

    def on_open_page(self, ev):
        r = self.by_key.get(self.sel_key) if self.sel_key else None
        url = r and (r["page"] or r["image"])
        if url:
            try:
                subprocess.Popen(["/usr/bin/open", url], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception as e:
                self.status("Couldn't open the page: %s" % e, "error")

    # ---- other events --------------------------------------------------------------
    def on_close(self, ev):
        for proc in list(self.procs):
            proc.kill()
        self.procs = []
        try:
            self.timer.Stop()
        except Exception:
            pass
        self.remember()
        for d in (IMG_DIR, TILE_DIR, SEARCH_DIR):
            shutil.rmtree(d, ignore_errors=True)
        self.disp.ExitLoop()

    def on_options_changed(self, ev):
        if not self.busy:
            self.item("Download").Text = self.download_label()

    def on_change_folder(self, ev):
        current = self.settings["pictures_folder"]
        start_at = current if os.path.isdir(current) else os.path.dirname(current)
        if not os.path.isdir(start_at):
            start_at = HOME
        script = ('POSIX path of (choose folder with prompt "Choose your Pictures folder" '
                  'default location (POSIX file "%s"))' % start_at.replace('"', '\\"'))
        rc, out = run_quick(["/usr/bin/osascript", "-e", script], timeout=600)
        chosen = (out or "").strip().splitlines()[-1] if rc == 0 and (out or "").strip() else ""
        if not chosen:
            try:
                chosen = self.fusion.RequestDir(start_at) or ""
            except Exception:
                chosen = ""
        if chosen and os.path.isdir(chosen):
            self.settings["pictures_folder"] = chosen.rstrip("/")
            self.refresh_folder_ui()
            self.remember()
            self.status("Pictures folder changed.", "muted")

    # ---- download ------------------------------------------------------------------
    def end_busy(self):
        self.busy = False
        self.item("Download").Enabled = True
        self.item("Download").Text = self.download_label()

    def on_download(self, ev):
        if self.busy:
            return
        r = self.by_key.get(self.sel_key) if self.sel_key else None
        if r is None and self.direct and self.results:
            r = self.results[0]
        if r is None:
            self.status("Click a picture first.", "error")
            return
        if r["state"] == "fetching":
            self.pending_download = r["key"]
            self.status("Still loading that picture; it'll download as soon as it's ready.", "muted")
            return
        if r["state"] != "ok":
            self.status("That picture can't be used: %s." % (r["error"] or "it didn't load"), "error")
            return
        if not os.path.isfile(r["full"]):
            r["state"] = "new"
            self.pending_download = r["key"]
            self.start_fetch(r)
            return
        length = parse_length(self.item("Length").Text)
        if length is None:
            self.status("The length should be a number of seconds, like  5  or  2.5", "error")
            return
        folder = self.settings["pictures_folder"]
        category = self.selected_category()
        dest_dir = os.path.join(folder, category) if category else folder
        try:
            os.makedirs(dest_dir, exist_ok=True)
        except Exception as e:
            self.status("Couldn't create %s: %s" % (pretty_path(dest_dir), e), "error")
            return
        name = clean_name(self.item("Name").Text) or clean_name(r["title"]) or "picture"
        self.remember()
        job = {"key": r["key"], "src": r["full"], "dest_dir": dest_dir, "name": name,
               "category": category, "length": length,
               "timeline": bool(self.item("OptTimeline").Checked),
               "bin": bool(self.item("OptBin").Checked)}
        ext = KEEP_AS_IS.get(r["codec"])
        if ext:
            final = unique_path(os.path.join(dest_dir, name + ext))
            try:
                shutil.copyfile(r["full"], final)
            except Exception as e:
                self.status("Couldn't save the picture: %s" % e, "error")
                return
            self.finish_download(r, final, job)
            return
        # WebP, GIF, AVIF, BMP...: convert to PNG so Resolve can read it.
        tmp = os.path.join(CACHE_DIR, "convert-%s.png" % r["key"])
        cmd = [find_tool("ffmpeg") or "ffmpeg", "-nostdin", "-y", "-v", "error", "-i", r["full"],
               "-frames:v", "1", "-pix_fmt", "rgba" if r["alpha"] else "rgb24", tmp]
        proc = self.start(cmd, "convert", self.after_convert)
        if not proc:
            return
        job["tmp"] = tmp
        proc.job = job
        self.busy = True
        self.item("Download").Enabled = False
        self.item("Download").Text = "Converting…"

    def after_convert(self, rc, proc):
        job = proc.job
        self.end_busy()
        r = self.by_key.get(job["key"]) or {"key": job["key"], "title": job["name"], "alpha": False,
                                            "page": "", "image": "", "attribution": ""}
        if rc != 0 or not os.path.isfile(job["tmp"]):
            remove_quietly(job["tmp"])
            self.status("Couldn't convert the picture to PNG.", "error")
            return
        final = unique_path(os.path.join(job["dest_dir"], job["name"] + ".png"))
        try:
            shutil.move(job["tmp"], final)
        except Exception as e:
            remove_quietly(job["tmp"])
            self.status("Couldn't save the picture: %s" % e, "error")
            return
        self.finish_download(r, final, job)

    def finish_download(self, r, final, job):
        self.refresh_folder_ui(job["category"] or ROOT_CATEGORY)
        done, problems = ["saved in %s" % (job["category"] or "your Pictures folder")], []
        if r.get("attribution"):
            self.add_credit(final, r)
        project = self.resolve.GetProjectManager().GetCurrentProject()
        if project is None:
            problems.append("no project is open, so it wasn't added to Resolve")
        else:
            mp = project.GetMediaPool()
            item, _ = import_clip(mp, final, job["category"], job["bin"])
            if not item:
                problems.append("Resolve couldn't import it")
            else:
                self.tag_clip(item, r)
                if job["timeline"]:
                    placed, where = place_on_timeline(project, mp, item, job["length"])
                    if placed:
                        done.append("placed on " + where)
                    else:
                        problems.append(where)
        text = "✓  %s  —  %s" % (os.path.basename(final), ",  ".join(done))
        if problems:
            self.status(text + "   (" + "; ".join(problems) + ")", "error")
        else:
            self.status(text, "ok")

    @staticmethod
    def tag_clip(item, r):
        if r.get("alpha"):
            mark_alpha(item)
        notes = []
        src = r.get("page") or r.get("image")
        if src:
            notes.append("Source: " + src)
        if r.get("attribution"):
            notes.append(r["attribution"])
        if notes:
            try:
                item.SetMetadata({"Comments": "  |  ".join(notes)[:1000]})
            except Exception:
                pass

    def add_credit(self, final, r):
        """Openverse pictures come with a credit line; keep them all in one text file."""
        path = os.path.join(self.settings["pictures_folder"], "PictureFetch credits.txt")
        line = "%s\n    %s\n    %s\n\n" % (os.path.relpath(final, self.settings["pictures_folder"]),
                                          r["attribution"], r.get("page") or r.get("image") or "")
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write(line)
        except Exception:
            pass


if not globals().get("_PICTUREFETCH_NO_RUN"):
    PictureFetch().run()
