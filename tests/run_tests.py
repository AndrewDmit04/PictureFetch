"""Offline tests for PictureFetch.py: fake Resolve + a fake web on 127.0.0.1.

Run ./make_fixtures.sh once, then:  python3 run_tests.py
"""
import os
import shutil
import sys
import tempfile
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
SRC = os.path.join(os.path.dirname(HERE), "src", "PictureFetch.py")

home = tempfile.mkdtemp(prefix="pfhome-")
os.environ["HOME"] = home
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"
for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
    os.environ.pop(k, None)

import fake_server  # noqa: E402
import fake_resolve as fr  # noqa: E402

srv = fake_server.start()
BASE = "http://127.0.0.1:%d" % srv.server_address[1]
FAILS = []


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


def load(project=None):
    project = project or fr.Project()
    ns = {"_PICTUREFETCH_NO_RUN": True, "resolve": fr.Resolve(project), "bmd": fr.Bmd(),
          "__name__": "PictureFetch"}
    code = compile(open(SRC, encoding="utf-8").read(), SRC, "exec")
    exec(code, ns)
    ns["DDG_URL"] = BASE + "/ddg/"
    ns["DDG_IMAGES_URL"] = BASE + "/ddg/i.js"
    ns["OPENVERSE_URL"] = BASE + "/ov/"
    app = ns["PictureFetch"]()
    app.prepare_cache()
    app.build()
    return ns, app, project


