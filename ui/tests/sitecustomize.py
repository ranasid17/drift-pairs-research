"""Prevent external network access in the service integration subprocess."""
import socket
import os
from pathlib import Path


def _record():
    Path(os.environ["DRIFT_NETWORK_SPY"]).write_text("external network attempt")

_original_connect = socket.socket.connect
_original_connect_ex = socket.socket.connect_ex
_original_getaddrinfo = socket.getaddrinfo


def _address_allowed(address):
    return isinstance(address, tuple) and address[0] in ('127.0.0.1', '::1')


def _connect(sock, address):
    if not _address_allowed(address):
        _record()
        raise AssertionError('External connection attempted')
    return _original_connect(sock, address)


def _connect_ex(sock, address):
    if not _address_allowed(address):
        _record()
        raise AssertionError('External connection attempted')
    return _original_connect_ex(sock, address)


def _getaddrinfo(host, *args, **kwargs):
    if host not in ('127.0.0.1', '::1', None):
        _record()
        raise AssertionError('External DNS lookup attempted')
    return _original_getaddrinfo(host, *args, **kwargs)


socket.socket.connect = _connect
socket.socket.connect_ex = _connect_ex
socket.getaddrinfo = _getaddrinfo
