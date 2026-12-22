"""Pluggable Visual Grounding & Offline Set-of-Mark (SoM) engine (v1.5.2).

Zero-focus-hijack visual targeting for custom-rendered apps and icons:
  1. Offline Set-of-Mark (SoM): fuses UIA controls + WinRT OCR boxes + OpenCV
     visual contours onto an offscreen PrintWindow frame, stamps numbered badges
     [1..N], and caches mark_id -> window client pixel mapping by frame_id.
  2. External Visual Grounders (pluggable, stdlib HTTP, zero extra deps):
     - OpenAI-compatible vision endpoints (UI-TARS / Qwen2.5-VL / Ollama / vLLM / OpenAI)
     - Google Gemini native generateContent vision grounding (0..1000 [ymin,xmin,ymax,xmax])
"""
from __future__ import annotations

import base64
from io import BytesIO
import json
import os
import re
import time
from typing import Any
from urllib import error as urlerror, request as urlrequest

from PIL import Image, ImageDraw

_SOM_CACHE: dict[str, dict[str, Any]] = {}
_SOM_COLORS = {
    "uia": (14, 165, 233),     # sky blue
    "ocr": (16, 185, 129),     # emerald
    "vision": (245, 158, 11),  # amber
}


def _iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    ax1, ay1, aw, ah = a
    bx1, by1, bw, bh = b
    ax2, ay2 = ax1 + aw, ay1 + ah
    bx2, by2 = bx1 + bw, by1 + bh
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0, ix2 - ix1), max(0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    union = aw * ah + bw * bh - inter
    return inter / union if union > 0 else 0.0


def _detect_opencv_boxes(image: Image.Image, max_boxes: int = 32) -> list[dict[str, Any]]:
    """Detect icon/button-like visual regions using OpenCV edge contours."""
    try:
        import cv2
        import numpy as np
    except Exception:
        return []

    w, h = image.size
    if w < 24 or h < 24:
        return []
    arr = np.array(image.convert("RGB"))
    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
    edges = cv2.Canny(gray, 50, 150)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 3))
    closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel)
    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    max_area = w * h * 0.55
    boxes: list[dict[str, Any]] = []
    for cnt in contours:
        x, y, bw, bh = cv2.boundingRect(cnt)
        area = bw * bh
        if bw < 16 or bh < 14 or area > max_area:
            continue
        if bw / max(1, bh) > 18 or bh / max(1, bw) > 12:
            continue
        boxes.append({
            "x": int(x),
            "y": int(y),
            "w": int(bw),
            "h": int(bh),
            "label": "",
            "source": "vision",
        })
    boxes.sort(key=lambda b: (b["y"] // 24, b["x"]))
    return boxes[:max_boxes]


def build_som(
    image: Image.Image,
    *,
    frame_id: str,
    window_rect: tuple[int, int, int, int],
    client_origin: tuple[int, int] | None = None,
    uia_controls: list[dict[str, Any]] | None = None,
    ocr_lines: list[dict[str, Any]] | None = None,
    max_marks: int = 48,
    scale: float = 0.75,
    fmt: str = "jpeg",
    quality: int = 82,
) -> dict[str, Any]:
    """Generate a Set-of-Mark annotated offscreen image and cache mark coordinates."""
    win_x, win_y, win_w, win_h = [int(v) for v in window_rect]
    cli_x, cli_y = client_origin if client_origin is not None else (win_x, win_y)
    candidates: list[dict[str, Any]] = []

    # Priority 1: UIA controls (converted from screen rect to window-local pixels)
    for item in uia_controls or []:
        rect = item.get("rect")
        if not rect or len(rect) != 4:
            continue
        rx, ry, rw, rh = [int(v) for v in rect]
        lx, ly = rx - win_x, ry - win_y
        if rw < 8 or rh < 8 or lx >= win_w or ly >= win_h or (lx + rw) <= 0 or (ly + rh) <= 0:
            continue
        lx = max(0, min(win_w - 1, lx))
        ly = max(0, min(win_h - 1, ly))
        rw = min(rw, win_w - lx)
        rh = min(rh, win_h - ly)
        if rw * rh > win_w * win_h * 0.75:
            continue
        candidates.append({
            "x": lx,
            "y": ly,
            "w": rw,
            "h": rh,
            "label": str(item.get("name") or item.get("type") or "")[:80],
            "type": str(item.get("type") or ""),
            "source": "uia",
        })

    # Priority 2: OCR lines
    for line in ocr_lines or []:
        if not all(k in line for k in ("x", "y", "w", "h")):
            continue
        lx = int(line["x"]) - win_x if int(line["x"]) >= win_x and win_x > 0 else int(line["x"])
        ly = int(line["y"]) - win_y if int(line["y"]) >= win_y and win_y > 0 else int(line["y"])
        rw, rh = int(line["w"]), int(line["h"])
        if rw < 6 or rh < 6 or lx < 0 or ly < 0 or lx >= win_w or ly >= win_h:
            continue
        candidates.append({
            "x": lx,
            "y": ly,
            "w": min(rw, win_w - lx),
            "h": min(rh, win_h - ly),
            "label": str(line.get("text") or "")[:80],
            "source": "ocr",
        })

    # Priority 3: OpenCV visual contours (fills gaps for icon-only / custom surfaces)
    if len(candidates) < max_marks:
        candidates.extend(_detect_opencv_boxes(image, max_boxes=max_marks))

    # Deduplicate overlapping boxes keeping higher-priority sources first
    kept: list[dict[str, Any]] = []
    for cand in candidates:
        box = (cand["x"], cand["y"], cand["w"], cand["h"])
        if any(_iou(box, (k["x"], k["y"], k["w"], k["h"])) > 0.55 for k in kept):
            continue
        kept.append(cand)
        if len(kept) >= max(4, min(80, int(max_marks))):
            break

    annotated = image.convert("RGB").copy()
    draw = ImageDraw.Draw(annotated)
    marks: list[dict[str, Any]] = []
    for idx, item in enumerate(kept, start=1):
        x1, y1 = item["x"], item["y"]
        x2, y2 = min(annotated.width - 1, x1 + item["w"]), min(annotated.height - 1, y1 + item["h"])
        cx_win = x1 + item["w"] // 2
        cy_win = y1 + item["h"] // 2
        # Convert window-surface coordinate to client coordinate for bg_window actions
        cx_cli = (win_x + cx_win) - cli_x
        cy_cli = (win_y + cy_win) - cli_y
        color = _SOM_COLORS.get(item["source"], (56, 189, 248))
        draw.rectangle([x1, y1, x2, y2], outline=color, width=2)
        tag = str(idx)
        badge_w = 10 + 7 * len(tag)
        badge_h = 15
        bx1 = max(0, min(annotated.width - badge_w - 1, x1))
        by1 = max(0, y1 - badge_h if y1 >= badge_h else y1)
        draw.rectangle([bx1, by1, bx1 + badge_w, by1 + badge_h], fill=(15, 23, 42), outline=color, width=1)
        draw.text((bx1 + 4, by1 + 2), tag, fill=(255, 255, 255))
        marks.append({
            "id": idx,
            "source": item["source"],
            "label": item.get("label", ""),
            "type": item.get("type", ""),
            "win_rect": [x1, y1, item["w"], item["h"]],
            "client_center": [int(cx_cli), int(cy_cli)],
        })

    clamped_scale = max(0.25, min(1.0, float(scale)))
    out_img = annotated if clamped_scale >= 0.99 else annotated.resize(
        (max(1, int(annotated.width * clamped_scale)), max(1, int(annotated.height * clamped_scale))),
        Image.Resampling.LANCZOS,
    )
    out_fmt = "png" if str(fmt).lower() == "png" else "jpeg"
    bio = BytesIO()
    if out_fmt == "png":
        out_img.save(bio, format="PNG")
        mime = "image/png"
    else:
        out_img.save(bio, format="JPEG", quality=max(35, min(95, int(quality))))
        mime = "image/jpeg"
    img_bytes = bio.getvalue()

    _SOM_CACHE[frame_id] = {
        "frame_id": frame_id,
        "window_rect": [win_x, win_y, win_w, win_h],
        "marks": {m["id"]: m for m in marks},
        "ts": time.time(),
    }
    if len(_SOM_CACHE) > 64:
        _SOM_CACHE.pop(next(iter(_SOM_CACHE)), None)

    return {
        "frame_id": frame_id,
        "mark_count": len(marks),
        "marks": marks,
        "image_bytes": img_bytes,
        "image_base64": base64.b64encode(img_bytes).decode("ascii"),
        "mime_type": mime,
        "format": out_fmt,
        "image_size": {"w": out_img.width, "h": out_img.height},
        "size_bytes": len(img_bytes),
    }


def resolve_mark(frame_id: str | None, mark_id: int) -> dict[str, Any] | None:
    """Resolve a cached SoM mark_id (or search latest frame if frame_id omitted)."""
    mid = int(mark_id)
    if frame_id:
        entry = _SOM_CACHE.get(str(frame_id))
        return entry["marks"].get(mid) if entry else None
    for key in reversed(list(_SOM_CACHE.keys())):
        mark = _SOM_CACHE[key]["marks"].get(mid)
        if mark:
            return mark
    return None


def _scale_coord(val: float, limit: int, coord_space: str | None = None) -> int:
    if coord_space == "pixel":
        px = val
    elif coord_space == "ratio" or (0.0 <= val <= 1.0 and limit > 10):
        px = val * limit
    elif coord_space == "1000" or (0.0 <= val <= 1000.0 and limit != 1000):
        px = (val / 1000.0) * limit
    else:
        px = val
    return max(0, min(max(0, limit - 1), int(round(px))))


def parse_grounding_response(
    text: str,
    width: int,
    height: int,
    *,
    gemini_box_order: bool = False,
) -> dict[str, Any] | None:
    """Parse common visual grounder outputs (JSON bbox/point, Gemini box_2d, UI-TARS point)."""
    raw = str(text or "").strip()
    if not raw:
        return None

    # Try extracting JSON object or list
    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", raw)
    candidate_text = fenced.group(1).strip() if fenced else raw
    parsed: Any = None
    for snippet in (candidate_text, raw):
        m = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", snippet)
        if not m:
            continue
        try:
            parsed = json.loads(m.group(1))
            break
        except json.JSONDecodeError:
            continue

    if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict):
        parsed = parsed[0]

    if isinstance(parsed, dict):
        space = str(parsed.get("coord_space") or "").strip().lower() or None
        conf = float(parsed.get("confidence", 0.85))
        reason = str(parsed.get("reasoning") or parsed.get("label") or "")

        if "box_2d" in parsed and isinstance(parsed["box_2d"], (list, tuple)) and len(parsed["box_2d"]) == 4:
            ymin, xmin, ymax, xmax = [float(v) for v in parsed["box_2d"]]
            x1 = _scale_coord(xmin, width, space or "1000")
            y1 = _scale_coord(ymin, height, space or "1000")
            x2 = _scale_coord(xmax, width, space or "1000")
            y2 = _scale_coord(ymax, height, space or "1000")
            return {
                "x": (x1 + x2) // 2,
                "y": (y1 + y2) // 2,
                "bbox": [x1, y1, max(1, x2 - x1), max(1, y2 - y1)],
                "confidence": conf,
                "reasoning": reason,
            }

        if "bbox" in parsed and isinstance(parsed["bbox"], (list, tuple)) and len(parsed["bbox"]) == 4:
            a, b, c, d = [float(v) for v in parsed["bbox"]]
            if gemini_box_order:
                ymin, xmin, ymax, xmax = a, b, c, d
            else:
                xmin, ymin, xmax, ymax = a, b, c, d
            x1 = _scale_coord(xmin, width, space or "1000")
            y1 = _scale_coord(ymin, height, space or "1000")
            x2 = _scale_coord(xmax, width, space or "1000")
            y2 = _scale_coord(ymax, height, space or "1000")
            return {
                "x": (x1 + x2) // 2,
                "y": (y1 + y2) // 2,
                "bbox": [x1, y1, max(1, x2 - x1), max(1, y2 - y1)],
                "confidence": conf,
                "reasoning": reason,
            }

        if "point" in parsed and isinstance(parsed["point"], (list, tuple)) and len(parsed["point"]) == 2:
            px, py = [float(v) for v in parsed["point"]]
            return {
                "x": _scale_coord(px, width, space or "1000"),
                "y": _scale_coord(py, height, space or "1000"),
                "bbox": None,
                "confidence": conf,
                "reasoning": reason,
            }

        if "x" in parsed and "y" in parsed:
            px, py = float(parsed["x"]), float(parsed["y"])
            return {
                "x": _scale_coord(px, width, space or "1000"),
                "y": _scale_coord(py, height, space or "1000"),
                "bbox": None,
                "confidence": conf,
                "reasoning": reason,
            }

    # UI-TARS / regex fallback: <point>x y</point> or (x, y)
    m_pt = re.search(r"<point>\s*(\d+(?:\.\d+)?)\s*[,\s]\s*(\d+(?:\.\d+)?)\s*</point>", raw)
    if not m_pt:
        m_pt = re.search(r"\(\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*\)", raw)
    if m_pt:
        px, py = float(m_pt.group(1)), float(m_pt.group(2))
        return {
            "x": _scale_coord(px, width, "1000"),
            "y": _scale_coord(py, height, "1000"),
            "bbox": None,
            "confidence": 0.75,
            "reasoning": "regex_point",
        }
    return None


def grounder_status() -> dict[str, Any]:
    """Report which external visual grounder provider (if any) is configured."""
    explicit = (os.environ.get("ICON_CONTROL_GROUNDER_PROVIDER") or "").strip().lower()
    oa_url = (os.environ.get("ICON_CONTROL_GROUNDER_URL") or "").strip()
    oa_model = (os.environ.get("ICON_CONTROL_GROUNDER_MODEL") or "ui-tars").strip()
    gemini_key = bool((os.environ.get("GEMINI_API_KEY") or "").strip())
    gemini_model = (os.environ.get("ICON_CONTROL_GEMINI_MODEL") or "gemini-2.5-flash").strip()

    active: str | None = None
    if explicit in ("openai", "openai_compat") and oa_url:
        active = "openai_compat"
    elif explicit == "gemini" and gemini_key:
        active = "gemini"
    elif oa_url:
        active = "openai_compat"
    elif gemini_key:
        active = "gemini"

    return {
        "som_offline_available": True,
        "external_provider": active,
        "openai_compat_url": oa_url or None,
        "openai_compat_model": oa_model if oa_url else None,
        "gemini_configured": gemini_key,
        "gemini_model": gemini_model if gemini_key else None,
    }


def locate_visual(
    image_bytes: bytes,
    query: str,
    *,
    width: int,
    height: int,
    mime: str = "image/jpeg",
    provider: str | None = None,
    timeout: float = 20.0,
) -> dict[str, Any]:
    """Locate a UI element described by `query` using the configured visual grounder."""
    q = str(query or "").strip()
    if not q:
        return {"ok": False, "code": "invalid_argument", "error": "visual_query cannot be empty"}

    st = grounder_status()
    chosen = (provider or st.get("external_provider") or "").strip().lower()
    if chosen in ("openai", "openai_compat"):
        base_url = (os.environ.get("ICON_CONTROL_GROUNDER_URL") or "").strip().rstrip("/")
        if not base_url:
            return {"ok": False, "code": "background_unavailable", "error": "ICON_CONTROL_GROUNDER_URL is not set"}
        endpoint = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"
        api_key = (os.environ.get("ICON_CONTROL_GROUNDER_API_KEY") or "").strip()
        model = (os.environ.get("ICON_CONTROL_GROUNDER_MODEL") or "ui-tars").strip()
        b64 = base64.b64encode(image_bytes).decode("ascii")
        payload = {
            "model": model,
            "temperature": 0,
            "messages": [{
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": (
                            f"Locate the UI element: {q!r}. Return ONLY JSON: "
                            '{"x": <0-1000>, "y": <0-1000>, "bbox": [x1,y1,x2,y2], "confidence": 0.0-1.0, "coord_space": "1000"}'
                        ),
                    },
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                ],
            }],
        }
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        req = urlrequest.Request(endpoint, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
        try:
            with urlrequest.urlopen(req, timeout=float(timeout)) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            content = (((data.get("choices") or [{}])[0].get("message") or {}).get("content")) or ""
            hit = parse_grounding_response(str(content), width, height, gemini_box_order=False)
            if not hit:
                return {"ok": False, "code": "no_target", "error": f"Grounder returned unparseable output: {str(content)[:160]}"}
            return {"ok": True, "provider": "openai_compat", "model": model, **hit}
        except urlerror.HTTPError as exc:
            return {"ok": False, "code": "background_unavailable", "error": f"Grounder HTTP {exc.code}: {exc.reason}"}
        except Exception as exc:
            return {"ok": False, "code": "background_unavailable", "error": f"Grounder error: {type(exc).__name__}: {exc}"}

    if chosen == "gemini":
        api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
        if not api_key:
            return {"ok": False, "code": "background_unavailable", "error": "GEMINI_API_KEY is not set"}
        model = (os.environ.get("ICON_CONTROL_GEMINI_MODEL") or "gemini-2.5-flash").strip()
        endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        b64 = base64.b64encode(image_bytes).decode("ascii")
        payload = {
            "contents": [{
                "parts": [
                    {
                        "text": (
                            f"Find the UI element matching {q!r}. Return ONLY JSON with 0-1000 normalized box_2d "
                            '[ymin, xmin, ymax, xmax]: {"box_2d": [ymin, xmin, ymax, xmax], "confidence": 0.9, "label": "..."}'
                        )
                    },
                    {"inline_data": {"mime_type": mime, "data": b64}},
                ]
            }],
            "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
        }
        req = urlrequest.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlrequest.urlopen(req, timeout=float(timeout)) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            parts = (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts")) or []
            text_out = "".join(str(p.get("text") or "") for p in parts)
            hit = parse_grounding_response(text_out, width, height, gemini_box_order=True)
            if not hit:
                return {"ok": False, "code": "no_target", "error": f"Gemini grounder returned no match: {text_out[:160]}"}
            return {"ok": True, "provider": "gemini", "model": model, **hit}
        except urlerror.HTTPError as exc:
            return {"ok": False, "code": "background_unavailable", "error": f"Gemini HTTP {exc.code}: {exc.reason}"}
        except Exception as exc:
            return {"ok": False, "code": "background_unavailable", "error": f"Gemini grounder error: {type(exc).__name__}: {exc}"}

    return {
        "ok": False,
        "code": "background_unavailable",
        "error": "No external visual grounder configured",
        "hint": "Use offline bg_look(mode='som') + bg_act(mark_id=...) or set ICON_CONTROL_GROUNDER_URL / GEMINI_API_KEY",
    }
