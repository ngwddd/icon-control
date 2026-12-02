"""Fetch a single explicitly opted-in loopback test document.

The browser itself stays offline. Validate each redirect before issuing another
HTTP request, independently of how Chromium exposes redirects to route hooks.
"""
from __future__ import annotations

from collections.abc import Callable
import re
from urllib.parse import urljoin

import httpx

TEST_PATH = r"/icon-control-test/[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*"
TEST_URL = re.compile(r"(http://127\.0\.0\.1:([1-9][0-9]{3,4}))(" + TEST_PATH + r")")
TEST_HEADER = "X-Icon-Control-Test-Site"
MAX_PATH_LENGTH = 256
MAX_HTML_BYTES = 256 * 1024
MAX_REDIRECTS = 4
REDIRECT_STATUS = {301, 302, 303, 307, 308}


class BrowserRefused(Exception):
    """An error with a stable response code and no caller-supplied text."""


class LocalTestSite:
    def __init__(self, url: str):
        match = TEST_URL.fullmatch(url)
        if (not match or not 1024 <= int(match[2]) <= 65535
                or len(match[3]) > MAX_PATH_LENGTH):
            raise ValueError("Use http://127.0.0.1:<port>/icon-control-test/<page>")
        self.origin, self.path = match[1], match[3]

    async def read(self, path: str, checkpoint: Callable[[], None]) -> tuple[str, str]:
        if len(path) > MAX_PATH_LENGTH or not re.fullmatch(TEST_PATH, path):
            raise BrowserRefused("invalid_browser_path")
        url = self.origin + path
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
            for hop in range(MAX_REDIRECTS + 1):
                checkpoint()
                # Construct the request directly so response cookies are never
                # attached, including on subsequent same-origin redirect hops.
                request = httpx.Request("GET", url, headers={"Accept-Encoding": "identity"})
                response = await client.send(request, stream=True)
                try:
                    if response.headers.get(TEST_HEADER) != "1":
                        raise BrowserRefused("test_site_not_opted_in")
                    if response.status_code in REDIRECT_STATUS:
                        if hop == MAX_REDIRECTS:
                            raise BrowserRefused("redirect_limit")
                        url = self._redirect(url, response.headers.get("Location"))
                        continue
                    mime = response.headers.get("Content-Type", "").partition(";")[0]
                    if (response.status_code != 200 or mime.strip().lower() != "text/html"
                            or response.headers.get("Content-Encoding", "identity") != "identity"):
                        raise BrowserRefused("test_site_response_rejected")
                    body = bytearray()
                    async for chunk in response.aiter_raw():
                        if len(body) + len(chunk) > MAX_HTML_BYTES:
                            raise BrowserRefused("test_document_too_large")
                        body.extend(chunk)
                    return url, body.decode("utf-8")
                finally:
                    await response.aclose()
        raise BrowserRefused("redirect_limit")

    def _redirect(self, url: str, location: str | None) -> str:
        if (not location or "\\" in location
                or any(ord(character) <= 32 or ord(character) >= 127 for character in location)):
            raise BrowserRefused("redirect_rejected")
        destination = urljoin(url, location)
        match = TEST_URL.fullmatch(destination)
        if not match or match[1] != self.origin or len(match[3]) > MAX_PATH_LENGTH:
            raise BrowserRefused("redirect_rejected")
        return destination
