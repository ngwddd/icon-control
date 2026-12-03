"""Compact, reference-bound interaction with the Chromium accessibility tree."""
from __future__ import annotations

import asyncio
from contextlib import suppress
import json
import re
import time

from computer_mcp.browser_session import BrowserRefused


REF_PATTERN = r"(?:f[0-9]+)?e[0-9]+"
METADATA = re.compile(r"(?P<name>.*?)(?P<props>(?: \[[^\]\n]+\])+)$")
REF = re.compile(r" \[ref=(" + REF_PATTERN + r")\]")
EDITABLE_ROLES = {"textbox", "searchbox", "combobox", "spinbutton"}
ACTION_ROLES = EDITABLE_ROLES | {
    "button", "link", "checkbox", "radio", "switch", "option", "tab", "treeitem",
    "menuitem", "menuitemcheckbox", "menuitemradio", "slider",
}
MAX_SNAPSHOT_SIZE = 500_000
MAX_CONTROLS = 80
NAME_DECODER = json.JSONDecoder()
WEBKIT_ACTIVATE = """element => {
    if (!element.isConnected || element.matches(':disabled') ||
        element.closest('[inert], [aria-disabled="true"]')) return false;
    const style = getComputedStyle(element);
    if (!element.getClientRects().length || style.visibility !== 'visible') return false;
    element.click();
    return true;
}"""


def controls_from_snapshot(snapshot, query):
    import yaml

    if len(snapshot) > MAX_SNAPSHOT_SIZE:
        raise BrowserRefused("snapshot_too_large")
    try:
        nodes = yaml.safe_load(snapshot) or []
    except yaml.YAMLError as exc:
        raise BrowserRefused("snapshot_unavailable") from exc
    if not isinstance(nodes, list):
        raise BrowserRefused("snapshot_unavailable")
    pending = list(reversed(nodes))
    traversed = {id(nodes)}
    controls = {}
    truncated = False
    while pending:
        node = pending.pop()
        if isinstance(node, dict) and node:
            label, children = next(iter(node.items()))
            if isinstance(children, list) and id(children) not in traversed:
                traversed.add(id(children))
                pending.extend(reversed(children))
        elif isinstance(node, str):
            label = node
        else:
            continue
        if not isinstance(label, str):
            continue
        role, _, description = label.partition(" ")
        if role not in ACTION_ROLES:
            continue
        match = METADATA.fullmatch(" " + description)
        if match is None:
            continue
        props = match["props"]
        ref = REF.search(props)
        if ref is None:
            continue
        encoded_name = match["name"].strip()
        name = ""
        if encoded_name.startswith('"'):
            try:
                name, _ = NAME_DECODER.raw_decode(encoded_name)
            except ValueError:
                continue
        if query and query not in f"{role} {name}".casefold():
            continue
        if len(controls) == MAX_CONTROLS:
            truncated = True
            break
        ref = ref[1]
        controls[ref] = {"ref": ref, "role": role, "name": name[:240],
                         "disabled": " [disabled]" in props}
    return controls, truncated


async def act_on_control(session, name, args, controls, receipt):
    from playwright.async_api import Error

    ref = args["ref"]
    control = controls.get(ref)
    if control is None:
        raise BrowserRefused("unknown_ref")
    if control["disabled"]:
        raise BrowserRefused("control_disabled")
    filling = name == "browser_fill_ref"
    if filling and control["role"] not in EDITABLE_ROLES:
        raise BrowserRefused("control_not_editable")

    revision = session.revision
    target = None
    try:
        try:
            target = await session.page.get_by_ref(ref).element_handle(timeout=900)
            frame = await target.owner_frame()
            if frame is None or not session.allowed(frame.url):
                raise BrowserRefused("stale_ref")
            if filling and not await target.is_editable():
                raise BrowserRefused("control_not_editable")
            box = await target.bounding_box()
        except Error as exc:
            raise BrowserRefused(session.reason or "stale_ref") from exc
        session.checkpoint()
        if session.revision != revision:
            raise BrowserRefused("stale_ref")

        try:
            if box is not None:
                viewport = session.page.viewport_size
                x, y = (round(box[axis] + box[extent] / 2)
                        for axis, extent in (("x", "width"), ("y", "height")))
                if 0 <= x < viewport["width"] and 0 <= y < viewport["height"]:
                    session.pointer = (x, y)
            if filling:
                await receipt.dispatch(target.fill, args["text"], timeout=2500)
            elif session.engine == "webkit":
                # WebKit's ARIA-ref handles cannot complete Playwright's stable-position
                # check. Activate the exact connected DOM node in its own document.
                if not await receipt.dispatch(target.evaluate, WEBKIT_ACTIVATE):
                    receipt.executed = False
                    raise BrowserRefused("control_unavailable")
            else:
                await receipt.dispatch(target.click, timeout=2500, no_wait_after=True)
        except Error:
            return receipt.failure(session.reason or "control_action_unconfirmed")
        session.checkpoint()
        outcome = "executed_unverified"
        if filling and session.revision == revision:
            with suppress(Error):
                value = await target.evaluate("(el) => el.isConnected ? (el.value ?? el.innerText) : null")
                if value == args["text"]:
                    outcome = "verified"
        session.checkpoint()
        return {**session.status(outcome), "ref": ref, "action_executed": receipt.executed}
    finally:
        if target is not None:
            with suppress(Error):
                await target.dispose()


async def wait_for_text(session, args):
    from playwright.async_api import Error

    expect_visible = args["state"] == "visible"
    deadline = time.monotonic() + args["timeout_ms"] / 1000
    locator = session.page.get_by_text(args["text"], exact=True)
    while True:
        session.checkpoint()
        revision = session.revision
        try:
            matches = await locator.all()
            visible = any(await asyncio.gather(*(match.is_visible() for match in matches[:40])))
        except Error:
            session.checkpoint()
            visible = None
        session.checkpoint()
        if revision == session.revision and visible == expect_visible and (visible or len(matches) <= 40):
            return {**session.status(), "state": args["state"], "matched": True}
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return {**session.status("inconclusive"), "state": args["state"], "matched": False}
        await asyncio.sleep(min(remaining, 0.1))
