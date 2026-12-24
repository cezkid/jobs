"""A test that reads UTF-8 text with the computer's own encoding fails on a Windows without PYTHONUTF8."""
import ast
from pathlib import Path

import pytest

TESTS = Path(__file__).parent
TEXT_METHODS = ("read_text", "write_text", "open")
# where a positional `encoding` sits in each call
PATH_ENCODING_AT = {"read_text": 0, "write_text": 1, "open": 2}
BUILTIN_ENCODING_AT = 3
# (`mode` position, `encoding` position); their default mode is binary
TEMPFILE_ARGS_AT = {"NamedTemporaryFile": (0, 2), "TemporaryFile": (0, 2), "SpooledTemporaryFile": (1, 3)}
# their `open` is no text file
NOT_TEXT_OPENERS = {"os", "pymupdf", "tarfile"}
SUBPROCESS_CALLS = {"run", "Popen", "check_output", "check_call", "call"}
TEXT_FLAGS = ("text", "universal_newlines")


def argument(call: ast.Call, name: str, at: int) -> ast.expr | None:
    if len(call.args) > at:
        return call.args[at]
    return next((k.value for k in call.keywords if k.arg == name), None)


def binary(mode: ast.expr | None) -> bool:
    return isinstance(mode, ast.Constant) and "b" in mode.value


def pymupdf_writers(tree: ast.AST) -> set[str]:
    """Names bound to a pymupdf.TextWriter: its write_text draws on a page, no file."""
    return {target.id for node in ast.walk(tree) if isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Call) and ast.unparse(node.value.func) == "pymupdf.TextWriter"
            for target in node.targets if isinstance(target, ast.Name)}


def subprocess_imports(tree: ast.AST) -> set[str]:
    return {alias.asname or alias.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
            and node.module == "subprocess" for alias in node.names if alias.name in SUBPROCESS_CALLS}


def bare_text_call(call: ast.Call, writers: set[str], imported: set[str]) -> bool:
    if any(k.arg == "encoding" for k in call.keywords):
        return False
    func = call.func
    owner = ast.unparse(func.value) if isinstance(func, ast.Attribute) else ""
    name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
    if (name in SUBPROCESS_CALLS and (owner == "subprocess" or name in ("Popen", "check_output"))
            or owner == "" and name in imported):
        return any(k.arg in TEXT_FLAGS and getattr(k.value, "value", False) is True for k in call.keywords)
    if owner in ("", "tempfile") and name in TEMPFILE_ARGS_AT:
        mode_at, encoding_at = TEMPFILE_ARGS_AT[name]
        mode = argument(call, "mode", mode_at)
        return mode is not None and not binary(mode) and len(call.args) <= encoding_at
    if name == "open" and owner in ("", "io") or name == "fdopen" and owner == "os":
        return not binary(argument(call, "mode", 1)) and len(call.args) <= BUILTIN_ENCODING_AT
    if not isinstance(func, ast.Attribute) or name not in TEXT_METHODS:
        return False
    if (name == "open" and (owner in NOT_TEXT_OPENERS or binary(argument(call, "mode", 0)))
            or name == "write_text" and owner in writers):
        return False
    return len(call.args) <= PATH_ENCODING_AT[name]


def bare_text_calls(source: str) -> list[int]:
    tree = ast.parse(source)
    writers, imported = pymupdf_writers(tree), subprocess_imports(tree)
    return [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Call) and bare_text_call(n, writers, imported)]


def test_tests_name_the_encoding_of_every_text_read_and_write():
    bare = {f"{p.name}:{n}" for p in TESTS.glob("*.py") for n in bare_text_calls(p.read_text(encoding="utf-8"))}
    assert not bare, f'give each an encoding="utf-8": {sorted(bare)}'


@pytest.mark.parametrize("source", [
    "p.read_text()", "p.write_text('x')", "open(p)", "io.open(p, 'w')", "p.open()", "p.open('w')", "p.open(mode='a')",
    "subprocess.run(c, text=True)", "subprocess.Popen(c, text=True)", "subprocess.check_output(c, universal_newlines=True)",
    "check_output(c, text=True)", "writer.write_text('x')", "self.writer_path.read_text()",
    "from subprocess import run; run(c, text=True)", "from subprocess import call; call(c, text=True)",
    "from subprocess import check_call; check_call(c, text=True)", "from subprocess import run as sh; sh(c, text=True)",
    "os.fdopen(fd, 'w')", "os.fdopen(fd)", "sp.Popen(c, text=True)", "NamedTemporaryFile('w')", "tempfile.TemporaryFile('w+')",
    "tempfile.SpooledTemporaryFile(mode='w')", "SpooledTemporaryFile(0, 'w')",
])
def test_the_guard_sees_a_bare_call(source):
    assert bare_text_calls(source) == [1]


@pytest.mark.parametrize("source", [
    "open(p, 'rb')", "p.open('rb')", "open(p, 'r', -1, 'utf-8')", "p.open('r', -1, 'utf-8')",
    "p.read_text('utf-8')", "p.write_text('x', 'utf-8')", "p.read_text(encoding='utf-8')",
    "subprocess.run(c, text=True, encoding='utf-8')", "subprocess.run(c, capture_output=True)",
    "os.open(p, os.O_RDWR)", "pymupdf.open(p)", "tarfile.open(fileobj=f)",
    "run(c, text=True)", "from subprocess import run; run(c)", "os.fdopen(fd, 'wb')", "os.fdopen(fd, 'rb')",
    "os.fdopen(fd, 'w', -1, 'utf-8')", "NamedTemporaryFile()", "tempfile.TemporaryFile('w+b')", "SpooledTemporaryFile(1)",
    "NamedTemporaryFile('w', encoding='utf-8')", "NamedTemporaryFile('w', -1, 'utf-8')",
    "SpooledTemporaryFile(0, 'w', -1, 'utf-8')",
])
def test_the_guard_passes_a_call_that_needs_no_encoding(source):
    assert bare_text_calls(source) == []


def test_the_guard_passes_the_text_writer_that_draws_on_a_page():
    assert bare_text_calls("w = pymupdf.TextWriter(r)\nw.write_text(page)") == []
