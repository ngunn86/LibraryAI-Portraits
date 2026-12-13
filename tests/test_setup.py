"""F-01's checks: offline tests, the command frame, its JSON answers and exit codes."""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import textwrap
import threading
import time
import uuid
from pathlib import Path

import httpx
import pytest

from portraits.cli.__main__ import load_commands, main

COMMANDS = ["sync", "survey", "run", "trial", "deliver", "poll", "status", "doctor"]


# --- offline tests ------------------------------------------------------------------------


def test_f01_tcp_to_the_internet_is_refused_at_once(network_refused):
    start = time.monotonic()
    with pytest.raises(network_refused):
        socket.create_connection(("1.1.1.1", 443), timeout=5)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s, pytest.raises(network_refused):
        s.connect(("1.1.1.1", 443))
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s, pytest.raises(network_refused):
        s.connect_ex(("1.1.1.1", 443))
    assert time.monotonic() - start < 1


def test_f01_udp_and_name_lookups_are_refused(network_refused):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s, pytest.raises(network_refused):
        s.sendto(b"x", ("1.1.1.1", 53))
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s, pytest.raises(network_refused):
        s.connect(("1.1.1.1", 53))
    with pytest.raises(network_refused):
        socket.getaddrinfo("www.wikidata.org", 443)


def test_f01_every_kind_of_name_lookup_is_refused(network_refused):
    for lookup in (socket.gethostbyname, socket.gethostbyname_ex, socket.gethostbyaddr):
        with pytest.raises(network_refused):
            lookup("www.wikidata.org")
    with pytest.raises(network_refused):
        socket.gethostbyaddr("1.1.1.1")
    with pytest.raises(network_refused):
        socket.getnameinfo(("1.1.1.1", 443), 0)
    # Neon 1.7 (ruling 2026-12-10): loopback lookups need the `loopback` mark too.
    with pytest.raises(network_refused):
        socket.gethostbyname("localhost")


@pytest.mark.loopback
def test_f01_loopback_marked_test_looks_up_localhost():
    assert socket.gethostbyname("localhost").startswith("127.")


def test_f01_httpx_cannot_reach_the_internet(network_refused):
    with pytest.raises(httpx.ConnectError) as caught:
        httpx.get("https://1.1.1.1/", trust_env=False, timeout=5)
    assert _caused_by(caught.value, network_refused)


def _caused_by(error: BaseException, kind: type) -> bool:
    while error is not None:
        if isinstance(error, kind):
            return True
        error = error.__cause__ or error.__context__
    return False


def test_f01_loopback_is_refused_without_the_mark(network_refused):
    with pytest.raises(network_refused):
        socket.create_connection(("127.0.0.1", 9), timeout=1)


@pytest.mark.loopback
def test_f01_loopback_marked_test_reaches_127_0_0_1():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.settimeout(5)  # so the stand-in server can't wait forever if nobody connects
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]

    def answer():
        try:
            conn, _ = server.accept()
        except OSError:  # timed out or closed: the client's side reports the failure
            return
        with conn:
            conn.sendall(conn.recv(16).upper())

    t = threading.Thread(target=answer, daemon=True)
    t.start()
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=5) as c:
            c.sendall(b"ping")
            assert c.recv(16) == b"PING"
    finally:
        t.join(5)
        server.close()


@pytest.mark.loopback
def test_f01_no_proxy_lets_a_loopback_test_out(network_refused):
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"):
        assert name not in os.environ and name.lower() not in os.environ
    # With the environment trusted (httpx's default), the request must still be refused.
    with pytest.raises(httpx.ConnectError) as caught:
        httpx.get("https://example.com/", timeout=5)
    assert _caused_by(caught.value, network_refused)


def test_f01_unix_sockets_are_allowed(tmp_path):
    path = str(tmp_path / "s")
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(path)
    server.listen(1)
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as c:
            c.connect(path)
            conn, _ = server.accept()
            conn.close()
    finally:
        server.close()


def test_f01_no_secrets_and_paths_in_the_test_folder(tmp_path):
    for name in ("GITHUB_TOKEN", "LIBRARY_PORTRAITS_KEY", "OPENROUTER_API_KEY",
                 "USER_AGENT_CONTACT"):
        assert name not in os.environ
    for name in ("PORTRAITS_ENV_FILE", "PORTRAITS_LOCAL_SETTINGS"):
        assert not Path(os.environ[name]).exists()
    for name in ("PORTRAITS_DB", "PORTRAITS_ARCHIVE", "PORTRAITS_WORK",
                 "PORTRAITS_ENV_FILE", "PORTRAITS_LOCAL_SETTINGS"):
        assert Path(os.environ[name]).is_relative_to(tmp_path)


