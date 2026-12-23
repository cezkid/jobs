"""A test that reads a UTF-8 fixture with the computer's own encoding fails on a Windows without PYTHONUTF8."""
import ast
from pathlib import Path

TESTS = Path(__file__).parent


def bare_text_calls(source: str) -> list[int]:
    lines = []
    for call in (n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call)):
        if any(k.arg == "encoding" for k in call.keywords):
            continue
        func = call.func
        if isinstance(func, ast.Attribute) and func.attr in ("read_text", "write_text"):
            if "writer" not in ast.unparse(func.value):  # pymupdf TextWriter.write_text is no file write
                lines.append(call.lineno)
        elif isinstance(func, ast.Name) and func.id == "open":
            mode = call.args[1] if len(call.args) > 1 else next((k.value for k in call.keywords if k.arg == "mode"), None)
            if not (isinstance(mode, ast.Constant) and "b" in mode.value):
                lines.append(call.lineno)
    return lines


def test_tests_name_the_encoding_of_every_text_read_and_write():
    bare = {f"{p.name}:{n}" for p in TESTS.glob("*.py") for n in bare_text_calls(p.read_text(encoding="utf-8"))}
    assert not bare, f'give each an encoding="utf-8": {sorted(bare)}'


def test_the_guard_sees_a_bare_read():
    assert bare_text_calls("p.read_text()") == [1]
    assert bare_text_calls("p.write_text('x')") == [1]
    assert bare_text_calls("open(p)") == [1]
    assert bare_text_calls("open(p, 'rb')") == []
    assert bare_text_calls("p.read_text(encoding='utf-8')") == []