def tick(app, until=None, timeout=25.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.on_timer({"who": "PictureFetchTick"})
        if until and until():
            return True
        time.sleep(0.05)
    return until is None


def W(app, ident):
    return app.win.Find(ident)


def status(app):
    import html
    return html.unescape(W(app, "Status").Text or "")


def settle(app, timeout=25.0):
    """Runs the timer until nothing is downloading or searching any more."""
    return tick(app, lambda: not app.procs and not app.more_coming() or
                (not app.procs and app.wanted() <= 0), timeout)


def search(app, words, source=0, bg=0, size=0):
    W(app, "Source").CurrentIndex = source
    W(app, "Background").CurrentIndex = bg
    W(app, "Size").CurrentIndex = size
    W(app, "Query").Text = words
    app.win.fire("Query", "ReturnPressed")


def scenario(name):
    def deco(fn):
        print("\n== " + name)
        try:
            fn()
        except Exception:
            traceback.print_exc()
            FAILS.append(name + " raised")
        return fn
    return deco


@scenario("startup")
def t_startup():
    ns, app, _ = load()
    check(os.path.isfile(ns["EMPTY_TILE"]) and os.path.isfile(ns["LOADING_TILE"]), "placeholder tiles written")
    check(W(app, "Tile0").attrs.get("Icon", {}).get("icon") == ns["EMPTY_TILE"], "tile starts with empty icon")
    check([c for c in W(app, "Source").items] == [s[1] for s in ns["SOURCES"]], "source choices")
    check(W(app, "Download").Text.startswith("⬇  Download & place"), "download label")
    check(W(app, "Length").Text == "5", "default length 5")
    check(app.settings["pictures_folder"].endswith(os.path.join("Pictures", "PictureFetch")), "default folder " + app.settings["pictures_folder"])
    check(set(app.win.On._h.keys()) >= {"Query", "Search", "Tile0", "Tile11", "Next", "Download", "PictureFetchWin"}, "events wired")


@scenario("web search, any background")
def t_web_any():
    ns, app, proj = load()
    search(app, "sun")
    check(app.searching and W(app, "Search").Text.startswith("Searching"), "searching state")
    tick(app, lambda: len(app.visible) >= 12, 30)
    check(len(app.visible) >= 12, "first page filled (%d checked & visible)" % len(app.visible))
    settle(app)
    check(not any("svg" in r["image"] or r["image"].startswith("data:") for r in app.results), "svg/data urls dropped")
    bad = [r for r in app.results if r["state"] == "bad"]
    check(any("missing.png" in r["image"] for r in bad), "404 picture marked bad")
    check(any("blocked.png" in r["image"] for r in bad), "html-as-png marked bad")
    check(all(app.by_key[k]["state"] == "ok" for k in app.visible), "only good pictures visible")
    check(len(set(app.visible)) == len(app.visible), "no duplicates in grid")
    # what the user sees
    t0 = W(app, "Tile0")
    first = app.by_key[app.visible[0]]
    check(t0.attrs["Icon"]["icon"] == first["tile"] and os.path.isfile(first["tile"]), "tile icon is the thumbnail")
    check(t0.Enabled is True, "tile enabled")
    check(app.sel_key == app.visible[0] and t0.StyleSheet == ns["TILE_SEL_CSS"], "first picture auto-selected + highlighted")
    check(W(app, "Name").Text == ns["clean_name"](first["title"]), "name filled from title: %r" % W(app, "Name").Text)
    check('<img src="' in W(app, "Preview").Text, "preview shows image")
    trans = [app.by_key[k] for k in app.visible if app.by_key[k]["alpha"]]
    solid = [app.by_key[k] for k in app.visible if not app.by_key[k]["alpha"]]
    check(trans and solid, "mix of transparent (%d) and solid (%d)" % (len(trans), len(solid)))
    check(all(("trans" in r["image"] or "sticker" in r["image"] or "anim" in r["image"]) for r in trans), "transparent ones are the right files")
    fc = [r for r in app.results if "fakecheck" in r["image"]]
    check(fc and fc[0]["state"] == "ok" and fc[0]["alpha"] is False, "baked-in checkerboard JPEG counts as solid")
    print("  page info:", W(app, "PageInfo").Text, "| status:", status(app))
    check("Page 1 of" in W(app, "PageInfo").Text, "page info")
    req = [x for x in fake_server.LOG if x["path"] == "/ddg/i.js"]
    check(req and req[0]["referer"] == "https://duckduckgo.com/", "i.js sent with DDG referer")
    check(req[0]["q"].get("f") == ",,,,,", "no filter in any mode: %r" % req[0]["q"].get("f"))
    imgreq = [x for x in fake_server.LOG if x["path"].startswith("/img/")]
    check(imgreq and imgreq[0]["referer"].startswith("https://example.com/page/"), "picture fetched with its page as referer")
    check(imgreq[0]["ua"].startswith("Mozilla/5.0"), "browser user agent for pictures")
    # paging
    total = len(app.visible)
    check(W(app, "Next").Enabled is True or total <= 12, "next enabled")
    app.win.fire("Next", "Clicked")
    tick(app, lambda: len(app.visible) > 12, 20)
    app.on_timer({"who": "PictureFetchTick"})
    check(app.page == 1, "on page 2")
    check(W(app, "Tile0").attrs["Icon"]["icon"] == app.by_key[app.visible[12]]["tile"], "page 2 shows picture #13")
    check(W(app, "Prev").Enabled is True, "prev enabled on page 2")
    settle(app)
    check(any(x["q"].get("s") == "100" for x in fake_server.LOG if x["path"] == "/ddg/i.js"), "second DDG page requested")
    app.win.fire("Prev", "Clicked")
    app.on_timer({"who": "PictureFetchTick"})
    check(app.page == 0, "back on page 1")
    app.on_close({})
    check(not os.listdir(ns["IMG_DIR"]) if os.path.isdir(ns["IMG_DIR"]) else True, "cache emptied on close")
    check(getattr(app.disp, "exited", False), "loop exited")


@scenario("transparent only, then solid only (filter change re-searches)")
def t_filters():
    ns, app, proj = load()
    fake_server.LOG[:] = []
    search(app, "logo", bg=1)
    settle(app, 30)
    vis = [app.by_key[k] for k in app.visible]
    check(vis and all(r["alpha"] for r in vis), "all %d visible pictures are transparent" % len(vis))
    check(all(r["state"] == "skipped" for r in app.results if r["image"].endswith(".jpg")), "jpg results skipped without download")
    check(not any(x["path"].endswith(".jpg") for x in fake_server.LOG), "no .jpg was downloaded")
    req = [x for x in fake_server.LOG if x["path"] == "/ddg/i.js"]
    check(req[0]["q"].get("f") == ",,,type:transparent,,", "DDG transparent filter sent: %r" % req[0]["q"].get("f"))
    check(all("transparent" in (W(app, "Cap%d" % i).Text or "") for i in range(min(12, len(vis)))), "captions say transparent")
    print("  page info:", W(app, "PageInfo").Text)
    # switch to solid -> new search
    gen = app.gen
    W(app, "Background").CurrentIndex = 2
    app.win.fire("Background", "CurrentIndexChanged")
    check(app.gen == gen + 1 and app.bg == "solid", "filter change started a new search")
    settle(app, 30)
    vis = [app.by_key[k] for k in app.visible]
    check(vis and not any(r["alpha"] for r in vis), "all %d visible pictures are solid" % len(vis))
    req = [x for x in fake_server.LOG if x["path"] == "/ddg/i.js"]
    check(req[-1]["q"].get("f") == ",,,,,", "no type filter for solid (checked per picture)")
    # size filter
    W(app, "Size").CurrentIndex = 1
    app.win.fire("Size", "CurrentIndexChanged")
    tick(app, lambda: not app.searching, 10)
    req = [x for x in fake_server.LOG if x["path"] == "/ddg/i.js"]
    check(req[-1]["q"].get("f") == ",size:Large,,,,", "size filter: %r" % req[-1]["q"].get("f"))
    app.on_close({})


@scenario("download + place: png kept, webp converted, double-click, openverse credits")
def t_download():
    proj = fr.Project()
    proj.tl.tracks["video"][0].append(fr.TimelineItem(86000, 90000, "A-roll"))
    proj.tl.tracks["video"][1].append(fr.TimelineItem(86600, 86700, "title"))
    proj.tl.locked.add(("video", 3))
    ns, app, proj = load(proj)
    search(app, "sticker", bg=1)
    settle(app, 30)
    # pick a png
    pos = next(i for i, k in enumerate(app.visible) if app.by_key[k]["codec"] == "png")
    app.on_tile(pos)
    r = app.by_key[app.sel_key]
    W(app, "Name").Text = "My Sticker"
    W(app, "Category").CurrentText = "overlays"
    W(app, "Length").Text = "3"
    app.win.fire("Download", "Clicked")
    tick(app, lambda: "✓" in status(app) or "Couldn" in status(app), 10)
    print("  status:", status(app))
    folder = app.settings["pictures_folder"]
    saved = os.path.join(folder, "overlays", "My Sticker.png")
    check(os.path.isfile(saved), "saved to Pictures/overlays/My Sticker.png")
    check(open(saved, "rb").read() == open(r["full"], "rb").read(), "file is the original, untouched")
    ap = proj.mp.appends[-1][0]
    check(ap["trackIndex"] == 4, "placed above clips + skipped locked V3 -> new V4 (got V%s)" % ap["trackIndex"])
    check(ap["recordFrame"] == ns["tc_to_frames"]("01:00:10:00", 23.976, False), "at playhead")
    check(ap["endFrame"] - ap["startFrame"] + 1 == 72, "3 s at 23.976 = 72 frames")
    check(proj.tl.tc == "01:00:10:00", "playhead restored")
    pics = [f for f in proj.mp.root.subs if f.name == "Pictures"]
    check(pics and pics[0].subs and pics[0].subs[0].name == "overlays", "Media Pool bin Pictures/overlays")
    clip = pics[0].subs[0].clips[0]
    check(clip.props.get("Alpha mode") == "Straight", "alpha mode set to Straight for transparent picture")
    check("Source: https://example.com/page/" in clip.meta.get("Comments", ""), "source in clip comments")
    check("placed on V4" in status(app), "status says where")
    # same name again -> (2)
    app.win.fire("Download", "Clicked")
    tick(app, lambda: "(2)" in status(app), 10)
    check(os.path.isfile(os.path.join(folder, "overlays", "My Sticker (2).png")), "second copy named 'My Sticker (2).png'")
    # webp -> png conversion via double-click
    pos = next(i for i, k in enumerate(app.visible) if app.by_key[k]["codec"] == "webp")
    app.page = pos // 12
    app.on_timer({"who": "PictureFetchTick"})
    i = pos % 12
    app.win.fire("Tile%d" % i, "Clicked")
    app.win.fire("Tile%d" % i, "Clicked")          # double-click
    check(app.busy and W(app, "Download").Text == "Converting…", "double-click started the download (convert)")
    tick(app, lambda: not app.busy and "✓" in status(app), 10)
    print("  status:", status(app))
    conv = [f for f in os.listdir(os.path.join(folder, "overlays")) if "sticker.webp" in f.lower() or "Test sticker" in f]
    check(conv and conv[0] == "Test sticker.png", "webp saved as png without .webp in the name: %s" % conv)
    if conv:
        import subprocess
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,pix_fmt", "-of", "csv=p=0",
                              os.path.join(folder, "overlays", conv[0])], capture_output=True, text=True).stdout.strip()
        check(out == "png,rgba", "converted png keeps alpha: %s" % out)
    # untick timeline -> only saves/imports
    W(app, "OptTimeline").Checked = False
    app.win.fire("OptTimeline", "Clicked")
    check(W(app, "Download").Text == "⬇  Download", "label without timeline")
    n = len(proj.mp.appends)
    app.win.fire("Download", "Clicked")
    tick(app, lambda: not app.busy, 10)
    check(len(proj.mp.appends) == n, "not placed when unticked")
    app.on_close({})

    # Openverse + credits
    ns, app, proj = load()
    search(app, "tree", source=1)
    settle(app, 30)
    check(len(app.visible) > 0, "openverse results: %d" % len(app.visible))
    check(not any(r["image"].endswith(".svg") for r in app.results), "openverse svg dropped")
    r = app.by_key[app.sel_key]
    check(r["license"] == "CC BY 2.0" and r["creator"] == "Jane Doe", "license parsed: %r" % r["license"])
    check("CC BY 2.0" in W(app, "Meta").Text, "license shown in preview card")
    check(any(x["q"].get("page") == "2" for x in fake_server.LOG if x["path"] == "/ov/"), "openverse page 2 loaded")
    app.win.fire("Download", "Clicked")
    tick(app, lambda: not app.busy and "✓" in status(app), 10)
    credits = os.path.join(app.settings["pictures_folder"], "PictureFetch credits.txt")
    check(os.path.isfile(credits) and "Jane Doe" in open(credits).read(), "credit line written")
    app.on_close({})


