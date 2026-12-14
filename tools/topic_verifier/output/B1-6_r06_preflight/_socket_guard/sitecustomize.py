"""R-06 preflight socket guard: any real network attempt raises immediately."""
import socket


def _deny(*args, **kwargs):
    raise RuntimeError("NETWORK_BLOCKED_BY_R06_PREFLIGHT_GUARD")


socket.socket.connect = _deny
socket.socket.connect_ex = _deny
socket.create_connection = _deny
socket.getaddrinfo = _deny
