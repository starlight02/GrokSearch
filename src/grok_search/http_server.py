from __future__ import annotations

import os
import socket

from grok_search.server import mcp


def _normalize_path(path: str) -> str:
    if not path.startswith("/"):
        path = "/" + path
    if not path.endswith("/"):
        path = path + "/"
    return path


def _listen(sock: socket.socket, address: tuple) -> socket.socket:
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(address)
    sock.listen(2048)
    sock.set_inheritable(True)
    return sock


def bind_listen_sockets(host: str, port: int) -> list[socket.socket]:
    """Create pre-bound listen sockets for Uvicorn/FastMCP.

    asyncio/uvicorn treat ``host="::"`` as IPv6-only (``IPV6_V6ONLY=1``) even when
    the kernel sysctl defaults to dual-stack. That breaks IPv4 clients inside Docker
    networks (nginx often resolves the service A record first).

    For ``::`` / ``*`` we pre-bind an IPv6 socket with ``IPV6_V6ONLY=0`` so one
    listener accepts both IPv4 and IPv6. On failure we fall back to two sockets.
    """
    if host in ("::", "*"):
        try:
            sock = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
            sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
            return [_listen(sock, ("::", port))]
        except OSError:
            sockets: list[socket.socket] = []
            try:
                sockets.append(_listen(socket.socket(socket.AF_INET, socket.SOCK_STREAM), ("0.0.0.0", port)))
                sock6 = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
                sock6.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
                sockets.append(_listen(sock6, ("::", port)))
            except OSError:
                for s in sockets:
                    s.close()
                raise
            return sockets

    if host in ("0.0.0.0", ""):
        return [_listen(socket.socket(socket.AF_INET, socket.SOCK_STREAM), ("0.0.0.0", port))]

    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    if family == socket.AF_INET6:
        sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
    return [_listen(sock, (host, port))]


def main() -> None:
    host = os.environ.get("MCP_HOST", "::")
    port = int(os.environ.get("MCP_PORT", "8000"))
    path = _normalize_path(os.environ.get("MCP_PATH", "/mcp/"))

    sockets = bind_listen_sockets(host, port)
    try:
        # sockets= is accepted by FastMCP run_http_async and forwarded to Uvicorn.
        mcp.run(transport="http", host=host, port=port, path=path, sockets=sockets)
    finally:
        for sock in sockets:
            try:
                sock.close()
            except OSError:
                pass


if __name__ == "__main__":
    main()
