"""Stand-ins for Resolve's UIManager, dispatcher, Media Pool and timeline, for testing."""
import os


# ---------------------------------------------------------------- UI
class Handlers(object):
    def __init__(self):
        object.__setattr__(self, "_h", {})

    def __getattr__(self, name):
        return self._h.setdefault(name, _Slot())

    def __getitem__(self, name):
        raise TypeError("On[...] is not supported by Resolve's UIManager proxy in this harness")


class _Slot(object):
    def __init__(self):
        object.__setattr__(self, "events", {})

    def __setattr__(self, name, fn):
        self.events[name] = fn


class Widget(object):
    def __init__(self, kind, attrs, children=()):
        d = dict(attrs)
        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "attrs", d)
        object.__setattr__(self, "children", list(children))
        object.__setattr__(self, "items", [])
        object.__setattr__(self, "log", [])
        if kind == "ComboBox":
            d.setdefault("CurrentIndex", 0)
            d.setdefault("CurrentText", "")

    def __getattr__(self, name):
        if name == "Icon":
            raise RuntimeError("reading Icon crashes Resolve 21.2 - never do this")
        return self.attrs.get(name)

    def __setattr__(self, name, value):
        self.log.append((name, value))
        self.attrs[name] = value
        if self.kind == "ComboBox" and name == "CurrentIndex" and 0 <= value < len(self.items):
            self.attrs["CurrentText"] = self.items[value]
        if self.kind == "ComboBox" and name == "CurrentText" and value in self.items:
            self.attrs["CurrentIndex"] = self.items.index(value)

    # ComboBox
    def AddItem(self, text):
        self.items.append(text)
        if len(self.items) == 1:
            self.attrs["CurrentIndex"] = 0
            self.attrs["CurrentText"] = text

    def Clear(self):
        self.items[:] = []
        self.attrs["CurrentIndex"] = -1
        self.attrs["CurrentText"] = ""


class Window(Widget):
    def __init__(self, attrs, root):
        Widget.__init__(self, "Window", attrs, [root])
        object.__setattr__(self, "On", Handlers())
        index = {}

        def walk(w):
            if w.attrs.get("ID"):
                assert w.attrs["ID"] not in index, "duplicate ID " + w.attrs["ID"]
                index[w.attrs["ID"]] = w
            for c in w.children:
                walk(c)
        walk(root)
        object.__setattr__(self, "index", index)

    def Find(self, ident):
        return self.index.get(ident)

    def Show(self):
        pass

    def Hide(self):
        pass

    def fire(self, ident, event, ev=None):
        fn = self.On._h[ident].events[event]
        fn(ev or {"who": ident})


class Timer(object):
    def __init__(self, attrs):
        self.attrs = attrs
        self.running = False

    def Start(self):
        self.running = True

    def Stop(self):
        self.running = False


class UIManager(object):
    def __getattr__(self, kind):
        if kind == "Icon":
            return lambda attrs: {"icon": attrs.get("File")}
        if kind == "Timer":
            return Timer

        def make(attrs=None, children=None):
            if isinstance(attrs, list):
                attrs, children = {}, attrs
            return Widget(kind, attrs or {}, children or [])
        return make

    def FindWindow(self, ident):
        return None


class Dispatcher(object):
    def __init__(self, ui):
        self.On = Handlers()
        self.window = None

    def AddWindow(self, attrs, root):
        self.window = Window(attrs, root)
        return self.window

    def RunLoop(self):
        pass

    def ExitLoop(self):
        self.exited = True


class Bmd(object):
    def UIDispatcher(self, ui):
        return Dispatcher(ui)


# ---------------------------------------------------------------- Resolve
class TimelineItem(object):
    def __init__(self, start, end, name=""):
        self.start, self.end, self.name = start, end, name

    def GetStart(self):
        return self.start

    def GetEnd(self):
        return self.end

    def GetDuration(self):
        return self.end - self.start


