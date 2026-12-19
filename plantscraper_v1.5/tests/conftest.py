import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

os.environ["NO_PROXY"] = "127.0.0.1,localhost"
os.environ["no_proxy"] = "127.0.0.1,localhost"

NAV = '<header><nav><a href="/">Home</a><a href="/plants">Plants</a><a href="/login">Login</a></nav></header>'
FOOT = '<footer><a href="/about">About</a> Share on Facebook</footer>'


def page(body):
    return f"<html><head><title>t</title></head><body>{NAV}{body}{FOOT}</body></html>"


def plant(name, extra=""):
    return page(f"<main><h1>{name}</h1><p>Buy now</p><p>£9.99</p>"
                f"<p>{name} is an evergreen shrub. Water regularly in summer and prune after flowering.</p>"
                f"<p>Height: 2m</p><p>Height: 2m</p>{extra}</main>")


def listing(items, nxt=None):
    links = "".join(f'<a href="/plants/{i}">{i}</a>' for i in items)
    n = f'<a rel="next" href="{nxt}">Next</a>' if nxt else ""
    return page(f"<main><h1>All</h1>{links}{n}<a href='/plants'>Plants</a></main>")


PAGES = {
    "/plants": listing(["rose", "gorse"], "/plants?p=2"),
    "/plants?p=2": listing(["lavender", "rose"]),
    "/plants/rose": plant("Rose"), "/plants/gorse": plant("Gorse"),
    "/plants/lavender": plant("Lavender"),
    "/robots.txt": "User-agent: *\nDisallow: /private\n",
    "/private": plant("Secret"),
}


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGES.get(self.path)
        if body is None:
            self.send_response(404); self.end_headers(); return
        self.send_response(200)
        self.send_header("Content-Type", "text/plain" if self.path.endswith(".txt") else "text/html")
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *a):
        pass


@pytest.fixture(scope="session")
def site():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()
