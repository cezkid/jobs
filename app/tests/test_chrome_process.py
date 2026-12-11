import builtins
import errno
import io
import urllib.request
from pathlib import Path

import pytest
from chrome_process import DEVTOOLS_ANSWER_S, debug_port, headless_chrome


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


def test_debug_port_read_off_chromes_stderr():
    said = "\nDevTools listening on ws://127.0.0.1:56653/devtools/browser/0793f995\n"
    assert debug_port(QuitChrome(said))[0] == 56653


def test_no_debug_port_fails_with_what_chrome_said():
    said = "\nDevTools remote debugging requires a non-default data directory.\n"
    with pytest.raises(pytest.fail.Exception, match=r"quit \(exit code 1\).*non-default data directory"):
        debug_port(QuitChrome(said))
