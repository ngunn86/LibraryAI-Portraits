"""The command frame: `portraits <command> [--json]`, with commands loaded from cli/commands/."""

from __future__ import annotations

import argparse
import contextlib
import importlib
import json
import logging
import os
import pkgutil
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_BUSY = 75  # the worker card or another run holds the lock; try later (F-25 on)

COMMANDS_PACKAGE = "portraits.cli.commands"

CtxFactory = Callable[[], Any]


@dataclass(frozen=True)
class Command:
    """One subcommand. A module in cli/commands/ that defines COMMAND = Command(...) is loaded."""

    name: str
    describe: str
    add_arguments: Callable[[argparse.ArgumentParser], None]
    run: Callable[[argparse.Namespace, CtxFactory], dict]
    load_error: str | None = None  # set only on the stand-in for a module that failed to import


class CommandError(Exception):
    """An expected failure, answered as {"ok": false, "error": {"code": code, ...}}; with a
    `result` (a failed `doctor`'s report, F-22), the answer carries it beside the error."""

    def __init__(self, code: str, message: str, exit_code: int = EXIT_ERROR,
                 result: dict | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.exit_code = exit_code
        self.result = result


class NotBuilt(CommandError):
    """A command (or a part it needs) that no card has built yet."""

    def __init__(self, what: str):
        super().__init__("not_built", f"{what}: not built yet")


class _UsageError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    # Raise instead of printing and exiting, so main() can answer in JSON and return 2.
    def error(self, message: str):
        raise _UsageError(f"{self.prog}: {message}")


def _no_arguments(parser: argparse.ArgumentParser) -> None:
    pass


def _placeholder(name: str, describe: str, add_arguments=_no_arguments) -> Command:
    def run(args: argparse.Namespace, ctx_factory: CtxFactory) -> dict:
        raise NotBuilt(f"portraits {name}")

    return Command(name=name, describe=describe, add_arguments=add_arguments, run=run)


def _trial_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--examples", action="store_true", help="run on the examples only")


def _doctor_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--network", action="store_true", help="also check the network")


# The tool's commands (RUN-05). Each is a placeholder until its card adds a module with COMMAND.
PLACEHOLDERS: dict[str, Command] = {
    c.name: c
    for c in (
        _placeholder("sync", "read the teacher list"),
        _placeholder("survey", "survey the sources' coverage"),
        _placeholder("run", "make portraits"),
        _placeholder("trial", "run the recipe trial", _trial_arguments),
        _placeholder("deliver", "make delivery packages"),
        _placeholder("poll", "fetch the library's decisions"),
        _placeholder("status", "show where things stand"),
        _placeholder("doctor", "check the install", _doctor_arguments),
    )
}


def _broken(name: str, error: Exception) -> Command:
    # A command module that fails to import answers with its error when called, so the other
    # commands and --help keep working.
    message = f"portraits {name} could not be loaded: {type(error).__name__}: {error}"

    def run(args: argparse.Namespace, ctx_factory: CtxFactory) -> dict:
        raise CommandError("error", message)

    # Keep the placeholder's flags, so `--help` still shows them; any other arguments are
    # answered with the load error in main(), not a usage error.
    placeholder = PLACEHOLDERS.get(name)
    add_arguments = placeholder.add_arguments if placeholder else _no_arguments
    return Command(name=name, describe="(could not be loaded)", add_arguments=add_arguments,
                   run=run, load_error=message)


def load_commands(package: str = COMMANDS_PACKAGE) -> dict[str, Command]:
    """Import every module in `package` and return the COMMAND each defines, by name.

    A module that fails to import is returned under its module name as a command that answers
    with the import error.
    """
    pkg = importlib.import_module(package)
    found: dict[str, Command] = {}
    for info in sorted(pkgutil.iter_modules(pkg.__path__), key=lambda i: i.name):
        try:
            module = importlib.import_module(f"{package}.{info.name}")
        except Exception as e:  # noqa: BLE001 - one broken command mustn't break the others
            # Registered under its module name: by convention cli/commands/<name>.py is <name>.
            found.setdefault(info.name, _broken(info.name, e))
            continue
        command = getattr(module, "COMMAND", None)
        if command is None:
            continue
        if command.name in found:
            raise ValueError(f"two modules in {package} define the command {command.name!r}")
        found[command.name] = command
    return found


def not_built_ctx() -> Any:
    """A context factory that refuses: the command answers `not_built`."""
    raise NotBuilt("the context")


# Commands that only read: their live context opens the database read-only, applies no
# migration and makes no file or folder (RUN-12, RUN-14; Neon 5.1).
READ_ONLY_COMMANDS = frozenset({"status", "doctor"})


class _LiveContexts:
    """The default context factory: `open_ctx` for one command, read-only for status and
    doctor; `close()` closes every context it opened."""

    def __init__(self, read_only: bool) -> None:
        self.read_only = read_only
        self.opened: list[Any] = []

    def __call__(self) -> Any:
        from portraits.context import open_ctx

        ctx = open_ctx(read_only=self.read_only)
        self.opened.append(ctx)
        return ctx

    def close(self) -> None:
        for ctx in reversed(self.opened):
            try:
                ctx.close()
            except Exception as e:  # noqa: BLE001 - the command's answer stands
                logging.getLogger("portraits").warning(
                    "closing the context failed: %s", _scrub(f"{type(e).__name__}: {e}"))
        self.opened.clear()


def _secrets_file() -> Path | None:
    """The secrets file as `load_settings` finds it: $PORTRAITS_ENV_FILE, else `paths.env_file`
    from the local settings file; None (the default file) when the settings can't be read."""
    import copy

    from portraits import config

    try:
        data = copy.deepcopy(config._COMMITTED)
        config._apply_local(data, config._local_file(None))
        env_file = os.environ.get("PORTRAITS_ENV_FILE") or data["paths"]["env_file"]
    except Exception:  # noqa: BLE001 - a broken settings file still leaves the default to mask
        return None
    return Path(env_file) if isinstance(env_file, str) and env_file else None


def _scrub(text: str) -> str:
    """`text` with every secret the secrets file holds masked (IN-11): errors can quote them."""
    try:
        from portraits.config import SECRET_NAMES, read_env

        env = read_env(_secrets_file())
        values = [v for v in (env.get(n) for n in SECRET_NAMES) if v]
    except Exception:  # noqa: BLE001 - an unreadable secrets file holds nothing to mask here
        return text
    for value in sorted(values, key=len, reverse=True):
        text = text.replace(value, "[secret]")
    return text


def emit(result: dict, as_json: bool) -> None:
    """Print a command's answer: one JSON object on stdout, or plain text."""
    if as_json:
        sys.stdout.write(json.dumps(result, ensure_ascii=False, default=str) + "\n")
        sys.stdout.flush()
    elif result.get("ok"):
        body = result.get("result") or {}
        if body:
            print(json.dumps(body, indent=2, ensure_ascii=False, default=str))
    else:
        print(result["error"]["message"], file=sys.stderr)


def _build_parser(commands: dict[str, Command]) -> argparse.ArgumentParser:
    # --json is accepted before or after the command; the subparsers' default is SUPPRESS so a
    # flag given before the command isn't overwritten.
    json_flag = _Parser(add_help=False)
    json_flag.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                           help="answer with one JSON object on stdout; logs go to stderr")
    parser = _Parser(prog="portraits", description="Nexus Portraits")
    parser.add_argument("--json", action="store_true", default=False,
                        help="answer with one JSON object on stdout; logs go to stderr")
    sub = parser.add_subparsers(dest="command", metavar="{" + ",".join(commands) + "}")
    for command in commands.values():
        p = sub.add_parser(command.name, help=command.describe, description=command.describe,
                           parents=[json_flag])
        command.add_arguments(p)
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    package: str = COMMANDS_PACKAGE,
    ctx_factory: CtxFactory | None = None,
) -> int:
    """Run one command and return its exit code.

    With no `ctx_factory`, the command gets the live context (`open_ctx`), closed once the
    command has answered; a caller's own factory's contexts stay the caller's."""
    argv = list(sys.argv[1:] if argv is None else argv)
    commands = {**PLACEHOLDERS, **load_commands(package)}
    parser = _build_parser(commands)
    as_json = "--json" in argv

    try:
        args = parser.parse_args(argv)
    except SystemExit as stop:  # --help
        return int(stop.code or 0)
    except _UsageError as e:
        name = next((a for a in argv if a in commands), None)
        broken = commands[name].load_error if name else None
        if broken:  # the import error is the real problem, not the arguments
            emit({"ok": False, "command": name,
                  "error": {"code": "error", "message": _scrub(broken)}}, as_json)
            return EXIT_ERROR
        if as_json:
            emit({"ok": False, "command": name,
                  "error": {"code": "usage", "message": str(e)}}, True)
        else:
            parser.print_usage(sys.stderr)
            print(str(e), file=sys.stderr)
        return EXIT_USAGE
    if args.command is None:
        if args.json:
            emit({"ok": False, "command": None,
                  "error": {"code": "usage", "message": "portraits: no command given"}}, True)
        else:
            parser.print_help(sys.stderr)
        return EXIT_USAGE

    as_json = args.json
    command = commands[args.command]
    log = logging.getLogger("portraits")
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    log.addHandler(handler)
    if log.level == logging.NOTSET:
        log.setLevel(logging.INFO)
    live = None
    if ctx_factory is None:
        live = ctx_factory = _LiveContexts(read_only=command.name in READ_ONLY_COMMANDS)
    try:
        # Anything a command prints goes to stderr, so stdout holds only the answer.
        with contextlib.redirect_stdout(sys.stderr):
            result = command.run(args, ctx_factory)
        answer = {"ok": True, "command": command.name, "result": result or {}}
        code = EXIT_OK
    except CommandError as e:
        answer = {"ok": False, "command": command.name,
                  "error": {"code": e.code, "message": _scrub(e.message)}}
        if e.result is not None:
            answer["result"] = e.result
        code = e.exit_code
    except Exception as e:  # noqa: BLE001 - every failure is answered, never a traceback
        kind = type(e).__name__
        message = _scrub(f"{kind}: {e}")
        log.error("%s failed: %s", command.name, message)
        answer = {"ok": False, "command": command.name,
                  "error": {"code": "error", "type": kind, "message": message}}
        code = EXIT_ERROR
    finally:
        if live is not None:
            live.close()
        log.removeHandler(handler)
    emit(answer, as_json)
    return code


if __name__ == "__main__":
    sys.exit(main())
