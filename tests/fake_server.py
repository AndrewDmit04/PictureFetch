"""Imitates DuckDuckGo images, Openverse and a picture host, on 127.0.0.1, for testing."""
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

SITE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "site")
VQD = "4-123456789012345678901234567890"
LOG = []


def img_list():
    names = sorted(os.listdir(os.path.join(SITE, "img")))
    return [n for n in names if not n.endswith(".jpg") or n.startswith("photo")]


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        LOG.append({"path": u.path, "q": q, "ua": self.headers.get("User-Agent"),
                    "referer": self.headers.get("Referer")})
        base = "http://%s:%d" % self.server.server_address
        if u.path == "/ddg/":
            if "blockme" in q.get("q", ""):
                return self.send(403, "<html>nope</html>", "text/html")
            return self.send(200, '<html><script>vqd="%s";</script></html>' % VQD, "text/html")
        if u.path == "/ddg/i.js":
            if q.get("vqd") != VQD:
                return self.send(403, "bad token", "text/plain")
            if "emptyjs" in q.get("q", ""):
                return self.send(403, "<html>waf</html>", "text/html")
            names = img_list()
            if "nothing" in q.get("q", ""):
                names = []
            s = int(q.get("s", "0") or 0)
            page = names[:20] if s == 0 else names[20:]
            res = []
            for n in page:
                res.append({"height": 480, "width": 640, "image": base + "/img/" + n,
                            "thumbnail": base + "/thumb/" + n, "title": "Test %s" % n,
                            "url": "https://example.com/page/%s" % n, "source": "Bing"})
            # junk that must be ignored
            res.append({"image": "https://example.com/vector.svg", "title": "svg", "url": "x"})
            res.append({"image": "data:image/png;base64,xx", "title": "data"})
            res.append({"image": base + "/img/missing.png", "title": "404", "url": "https://e.com"})
            body = {"results": res, "query": q.get("q")}
            if s == 0:
                body["next"] = "i.js?q=x&o=json&p=1&s=100&u=bing&f=,,,,,&l=us-en"
            return self.send(200, json.dumps(body), "application/json")
        if u.path == "/ov/":
            if "ratelimit" in q.get("q", ""):
                return self.send(429, json.dumps({"detail": "Request was throttled."}), "application/json")
            page = int(q.get("page", "1"))
            names = img_list()
            ext = q.get("extension")
            if ext:
                names = [n for n in names if n.rsplit(".", 1)[-1] in ext.split(",")]
            chunk = names[(page - 1) * 6: page * 6]
            res = [{"id": "id-%s" % n, "title": "OV %s" % n, "url": base + "/img/" + n,
                    "foreign_landing_url": "https://www.flickr.com/photos/x/%s" % n,
                    "creator": "Jane Doe", "license": "by", "license_version": "2.0",
                    "source": "flickr", "filetype": n.rsplit(".", 1)[-1], "filesize": 1000,
                    "width": 640, "height": 480,
                    "attribution": '"OV %s" by Jane Doe is licensed under CC BY 2.0.' % n}
                   for n in chunk]
            res.append({"id": "svg", "url": base + "/img/x.svg", "filetype": "svg", "license": "cc0"})
            return self.send(200, json.dumps({"result_count": len(names), "page_count": 3,
                                              "page_size": 20, "page": page, "results": res}),
                             "application/json")
        if u.path.startswith("/img/"):
            path = os.path.join(SITE, "img", os.path.basename(u.path))
            if not os.path.isfile(path):
                return self.send(404, "not found", "text/html")
            ctype = "image/png" if path.endswith(".png") else "image/jpeg"
            with open(path, "rb") as f:
                return self.send(200, f.read(), ctype)
        if u.path.startswith("/page"):
            return self.send(200, "<html><body>a web page, not a picture</body></html>", "text/html")
        return self.send(404, "?", "text/plain")


def start():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv


if __name__ == "__main__":
    s = start()
    print(s.server_address)
    sys.stdin.read()