class Timeline(object):
    def __init__(self, name="Edit", fps=23.976, tc="01:00:10:00"):
        self.name, self.fps, self.tc = name, fps, tc
        self.tracks = {"video": [[], [], []], "audio": [[]]}
        self.locked, self.disabled = set(), set()

    def GetName(self):
        return self.name

    def GetSetting(self, k):
        return {"timelineFrameRate": self.fps, "timelineDropFrameTimecode": "0"}.get(k)

    def GetCurrentTimecode(self):
        return self.tc

    def SetCurrentTimecode(self, tc):
        self.tc = tc
        return True

    def GetStartFrame(self):
        return 86400

    def GetStartTimecode(self):
        return "01:00:00:00"

    def GetTrackCount(self, kind):
        return len(self.tracks[kind])

    def GetItemListInTrack(self, kind, i):
        return list(self.tracks[kind][i - 1])

    def GetIsTrackLocked(self, kind, i):
        return (kind, i) in self.locked

    def GetIsTrackEnabled(self, kind, i):
        return (kind, i) not in self.disabled

    def AddTrack(self, kind, subtype=None):
        self.tracks[kind].append([])
        return True


class MPItem(object):
    def __init__(self, path):
        self.path = path
        self.props = {"File Path": path, "Alpha mode": "None"}
        self.meta = {}

    def GetClipProperty(self, k=None):
        return self.props if k is None else self.props.get(k, "")

    def SetClipProperty(self, k, v):
        self.props[k] = v
        return True

    def SetMetadata(self, d):
        self.meta.update(d)
        return True


class Folder(object):
    def __init__(self, name):
        self.name, self.subs, self.clips = name, [], []

    def GetName(self):
        return self.name

    def GetSubFolderList(self):
        return list(self.subs)

    def GetClipList(self):
        return list(self.clips)


class MediaPool(object):
    def __init__(self, project, refuse_custom_length=False):
        self.project = project
        self.root = Folder("Master")
        self.current = self.root
        self.appends = []
        self.refuse_custom_length = refuse_custom_length

    def GetRootFolder(self):
        return self.root

    def GetCurrentFolder(self):
        return self.current

    def SetCurrentFolder(self, f):
        self.current = f
        return True

    def AddSubFolder(self, parent, name):
        f = Folder(name)
        parent.subs.append(f)
        return f

    def ImportMedia(self, paths):
        assert isinstance(paths, list) and all(os.path.isfile(p) for p in paths), paths
        items = [MPItem(p) for p in paths]
        self.current.clips.extend(items)
        return items

    def AppendToTimeline(self, infos):
        self.appends.append(infos)
        tl = self.project.tl
        out = []
        for info in infos:
            if self.refuse_custom_length and "endFrame" in info:
                return []
            n = (info["endFrame"] - info["startFrame"] + 1) if "endFrame" in info else 120
            it = TimelineItem(info["recordFrame"], info["recordFrame"] + n,
                              os.path.basename(info["mediaPoolItem"].path))
            tl.tracks["video"][info["trackIndex"] - 1].append(it)
            out.append(it)
        tl.tc = "09:59:59:00"     # Resolve moves the playhead
        return out

    def CreateEmptyTimeline(self, name):
        self.project.tl = Timeline(name)
        return self.project.tl


class Project(object):
    def __init__(self, **kw):
        self.tl = Timeline()
        self.mp = MediaPool(self, **kw)

    def GetMediaPool(self):
        return self.mp

    def GetCurrentTimeline(self):
        return self.tl

    def SetCurrentTimeline(self, tl):
        self.tl = tl
        return True

    def GetTimelineCount(self):
        return 1

    def GetTimelineByIndex(self, i):
        return self.tl


class Resolve(object):
    def __init__(self, project):
        self.project = project
        self.ui = UIManager()

    def Fusion(self):
        return self

    @property
    def UIManager(self):
        return self.ui

    def GetProjectManager(self):
        return self

    def GetCurrentProject(self):
        return self.project