@scenario("direct links")
def t_direct():
    ns, app, proj = load()
    W(app, "Query").Text = BASE + "/img/trans3.png"
    app.win.fire("Query", "ReturnPressed")
    check(app.direct, "direct mode")
    tick(app, lambda: app.sel_key is not None, 10)
    check(app.sel_key and app.by_key[app.sel_key]["alpha"], "pasted picture loaded + transparent")
    check(W(app, "Name").Text == "trans3", "name from file name: %r" % W(app, "Name").Text)
    app.win.fire("Download", "Clicked")
    tick(app, lambda: "✓" in status(app), 10)
    check("✓" in status(app), "downloaded: " + status(app))
    W(app, "Query").Text = BASE + "/page/about"
    app.win.fire("Query", "ReturnPressed")
    tick(app, lambda: "Couldn" in status(app), 10)
    print("  status:", status(app))
    check("isn't a picture" in status(app), "web page link explained")
    W(app, "Query").Text = BASE + "/img/missing.png"
    app.win.fire("Query", "ReturnPressed")
    tick(app, lambda: "Couldn" in status(app), 10)
    check("HTTP 404" in status(app), "404 explained: " + status(app))
    app.on_close({})


@scenario("failures")
def t_fail():
    ns, app, proj = load()
    search(app, "blockme")
    tick(app, lambda: not app.searching, 10)
    settle(app, 5)
    print("  status:", status(app))
    check("DuckDuckGo didn't answer" in status(app), "token refusal explained")
    check(W(app, "Search").Enabled is True and W(app, "Search").Text == "Search", "search button restored")
    search(app, "emptyjs")
    tick(app, lambda: not app.searching, 10)
    settle(app, 5)
    print("  status:", status(app))
    check("refused the search" in status(app), "i.js refusal explained (after one retry)")
    check(sum(1 for x in fake_server.LOG if x["path"] == "/ddg/" and "emptyjs" in x["q"].get("q", "")) == 2, "token re-fetched once")
    search(app, "nothing")
    tick(app, lambda: not app.searching, 10)
    settle(app, 5)
    print("  status:", status(app))
    check("No pictures found" in status(app) or "No pictures could be loaded" in status(app), "no results explained")
    search(app, "ratelimit", source=1)
    tick(app, lambda: not app.searching, 10)
    print("  status:", status(app))
    check("limit is used up" in status(app), "openverse 429 explained")
    # unreachable host
    ns["DDG_URL"] = "http://127.0.0.1:9/ddg/"
    search(app, "cats")
    tick(app, lambda: not app.searching, 15)
    print("  status:", status(app))
    check("Couldn't reach DuckDuckGo" in status(app), "offline explained")
    app.on_close({})


