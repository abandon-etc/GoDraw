"""Stands for GitHub in the tests.

It is a proxy on this computer that answers for every site itself, with a
certificate of the tests. GoDraw reaches it because HTTPS_PROXY names it, and
trusts it because SSL_CERT_FILE names what signed the certificate. So GoDraw
has nothing for the tests in it, and asks as it asks GitHub.
"""

import json
import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import NamedTuple

CERTIFICATES = Path(__file__).with_name("certificates")
# What signed the certificates of the tests. Nothing but the tests trusts
# it, and its key is gone.
AUTHORITY = CERTIFICATES / "ca.pem"
# For github.com and the sites that GitHub has below it and below
# githubusercontent.com, and one for example.org.
GITHUB = CERTIFICATES / "github.pem"
OTHER = CERTIFICATES / "other.pem"


class Request(NamedTuple):
    method: str
    # The whole one, also of what was asked through a tunnel.
    url: str
    headers: dict[str, str]


class Answer(NamedTuple):
    status: int = 200
    body: bytes = b""
    headers: tuple[tuple[str, str], ...] = ()


class Raw(NamedTuple):
    """What is sent as it is, such as an answer that is cut off. With
    hangs, the connection then stays open until the server is closed."""

    data: bytes = b""
    hangs: bool = False


def release(version: str, **changes: object) -> bytes:
    """Return what GitHub tells about a release of this version, with the
    installer and its checksum, and with these changes."""
    name = f"GoDraw-Setup-{version}.exe"
    page = "https://github.com/abandon-etc/GoDraw/releases"
    value = {
        "tag_name": f"v{version}",
        "name": f"GoDraw {version}",
        "draft": False,
        "prerelease": False,
        "html_url": f"{page}/tag/v{version}",
        "body": "What is new.",
        "assets": [
            {
                "name": asset,
                "size": 1,
                "browser_download_url": f"{page}/download/v{version}/{asset}",
            }
            for asset in (name, name + ".sha256")
        ],
    }
    return json.dumps(value | changes).encode()


class Fetch:
    """Stands for asking GitHub, where no connection is needed. It gives
    each answer in turn, or raises it, and waits before that while it is
    held."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.threads = []
        self.released = threading.Event()
        self.released.set()

    def hold(self):
        self.released.clear()

    def __call__(self):
        self.threads.append(threading.current_thread())
        assert self.released.wait(10)
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    @property
    def count(self):
        return len(self.threads)

class Download:
    """Stands for downloading an installer, where no connection is needed.
    Each time, it tells these steps of how far it is, the last one after it
    was held, and then returns where the installer would be, or raises what
    it was given for that time."""

    def __init__(self, *errors):
        self.errors = list(errors)
        self.steps = [(0, 100), (40, 100), (100, 100)]
        self.calls = []
        self.threads = []
        self.released = threading.Event()
        self.released.set()

    def hold(self):
        self.released.clear()

    def __call__(self, version, folder, progress):
        self.calls.append((version, folder))
        self.threads.append(threading.current_thread())
        for step in self.steps[:-1]:
            progress(*step)
        assert self.released.wait(10)
        error = self.errors.pop(0) if self.errors else None
        if error:
            raise error
        progress(*self.steps[-1])
        return folder / f"GoDraw-Setup-{version}.exe"


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    # The site that a tunnel is for. Nothing without one.
    site = ""

    def log_message(self, *arguments):
        pass

    def do_CONNECT(self):
        self.send_response(200, "Connection established")
        self.end_headers()
        try:
            self.connection = self.server.context.wrap_socket(
                self.connection, server_side=True
            )
        except OSError:
            # The other side does not trust the certificate.
            self.close_connection = True
            return
        self.site = "https://" + self.path.removesuffix(":443")
        self.rfile = self.connection.makefile("rb", self.rbufsize)
        self.wfile = self.connection.makefile("wb", self.wbufsize)

    def do_GET(self):
        fake = self.server.fake
        request = Request(self.command, self.site + self.path, dict(self.headers))
        fake.requests.append(request)
        answer = fake.answers.get(request.url, Answer(404))
        try:
            if isinstance(answer, Raw):
                self.close_connection = True
                self.wfile.write(answer.data)
                if answer.hangs:
                    fake.closed.wait()
                return
            self.send_response(answer.status)
            for name, value in answer.headers:
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(answer.body)))
            self.end_headers()
            self.wfile.write(answer.body)
        except OSError:
            # Nothing waits for the answer any more.
            self.close_connection = True

    def finish(self):
        try:
            super().finish()
        finally:
            self.connection.close()


class FakeGitHub:
    """What it answers is in answers, by the URL. Everything else is not
    found. What it was asked is in requests, also what it was asked without
    a tunnel."""

    def __init__(self, certificate: Path = GITHUB):
        self.answers: dict[str, Answer | Raw] = {}
        self.requests: list[Request] = []
        # Set when it closes, for answers that hang.
        self.closed = threading.Event()
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self._server.fake = self
        self._server.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self._server.context.load_cert_chain(certificate)
        # It looks often whether to stop, so that closing it takes no time.
        serve = self._server.serve_forever
        threading.Thread(target=serve, args=[0.01], daemon=True).start()

    @property
    def environment(self) -> dict[str, str]:
        """What a process has to be started with, so that it reaches this
        one and nothing else, and trusts it."""
        proxy = "http://127.0.0.1:%d" % self._server.server_address[1]
        return {
            "HTTPS_PROXY": proxy,
            "HTTP_PROXY": proxy,
            "NO_PROXY": "",
            "SSL_CERT_FILE": str(AUTHORITY),
        }

    def close(self) -> None:
        self.closed.set()
        self._server.shutdown()
        self._server.server_close()
