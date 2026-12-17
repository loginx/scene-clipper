"""Serve only the static player, gallery assets and published media."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import mimetypes
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

PLAYER = Path(__file__).with_name("player")
PUBLIC = Path("/data/pub")


def asset(path):
    if re.fullmatch(r"/w/[a-z0-9-]{1,40}/?", path):
        return PLAYER / "play.html"
    if path in ("/p/play.css", "/p/play.js"):
        return PLAYER / path[3:]
    if path in ("/", "/gifs/"):
        return PLAYER / "gifs.html"
    if path == "/gifs/gifs.json" or re.fullmatch(
            r"/(?:gifs/thumbs/[a-z0-9-]+\.jpg|v/(?:lite/)?[a-z0-9-]+\.(?:mp4|gif|json|vtt))", path):
        return PUBLIC / path[1:]
    if re.fullmatch(r"/gifs/[a-z0-9-]+\.(?:js|webmanifest|woff2|png)", path):
        return PLAYER / ("gifs-" + path[6:])


def byte_range(header, size):
    # Ignore unsupported multipart requests. A valid single range is inclusive.
    match = re.fullmatch(r"bytes=(\d{0,20})-(\d{0,20})", header)
    if not match or not any(match.groups()):
        return None
    start, end = match.groups()
    if not start:
        return max(0, size - int(end)), size - 1
    return int(start), min(int(end), size - 1) if end else size - 1


class Web(BaseHTTPRequestHandler):
    def log_request(self, code="-", size="-"):
        self.log_message("%s %s", self.command, code)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path = asset(urlsplit(self.path).path)
        if not path or not path.is_file() or path.is_symlink():
            self.send_error(404)
            return
        with path.open("rb") as stream:
            size = os.fstat(stream.fileno()).st_size
            partial = byte_range(self.headers.get("Range", ""), size)
            start, end = partial or (0, size - 1)
            if partial and start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
            self.send_response(206 if partial else 200)
            self.send_header("Accept-Ranges", "bytes")
            if partial:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Content-Type", mimetypes.guess_type(path)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            if self.command == "GET":
                stream.seek(start)
                try:
                    while stream.tell() <= end:
                        chunk = stream.read(min(65536, end - stream.tell() + 1))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    pass  # The player abandoned this range to seek elsewhere.


if __name__ == "__main__":
    with ThreadingHTTPServer(("0.0.0.0", 8080), Web) as server:
        server.serve_forever()
