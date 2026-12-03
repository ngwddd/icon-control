"""Launch supported browsers with temporary profiles and per-session routing."""
from __future__ import annotations

BROWSER_ENGINES = ("chromium", "chrome", "msedge", "firefox", "webkit")


async def launch_browser(playwright, engine, proxy=None):
    options = {"headless": True}
    if proxy is not None:
        options["proxy"] = proxy
    if engine in ("firefox", "webkit"):
        if engine == "firefox":
            options["firefox_user_prefs"] = {
                "network.proxy.allow_hijacking_localhost": True,
                "media.peerconnection.enabled": False,
            }
        if proxy is not None:
            options["proxy"] = {key: value for key, value in proxy.items() if key != "bypass"}
        return await getattr(playwright, engine).launch(**options)

    options["chromium_sandbox"] = True
    options["args"] = ["--disable-quic", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp"]
    if engine != "chromium":
        options["channel"] = engine
    return await playwright.chromium.launch(**options)