@pytest.mark.live
def test_f01_live_tests_never_run_by_default(pytestconfig):
    # Reached only when `-m live` asks for live tests (Phase 6, on the workstation).
    markexpr = pytestconfig.getoption("markexpr")
    if "live" not in markexpr or "not live" in markexpr:
        pytest.fail("a test marked live ran without `-m live`")


def test_f01_default_pytest_deselects_live(pytestconfig):
    addopts = pytestconfig.getini("addopts")
    assert "not live" in addopts[addopts.index("-m") + 1]


# --- the command frame --------------------------------------------------------------------


def _listed_commands(help_text: str) -> list[str]:
    match = re.search(r"\{([a-z,_-]+)\}", help_text)
    assert match, help_text
    return match.group(1).split(",")


def test_f01_help_lists_exactly_the_commands(capsys):
    assert main(["--help"]) == 0
    assert sorted(_listed_commands(capsys.readouterr().out)) == sorted(COMMANDS)
    assert main(["trial", "--help"]) == 0
    assert "--examples" in capsys.readouterr().out
    assert main(["doctor", "--help"]) == 0
    assert "--network" in capsys.readouterr().out


@pytest.mark.parametrize("how", ["module", "script"])
def test_f01_help_from_python_m_and_the_console_script(how):
    if how == "module":
        cmd = [sys.executable, "-m", "portraits", "--help"]
    else:
        script = Path(sys.executable).parent / "portraits"
        assert script.exists(), "the console script `portraits` isn't installed in this venv"
        cmd = [str(script), "--help"]
    done = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert sorted(_listed_commands(done.stdout)) == sorted(COMMANDS)


# The placeholder tests use an empty stand-in commands package, so every command is unbuilt
# however many real command modules later cards add (conductor's ruling, after F-01's merge).


def test_f01_unbuilt_command_says_not_built_yet(standin, capsys):
    package, _ = standin
    assert main(["sync"], package=package) == 1
    captured = capsys.readouterr()
    assert "not built yet" in captured.out + captured.err


@pytest.mark.parametrize("name", COMMANDS)
@pytest.mark.parametrize("flag_first", [False, True])
def test_f01_unbuilt_command_json(standin, capsys, name, flag_first):
    package, _ = standin
    argv = ["--json", name] if flag_first else [name, "--json"]
    assert main(argv, package=package) == 1
    out = capsys.readouterr().out
    assert out.count("\n") == 1
    answer = json.loads(out)
    assert answer["ok"] is False
    assert answer["command"] == name
    assert answer["error"]["code"] == "not_built"
    assert "not built yet" in answer["error"]["message"]


def test_f01_usage_error_exits_2(standin, capsys):
    package, _ = standin
    assert main(["trial", "--no-such-flag"], package=package) == 2
    assert main(["no-such-command"], package=package) == 2
    capsys.readouterr()
    assert main(["trial", "--no-such-flag", "--json"], package=package) == 2
    answer = json.loads(capsys.readouterr().out)
    assert answer["ok"] is False and answer["error"]["code"] == "usage"
    assert main(["--json"], package=package) == 2
    out = capsys.readouterr().out
    assert out.count("\n") == 1
    answer = json.loads(out)
    assert answer["ok"] is False and answer["error"]["code"] == "usage"


# --- stand-in commands --------------------------------------------------------------------

_HELLO = '''
import logging
from portraits.cli.__main__ import Command

def _args(parser):
    parser.add_argument("--who", default="world")

def _run(args, ctx_factory):
    logging.getLogger("portraits.standin").info("saying hello to %s", args.who)
    print("a stray print")
    return {"greeting": "hello " + args.who}

COMMAND = Command(name="hello", describe="say hello", add_arguments=_args, run=_run)
'''

_BOOM = '''
from portraits.cli.__main__ import Command

def _run(args, ctx_factory):
    raise ValueError("the dots came out square")

COMMAND = Command(name="boom", describe="fail", add_arguments=lambda p: None, run=_run)
'''

_NEEDS_CTX = '''
from portraits.cli.__main__ import Command

def _run(args, ctx_factory):
    ctx_factory()
    return {}

COMMAND = Command(name="status", describe="needs ctx", add_arguments=lambda p: None, run=_run)
'''


@pytest.fixture
def standin(tmp_path, monkeypatch):
    """A fresh stand-in commands package; returns (package name, its folder)."""
    name = f"standin_cmds_{uuid.uuid4().hex[:8]}"
    folder = tmp_path / name
    folder.mkdir()
    (folder / "__init__.py").write_text("")
    monkeypatch.syspath_prepend(str(tmp_path))
    yield name, folder
    for mod in [m for m in sys.modules if m == name or m.startswith(name + ".")]:
        del sys.modules[mod]


def _add(folder: Path, module: str, source: str) -> None:
    (folder / f"{module}.py").write_text(textwrap.dedent(source))
    import importlib

    importlib.invalidate_caches()


