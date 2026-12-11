import builtins
import errno
import http.server
import io
import threading
import urllib.request
from pathlib import Path

import pytest
from chrome_process import DEVTOOLS_ANSWER_S, ChromeStderr, headless_chrome


def test_chrome_debug_port_found_while_its_port_file_refuses_every_read(tmp_path, monkeypatch):
    real_path_open, real_open = Path.open, builtins.open

    def refuse_port_file(path):
        if Path(str(path)).name == "DevToolsActivePort":
            raise PermissionError(errno.EACCES, "held by Chrome", str(path))

    monkeypatch.setattr(Path, "open", lambda self, *a, **kw: refuse_port_file(self) or real_path_open(self, *a, **kw))
    monkeypatch.setattr(builtins, "open", lambda f, *a, **kw: refuse_port_file(f) or real_open(f, *a, **kw))
    with headless_chrome(tmp_path / "chrome") as (_, port):
        urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=DEVTOOLS_ANSWER_S).read()


class QuitChrome:
    def __init__(self, said: str):
        self.stderr = io.StringIO(said)

    def poll(self):
        return 1


class RunningChrome(QuitChrome):
    def poll(self):
        return None


def test_debug_port_read_off_chromes_stderr():
    said = "\nDevTools listening on ws://127.0.0.1:56653/devtools/browser/0793f995\n"
    assert ChromeStderr(QuitChrome(said)).port() == 56653


def test_no_debug_port_fails_with_what_chrome_said_last():
    said = "".join(f"warning {n}\n" for n in range(100)) + "DevTools remote debugging requires a non-default data directory.\n"
    with pytest.raises(pytest.fail.Exception, match=r"quit \(exit code 1\).*non-default data directory"):
        ChromeStderr(QuitChrome(said)).port()


def test_debug_port_bind_failure_fails_at_once_naming_it():
    said = "\nERROR: Cannot start http server for devtools.\n"
    with pytest.raises(pytest.fail.Exception, match=r"could not open its debug port.*Cannot start http server"):
        ChromeStderr(RunningChrome(said)).port()


@pytest.mark.loopback
def test_fixed_port_another_process_holds_fails_plainly(tmp_path, held_port):
    with pytest.raises(pytest.fail.Exception, match=r"did not answer there as Chrome|could not open its debug port"), \
            headless_chrome(tmp_path / "chrome", held_port):
        pass


class NotChrome(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *args):
        pass


@pytest.fixture
def held_port():
    """A fixed port another local server already answers on."""
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), NotChrome)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()
