"""Serve the dashboard on localhost."""
import argparse
import json
import threading
import webbrowser
from contextlib import suppress
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from collect import collect
from common import DATA, HERE
from status import status

collecting = threading.Lock()
checking = threading.Lock()


class Handler(SimpleHTTPRequestHandler):
    @property
    def hosts(self):
        port = self.server.server_port
        return {f"localhost:{port}", f"127.0.0.1:{port}"}

    def local(self):
        """Session titles are private: refuse other sites that resolve their name to this machine."""
        host = self.headers.get("Host")
        if host in self.hosts and self.headers.get("Origin", f"http://{host}").removeprefix("http://") in self.hosts:
            return True
        self.send_error(403)
        return False

    def send_json(self, body):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self.local():
            return
        if self.path == "/usage.json":
            if not (DATA / "usage.json").exists():
                with collecting:
                    collect()
            self.send_json((DATA / "usage.json").read_bytes())
        elif self.path == "/status.json":
            with checking:
                body = json.dumps(status()).encode()
            self.send_json(body)
        else:
            super().do_GET()

    def do_POST(self):
        if not self.local():
            return
        if self.path != "/refresh":
            self.send_error(404)
            return
        with collecting:
            collect()
        self.send_json((DATA / "usage.json").read_bytes())

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=4777)
    parser.add_argument("--no-open", action="store_true", help="do not open the browser")
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), partial(Handler, directory=str(HERE / "web")))
    print(f"tokenburn: http://localhost:{args.port}", flush=True)
    if not args.no_open:
        webbrowser.open(f"http://localhost:{args.port}")
    with suppress(KeyboardInterrupt):
        server.serve_forever()