def test_f01_load_commands_picks_up_a_new_module(standin):
    package, folder = standin
    assert load_commands(package) == {}
    _add(folder, "hello", _HELLO)
    _add(folder, "helpers", "X = 1\n")  # no COMMAND: ignored
    assert list(load_commands(package)) == ["hello"]
    _add(folder, "boom", _BOOM)
    assert sorted(load_commands(package)) == ["boom", "hello"]


def test_f01_a_broken_command_module_breaks_only_itself(standin, capsys):
    package, folder = standin
    _add(folder, "hello", _HELLO)
    _add(folder, "sync", "import no_such_module_anywhere\n")
    assert main(["--help"], package=package) == 0
    assert "hello" in capsys.readouterr().out
    assert main(["hello", "--json"], package=package) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True
    assert main(["sync", "--json"], package=package) == 1
    captured = capsys.readouterr()
    answer = json.loads(captured.out)
    assert answer["ok"] is False and answer["command"] == "sync"
    assert answer["error"]["code"] == "error"
    assert "ModuleNotFoundError" in answer["error"]["message"]
    assert "Traceback" not in captured.out + captured.err


def test_f01_broken_command_answers_its_load_error_whatever_the_arguments(standin, capsys):
    package, folder = standin
    _add(folder, "doctor", "raise RuntimeError('half-written doctor')\n")
    _add(folder, "widget", "import no_such_module_anywhere\n")
    assert main(["doctor", "--help"], package=package) == 0
    assert "--network" in capsys.readouterr().out
    for argv in (["doctor", "--network", "--json"], ["doctor", "--bogus", "--json"],
                 ["widget", "--any", "thing", "--json"]):
        assert main(argv, package=package) == 1, argv
        answer = json.loads(capsys.readouterr().out)
        assert answer["ok"] is False and answer["command"] == argv[0]
        assert answer["error"]["code"] == "error"
        assert "could not be loaded" in answer["error"]["message"]
    assert main(["doctor", "--bogus"], package=package) == 1
    assert "half-written doctor" in capsys.readouterr().err


def test_f01_real_commands_package_loads():
    commands = load_commands()
    assert isinstance(commands, dict)
    assert [n for n, c in commands.items() if c.load_error] == []


def test_f01_module_replaces_the_placeholder_and_gets_the_ctx_factory(standin, capsys,
                                                                      tmp_path):
    # Ruling 2026-12-12 (Neon 5.1): with no ctx_factory, the frame's default is the live
    # context (portraits.context.open_ctx), built from the environment, never not_built.
    package, folder = standin
    _add(folder, "status", textwrap.dedent('''
        from portraits.cli.__main__ import Command

        def _run(args, ctx_factory):
            ctx = ctx_factory()
            if not hasattr(ctx, "paths"):  # a caller's own stand-in context
                return {}
            return {"ctx": type(ctx).__module__ + "." + type(ctx).__name__,
                    "db": str(ctx.paths.db)}

        COMMAND = Command(name="status", describe="needs ctx", add_arguments=lambda p: None,
                          run=_run)
    '''))
    code = main(["status", "--json"], package=package)
    answer = json.loads(capsys.readouterr().out)
    assert answer["command"] == "status"
    assert answer.get("error", {}).get("code") != "not_built", answer
    assert code == 0, answer
    assert answer["result"] == {"ctx": "portraits.context.Ctx",
                                "db": str(tmp_path / "portraits.db")}
    assert main(["status", "--json"], package=package, ctx_factory=lambda: object()) == 0
    assert json.loads(capsys.readouterr().out) == {"ok": True, "command": "status", "result": {}}


def test_f01_json_answer_on_stdout_logs_on_stderr(standin, capsys):
    package, folder = standin
    _add(folder, "hello", _HELLO)
    assert main(["hello", "--who", "Emma", "--json"], package=package) == 0
    captured = capsys.readouterr()
    assert captured.out.count("\n") == 1
    assert json.loads(captured.out) == {
        "ok": True, "command": "hello", "result": {"greeting": "hello Emma"},
    }
    assert "saying hello to Emma" in captured.err
    assert "a stray print" in captured.err


def test_f01_raising_command_answers_without_a_traceback(standin, capsys):
    package, folder = standin
    _add(folder, "boom", _BOOM)
    assert main(["boom", "--json"], package=package) == 1
    captured = capsys.readouterr()
    answer = json.loads(captured.out)
    assert answer["ok"] is False
    assert answer["command"] == "boom"
    assert answer["error"]["type"] == "ValueError"
    assert "ValueError" in answer["error"]["message"]
    assert "the dots came out square" in answer["error"]["message"]
    assert "Traceback" not in captured.out + captured.err
    assert main(["boom"], package=package) == 1
    captured = capsys.readouterr()
    assert "ValueError" in captured.err and "Traceback" not in captured.out + captured.err