@scenario("timeline placement edge cases")
def t_place():
    ns = {"_PICTUREFETCH_NO_RUN": True, "resolve": fr.Resolve(fr.Project()), "bmd": fr.Bmd()}
    exec(compile(open(SRC, encoding="utf-8").read(), SRC, "exec"), ns)
    proj = fr.Project()
    item = fr.MPItem("/x.png")
    placed, where = ns["place_on_timeline"](proj, proj.mp, item, 5)
    check(placed and proj.mp.appends[-1][0]["trackIndex"] == 1, "empty timeline -> V1 (%s)" % where)
    proj = fr.Project()
    proj.tl.tracks["video"][0].append(fr.TimelineItem(80000, 99999))
    proj.tl.disabled.add(("video", 2))
    placed, where = ns["place_on_timeline"](proj, proj.mp, item, 5)
    check(proj.mp.appends[-1][0]["trackIndex"] == 3, "V2 switched off -> V3 (%s)" % where)
    proj = fr.Project(refuse_custom_length=True)
    placed, where = ns["place_on_timeline"](proj, proj.mp, item, 2)
    check(placed and "endFrame" not in proj.mp.appends[-1][0] and len(proj.mp.appends) == 2,
          "falls back to standard still length when refused (%s)" % where)
    check("Resolve made it" in where, "length difference reported: " + where)
    proj = fr.Project()
    proj.tl = None
    placed, where = ns["place_on_timeline"](proj, proj.mp, item, 2)
    check(placed and proj.tl.name == "Pictures Timeline", "no timeline -> creates one")
    check(ns["unique_path"]("/nonexistent/a.png") == "/nonexistent/a.png", "unique_path free name")
    check(ns["clean_name"]("Logo.PNG") == "Logo" and ns["clean_name"]("a/b: c.webp") == "a b c", "clean_name: %r" % ns["clean_name"]("a/b: c.webp"))
    check(ns["ddg_filter"]("transparent", "large") == ",size:Large,,type:transparent,,", "ddg filter string")
    check(ns["parse_length"]("2,5") == 2.5 and ns["parse_length"]("abc") is None and ns["parse_length"]("0") is None, "length parsing")


srv.shutdown()
shutil.rmtree(home, ignore_errors=True)
print("\n%d failure(s)" % len(FAILS))
for f in FAILS:
    print("  - " + f)
sys.exit(1 if FAILS else 0)
