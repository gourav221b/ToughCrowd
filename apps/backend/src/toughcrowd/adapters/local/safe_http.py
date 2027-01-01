"""HTTP for addresses typed in by users.

A server that fetches any URL it is given can be tricked into reading private
services on its own network. So for every request we look up the name
ourselves, refuse private answers, and connect to exactly the address we
checked. Looking it up twice would leave a gap for the answer to change.
"""
from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

import httpx

from ..http import BlockedAddress, HttpProblem, HttpResponse

MAX_BYTES = 64 * 1024
# Cloud metadata services. Blocked even when private addresses are allowed.
METADATA = {ipaddress.ip_address("169.254.169.254"), ipaddress.ip_address("fd00:ec2::254")}


def check_address(address: str, *, allow_private: bool) -> None:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if ip in METADATA or ip.is_link_local or ip.is_multicast or ip.is_unspecified:
        raise BlockedAddress("this address is not allowed")
    if not allow_private and not ip.is_global:
        raise BlockedAddress("private and local addresses are not allowed")


class SafeHttp:
    def __init__(self, *, allow_private: bool = False, max_bytes: int = MAX_BYTES) -> None:
        self._allow_private = allow_private
        self._max_bytes = max_bytes
        # No proxies from the environment: they would undo the address check.
        self._client = httpx.AsyncClient(follow_redirects=False, trust_env=False)

    async def close(self) -> None:
        await self._client.aclose()

    async def _resolve(self, host: str, port: int) -> str:
        try:
            found = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except OSError as error:
            raise HttpProblem("the address could not be found", delivered=False) from error
        addresses = [str(item[4][0]) for item in found]
        for address in addresses:  # one bad answer is enough to refuse
            check_address(address, allow_private=self._allow_private)
        return addresses[0]

    async def request(
        self, method: str, url: str, *, headers: Mapping[str, str] | None = None, json: Any = None,
        timeout: float = 30,
    ) -> HttpResponse:
        parts = urlsplit(url)
        if parts.scheme != "https" and not (parts.scheme == "http" and self._allow_private):
            raise BlockedAddress("only https addresses are allowed")
        if not parts.hostname or parts.username or parts.password:
            raise BlockedAddress("the address is not valid")
        port = parts.port or (443 if parts.scheme == "https" else 80)
        address = await self._resolve(parts.hostname, port)
        pinned = httpx.URL(url).copy_with(host=address)
        host_header = parts.hostname if parts.port is None else f"{parts.hostname}:{parts.port}"
        request = self._client.build_request(
            method, pinned, headers={**(headers or {}), "Host": host_header}, json=json, timeout=timeout,
            extensions={"sni_hostname": parts.hostname},
        )
        try:
            response = await self._client.send(request, stream=True)
        except httpx.ConnectError as error:
            raise HttpProblem("the connection was refused", delivered=False) from error
        except httpx.ConnectTimeout as error:
            raise HttpProblem("the connection timed out", delivered=False) from error
        except httpx.TimeoutException as error:
            raise HttpProblem(f"no answer within {timeout:g} seconds", delivered=True) from error
        except httpx.HTTPError as error:
            raise HttpProblem("the connection broke", delivered=True) from error
        try:
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body += chunk
                if len(body) > self._max_bytes:
                    raise HttpProblem(f"the reply was larger than {self._max_bytes // 1024} KB", delivered=True)
        except httpx.HTTPError as error:
            raise HttpProblem("the reply was cut off", delivered=True) from error
        finally:
            await response.aclose()
        return HttpResponse(response.status_code, {k.lower(): v for k, v in response.headers.items()}, body.decode("utf-8", "replace"))
