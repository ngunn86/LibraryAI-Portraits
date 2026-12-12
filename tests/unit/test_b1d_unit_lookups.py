"""B1D builder's unit tests: the offline guard's name lookups, called positionally."""

from __future__ import annotations

import socket

import pytest


def test_b1d_unit_a_positional_passive_lookup_without_a_host_is_allowed():
    # flags is the sixth argument: getaddrinfo(host, port, family, type, proto, flags)
    found = socket.getaddrinfo(None, 0, 0, 0, 0, socket.AI_PASSIVE)
    assert found


def test_b1d_unit_a_positional_proto_is_not_read_as_the_passive_flag(network_refused):
    # proto 17 (UDP) has the AI_PASSIVE bit set; with no flags the lookup is not passive
    assert 17 & socket.AI_PASSIVE
    with pytest.raises(network_refused):
        socket.getaddrinfo(None, 0, 0, 0, 17)
