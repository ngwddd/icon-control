"""Per-session Chromium proxy for explicitly approved web origins."""
from __future__ import annotations

import asyncio
import base64
from contextlib import asynccontextmanager
import hmac
import ipaddress
import re
import secrets
import socket
from urllib.parse import urlsplit


def web_origin(url):
    if len(url) > 4096 or re.search(r"[\x00-\x20\x7f\\]", url):
        raise ValueError("Invalid web URL")
    parts = urlsplit(url)
    host = parts.hostname
    if not host or parts.username is not None or parts.password is not None:
        raise ValueError("Expected a web URL without embedded credentials")
    port = parts.port if parts.port is not None else (443 if parts.scheme == "https" else 80)
    if port < 1:
        raise ValueError("Invalid web port")
    if parts.scheme == "http" and host == "127.0.0.1":
        return parts.scheme, host, port
    if parts.scheme != "https" or not re.fullmatch(
        r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,62}", host
    ):
        raise ValueError("Use a public HTTPS hostname or an explicit http://127.0.0.1 URL")
    return parts.scheme, host, port


async def open_origin(origin):
    scheme, host, port = origin
    if scheme == "http":
        return await asyncio.open_connection(host, port)
    loop = asyncio.get_running_loop()
    records = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses = list(dict.fromkeys(record[4][0] for record in records))
    public_addresses = [ipaddress.ip_address(address) for address in addresses]
    if not public_addresses or any(not address.is_global or address.is_multicast for address in public_addresses):
        raise ValueError("Approved hostname did not resolve exclusively to public IP addresses")
    for address in addresses:
        try:
            return await asyncio.wait_for(asyncio.open_connection(address, port), timeout=2)
        except (OSError, TimeoutError):
            continue
    raise OSError("Approved origin is unreachable")


async def copy_stream(source, destination):
    while chunk := await source.read(65536):
        destination.write(chunk)
        await destination.drain()
    if destination.can_write_eof():
        destination.write_eof()


async def reply(writer, status, extra=b""):
    writer.write(b"HTTP/1.1 " + status + b"\r\nConnection: close\r\nContent-Length: 0\r\n" + extra + b"\r\n")
    await writer.drain()


class BrowserProxy:
    def __init__(self, origins):
        self.origins = frozenset(origins)
        self.password = secrets.token_urlsafe(32)
        self.auth = b"Basic " + base64.b64encode(f"browser:{self.password}".encode("ascii"))
        self.connections = set()

    @asynccontextmanager
    async def serve(self):
        server = await asyncio.start_server(self.handle, "127.0.0.1", limit=32768)
        port = server.sockets[0].getsockname()[1]
        try:
            async with server:
                yield {"server": f"http://127.0.0.1:{port}", "username": "browser",
                       "password": self.password, "bypass": "<-loopback>"}
        finally:
            pending = tuple(self.connections)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)

    async def handle(self, reader, writer):
        task = asyncio.current_task()
        self.connections.add(task)
        upstream = None
        try:
            async with asyncio.timeout(12):
                raw = await reader.readuntil(b"\r\n\r\n")
                first, *headers = raw[:-4].split(b"\r\n")
                method, target, _ = first.decode("ascii").split(" ")
                fields = [line.split(b":", 1) for line in headers]
                authentication = [value.strip() for name, value in fields
                                  if name.lower() == b"proxy-authorization"]
                if len(authentication) != 1 or not hmac.compare_digest(authentication[0], self.auth):
                    await reply(writer, b"407 Proxy Authentication Required",
                                b'Proxy-Authenticate: Basic realm="Icon Control"\r\n')
                    return
                tunnel = method == "CONNECT"
                if tunnel:
                    if not re.fullmatch(r"[a-zA-Z0-9.-]+:[0-9]{1,5}", target):
                        raise ValueError("Invalid HTTPS proxy target")
                    origin = web_origin(f"https://{target}")
                else:
                    origin = web_origin(target)
                    if origin[0] != "http":
                        raise ValueError("Expected loopback HTTP or a TLS tunnel")
                if origin not in self.origins:
                    await reply(writer, b"403 Forbidden")
                    return
                remote, upstream = await open_origin(origin)
                if tunnel:
                    writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                    await writer.drain()
                else:
                    parts = urlsplit(target)
                    path = parts.path or "/"
                    if parts.query:
                        path += "?" + parts.query
                    ignored = {b"proxy-authorization", b"proxy-connection", b"connection", b"host"}
                    outgoing = [line for line in headers if line.split(b":", 1)[0].lower() not in ignored]
                    outgoing.extend([f"Host: {parts.netloc}".encode("ascii"), b"Connection: close"])
                    upstream.write(b"\r\n".join([f"{method} {path} HTTP/1.1".encode("ascii"),
                                                   *outgoing, b"", b""]))
                    await upstream.drain()
            outgoing_task = asyncio.create_task(copy_stream(reader, upstream))
            incoming_task = asyncio.create_task(copy_stream(remote, writer))
            pipes = (outgoing_task, incoming_task)
            try:
                await asyncio.wait(pipes, return_when=asyncio.FIRST_COMPLETED)
                if outgoing_task.done() and not incoming_task.done():
                    outgoing_task.result()
                    await incoming_task
            finally:
                for pipe in pipes:
                    pipe.cancel()
                await asyncio.gather(*pipes, return_exceptions=True)
        except (ValueError, UnicodeError, OSError, TimeoutError, asyncio.IncompleteReadError,
                asyncio.LimitOverrunError):
            if upstream is None and not writer.is_closing():
                try:
                    await reply(writer, b"502 Bad Gateway")
                except OSError:
                    pass
        finally:
            self.connections.discard(task)
            if upstream is not None:
                upstream.close()
            writer.close()
