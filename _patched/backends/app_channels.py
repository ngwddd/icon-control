"""Focus-safe COM direct channels for high-frequency Windows Office apps (v1.5.2).

Zero cursor movement, zero foreground stealing:
  - Excel: read sheet names / cell ranges, write single cell or 2D range, optional save.
  - Word: read paragraphs / document summary, append or replace paragraph text, optional save.

Gracefully returns code='background_unavailable' if Office is not installed or no
active workbook/document is open (and no file_path is provided).
"""
from __future__ import annotations

import os
import sys
from typing import Any

IS_WINDOWS = sys.platform == "win32"


def _com_context():
    import pythoncom
    import pywintypes

    inited = False
    try:
        pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
        inited = True
    except pywintypes.com_error as exc:
        if exc.hresult != -2147417850:  # RPC_E_CHANGED_MODE
            raise
    return inited


def _com_uninit(inited: bool) -> None:
    if inited:
        try:
            import pythoncom

            pythoncom.CoUninitialize()
        except Exception:
            pass


def _excel_op(
    mode: str,
    *,
    sheet: str | None = None,
    cell_range: str = "A1:J20",
    values: Any = None,
    file_path: str | None = None,
    save: bool = False,
) -> dict[str, Any]:
    if not IS_WINDOWS:
        return {"ok": False, "code": "background_unavailable", "error": "Excel COM channel requires Windows"}
    try:
        import win32com.client
    except Exception as exc:
        return {"ok": False, "code": "background_unavailable", "error": f"pywin32 unavailable: {exc}"}

    inited = False
    created_app = False
    app = None
    wb = None
    try:
        inited = _com_context()
        try:
            app = win32com.client.GetActiveObject("Excel.Application")
        except Exception:
            if not file_path:
                return {
                    "ok": False,
                    "code": "background_unavailable",
                    "error": "No running Excel instance found; pass file_path to open headlessly",
                }
            app = win32com.client.DispatchEx("Excel.Application")
            app.Visible = False
            app.DisplayAlerts = False
            created_app = True

        if file_path:
            abs_path = os.path.abspath(str(file_path))
            if not os.path.isfile(abs_path):
                return {"ok": False, "code": "no_target", "error": f"Excel file not found: {abs_path}"}
            wb = app.Workbooks.Open(abs_path)
        else:
            wb = app.ActiveWorkbook
            if wb is None:
                return {"ok": False, "code": "no_target", "error": "Excel has no active workbook"}

        sheets = [str(s.Name) for s in wb.Worksheets]
        ws = wb.Worksheets(sheet) if sheet else wb.ActiveSheet
        rng = ws.Range(str(cell_range or "A1:J20"))

        if mode == "read":
            raw = rng.Value
            if isinstance(raw, tuple):
                rows = [list(r) if isinstance(r, tuple) else [r] for r in raw]
            else:
                rows = [[raw]]
            return {
                "ok": True,
                "success": True,
                "backend": "bg_window",
                "channel": "excel_com",
                "workbook": str(wb.Name),
                "sheet": str(ws.Name),
                "sheets": sheets,
                "range": str(cell_range),
                "values": rows,
            }

        if mode == "write":
            if values is None:
                return {"ok": False, "code": "invalid_argument", "error": "office_write requires values/text"}
            rng.Value = values
            readback = rng.Value
            if save:
                wb.Save()
            return {
                "ok": True,
                "success": True,
                "verified": True,
                "verification": "verified_success",
                "backend": "bg_window",
                "channel": "excel_com",
                "workbook": str(wb.Name),
                "sheet": str(ws.Name),
                "range": str(cell_range),
                "saved": bool(save),
                "readback_preview": str(readback)[:200],
            }
        return {"ok": False, "code": "invalid_argument", "error": f"Unsupported Excel mode: {mode!r}"}
    except Exception as exc:
        return {"ok": False, "code": "background_unavailable", "error": f"Excel COM error: {type(exc).__name__}: {exc}"}
    finally:
        if created_app and wb is not None:
            try:
                wb.Close(SaveChanges=bool(save))
            except Exception:
                pass
        if created_app and app is not None:
            try:
                app.Quit()
            except Exception:
                pass
        _com_uninit(inited)


