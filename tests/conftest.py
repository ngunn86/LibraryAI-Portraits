"""Test setup for every test: no outbound network, no secrets, paths in the test's own folder.

The socket guard below lives in this Python process only: a subprocess a test starts (a second
pytest, a CLI run) doesn't inherit it. Such a subprocess must get an environment with the proxy
and secret variables stripped (`_PROXIES`, `_SECRETS`); a second pytest run from the repo root
loads this conftest again and so is guarded itself.
"""

from __future__ import annotations

import ipaddress
import os
import socket

import pytest


class NetworkRefused(OSError):
    """Raised when a test tries to reach the network (RUN-06)."""


_SECRETS = ("GITHUB_TOKEN", "LIBRARY_PORTRAITS_KEY", "OPENROUTER_API_KEY", "USER_AGENT_CONTACT")

# A proxy on loopback would let a `loopback` test tunnel out to any host, so none is set.
_PROXIES = tuple(
    v for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "FTP_PROXY")
    for v in (name, name.lower())
)

# Set per test by the autouse fixture below: True only for tests marked `loopback`.
_allow_loopback = False

# The secret and proxy variables removed at configure time, put back at unconfigure.
_removed_env: dict[str, str] = {}

_real = {
    "connect": socket.socket.connect,
    "connect_ex": socket.socket.connect_ex,
    "sendto": socket.socket.sendto,
    "sendmsg": socket.socket.sendmsg,
    "create_connection": socket.create_connection,
    "getaddrinfo": socket.getaddrinfo,
    "gethostbyname": socket.gethostbyname,
    "gethostbyname_ex": socket.gethostbyname_ex,
    "gethostbyaddr": socket.gethostbyaddr,
    "getnameinfo": socket.getnameinfo,
}


def _is_loopback(host) -> bool:
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    if not isinstance(host, str):
        return False
    host = host.split("%", 1)[0]
    if host == "localhost":
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_loopback


def _check(family, address) -> None:
    if family == socket.AF_UNIX:
        return
    host = address[0] if isinstance(address, tuple) and address else address
    if family in (socket.AF_INET, socket.AF_INET6) and _allow_loopback and _is_loopback(host):
        return
    raise NetworkRefused(f"tests run offline: connection to {address!r} refused")


def _connect(self, address):
    _check(self.family, address)
    return _real["connect"](self, address)


def _connect_ex(self, address):
    _check(self.family, address)
    return _real["connect_ex"](self, address)


def _sendto(self, data, *args):
    _check(self.family, args[-1])
    return _real["sendto"](self, data, *args)


def _sendmsg(self, buffers, ancdata=(), flags=0, address=None):
    if address is not None:
        _check(self.family, address)
        return _real["sendmsg"](self, buffers, ancdata, flags, address)
    return _real["sendmsg"](self, buffers, ancdata, flags)


def _create_connection(address, *args, **kwargs):
    if not (_allow_loopback and _is_loopback(address[0])):
        raise NetworkRefused(f"tests run offline: connection to {address!r} refused")
    return _real["create_connection"](address, *args, **kwargs)


def _lookup_allowed(host) -> bool:
    # A name lookup goes to the network (DNS) before any socket opens; even a loopback name is
    # looked up only by a test marked `loopback`.
    return _allow_loopback and _is_loopback(host)


def _getaddrinfo(host, *args, **kwargs):
    # getaddrinfo(host, port, family, type, proto, flags): args starts at port, so flags is args[4]
    flags = kwargs.get("flags", args[4] if len(args) > 4 else 0)
    # No host means a local address: a passive bind (AI_PASSIVE) never asks DNS.
    if host is None and (_allow_loopback or flags & socket.AI_PASSIVE):
        return _real["getaddrinfo"](host, *args, **kwargs)
    if _lookup_allowed(host):
        return _real["getaddrinfo"](host, *args, **kwargs)
    raise NetworkRefused(f"tests run offline: name lookup of {host!r} refused")


def _lookup(name):
    real = _real[name]

    def guarded(host, *args, **kwargs):
        if _lookup_allowed(host):
            return real(host, *args, **kwargs)
        raise NetworkRefused(f"tests run offline: name lookup of {host!r} refused")

    return guarded


def _getnameinfo(sockaddr, flags):
    if _lookup_allowed(sockaddr[0]):
        return _real["getnameinfo"](sockaddr, flags)
    raise NetworkRefused(f"tests run offline: name lookup of {sockaddr!r} refused")


def pytest_configure(config):
    # Installed once for the whole session, so imports at collection time are covered too:
    # no secret or proxy is visible while test modules are imported, and no socket opens.
    for name in _SECRETS + _PROXIES:
        if name in os.environ:
            _removed_env[name] = os.environ.pop(name)
    socket.socket.connect = _connect
    socket.socket.connect_ex = _connect_ex
    socket.socket.sendto = _sendto
    socket.socket.sendmsg = _sendmsg
    socket.create_connection = _create_connection
    socket.getaddrinfo = _getaddrinfo
    socket.gethostbyname = _lookup("gethostbyname")
    socket.gethostbyname_ex = _lookup("gethostbyname_ex")
    socket.gethostbyaddr = _lookup("gethostbyaddr")
    socket.getnameinfo = _getnameinfo


def pytest_unconfigure(config):
    os.environ.update(_removed_env)
    _removed_env.clear()
    for name in ("connect", "connect_ex", "sendto", "sendmsg"):
        setattr(socket.socket, name, _real[name])
    for name in ("create_connection", "getaddrinfo", "gethostbyname", "gethostbyname_ex",
                 "gethostbyaddr", "getnameinfo"):
        setattr(socket, name, _real[name])


@pytest.fixture(autouse=True)
def _offline(request, monkeypatch, tmp_path):
    global _allow_loopback
    _allow_loopback = request.node.get_closest_marker("loopback") is not None
    for name in _SECRETS + _PROXIES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(tmp_path / "missing-env"))
    monkeypatch.setenv("PORTRAITS_LOCAL_SETTINGS", str(tmp_path / "missing-local.toml"))
    monkeypatch.setenv("PORTRAITS_DB", str(tmp_path / "portraits.db"))
    monkeypatch.setenv("PORTRAITS_ARCHIVE", str(tmp_path / "archive"))
    monkeypatch.setenv("PORTRAITS_WORK", str(tmp_path / "work"))
    yield
    _allow_loopback = False


@pytest.fixture
def network_refused() -> type[NetworkRefused]:
    """The exception a test's outbound connection raises, for `pytest.raises`."""
    return NetworkRefused