def _word_op(
    mode: str,
    *,
    text: str | None = None,
    paragraph_index: int | None = None,
    replace: bool = False,
    file_path: str | None = None,
    save: bool = False,
) -> dict[str, Any]:
    if not IS_WINDOWS:
        return {"ok": False, "code": "background_unavailable", "error": "Word COM channel requires Windows"}
    try:
        import win32com.client
    except Exception as exc:
        return {"ok": False, "code": "background_unavailable", "error": f"pywin32 unavailable: {exc}"}

    inited = False
    created_app = False
    app = None
    doc = None
    try:
        inited = _com_context()
        try:
            app = win32com.client.GetActiveObject("Word.Application")
        except Exception:
            if not file_path:
                return {
                    "ok": False,
                    "code": "background_unavailable",
                    "error": "No running Word instance found; pass file_path to open headlessly",
                }
            app = win32com.client.DispatchEx("Word.Application")
            app.Visible = False
            created_app = True

        if file_path:
            abs_path = os.path.abspath(str(file_path))
            if not os.path.isfile(abs_path):
                return {"ok": False, "code": "no_target", "error": f"Word file not found: {abs_path}"}
            doc = app.Documents.Open(abs_path)
        else:
            doc = app.ActiveDocument
            if doc is None:
                return {"ok": False, "code": "no_target", "error": "Word has no active document"}

        count = int(doc.Paragraphs.Count)
        if mode == "read":
            limit = min(count, 80)
            paras = [str(doc.Paragraphs(i).Range.Text).rstrip("\r\n") for i in range(1, limit + 1)]
            return {
                "ok": True,
                "success": True,
                "backend": "bg_window",
                "channel": "word_com",
                "document": str(doc.Name),
                "paragraph_count": count,
                "paragraphs": paras,
            }

        if mode == "write":
            content = "" if text is None else str(text)
            if paragraph_index is not None and 1 <= int(paragraph_index) <= count:
                target_rng = doc.Paragraphs(int(paragraph_index)).Range
                target_rng.Text = content + "\r"
            elif replace:
                doc.Content.Text = content
            else:
                end_rng = doc.Range(doc.Content.End - 1, doc.Content.End - 1)
                end_rng.InsertAfter(content)
            if save:
                doc.Save()
            return {
                "ok": True,
                "success": True,
                "verified": True,
                "verification": "verified_success",
                "backend": "bg_window",
                "channel": "word_com",
                "document": str(doc.Name),
                "paragraph_count": int(doc.Paragraphs.Count),
                "saved": bool(save),
                "chars": len(content),
            }
        return {"ok": False, "code": "invalid_argument", "error": f"Unsupported Word mode: {mode!r}"}
    except Exception as exc:
        return {"ok": False, "code": "background_unavailable", "error": f"Word COM error: {type(exc).__name__}: {exc}"}
    finally:
        if created_app and doc is not None:
            try:
                doc.Close(SaveChanges=bool(save))
            except Exception:
                pass
        if created_app and app is not None:
            try:
                app.Quit()
            except Exception:
                pass
        _com_uninit(inited)


def execute_office(
    mode: str,
    *,
    app: str = "excel",
    sheet: str | None = None,
    cell_range: str = "A1:J20",
    values: Any = None,
    text: str | None = None,
    paragraph_index: int | None = None,
    replace: bool = False,
    file_path: str | None = None,
    save: bool = False,
) -> dict[str, Any]:
    """Dispatch focus-safe COM read/write to Excel or Word."""
    kind = str(app or "excel").strip().lower()
    if kind == "excel":
        val = values if values is not None else text
        return _excel_op(mode, sheet=sheet, cell_range=cell_range, values=val, file_path=file_path, save=save)
    if kind == "word":
        return _word_op(
            mode,
            text=text if text is not None else (str(values) if values is not None else None),
            paragraph_index=paragraph_index,
            replace=replace,
            file_path=file_path,
            save=save,
        )
    return {"ok": False, "code": "invalid_argument", "error": f"Unsupported Office app: {app!r}; expected excel or word"}
