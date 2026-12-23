"""COM bridge to Adobe Illustrator and Adobe InDesign.

Orchestration decision (validated in docs/TECHNICAL_ASSESSMENT.md):
  * We drive both applications directly over COM from Python. BridgeTalk is
    not needed and was rejected because both apps are reachable from the same
    Windows session.
  * Illustrator is asked to evaluate a generated runner file with
    ``Application.DoJavaScriptFile``. The runner defines ``AI2ID_CFG`` and
    then calls ``$.evalFile()`` on the real adapter script, so the adapter
    source stays a separate plain .jsx file.
  * InDesign's COM API executes JavaScript through ``Application.DoScript``
    with script language ``1246973031`` (idJavascript). The runner defines
    the same ``AI2ID_CFG`` object and evaluates the adapter file.

Only two things are ever injected into generated runners: a JSON config
object and the adapter path. All values are ASCII-escaped (``ensure_ascii``)
so the runners are safe regardless of the code page ExtendScript assumes.
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

# InDesign ScriptLanguage enum: idScriptLanguage.idJavascript
ID_SCRIPT_LANGUAGE_JAVASCRIPT = 1246973031

ILLUSTRATOR_PROGID = "Illustrator.Application"
INDESIGN_PROGID = "InDesign.Application"


class AdapterError(RuntimeError):
    """Base class for adapter failures with a stable machine code."""

    def __init__(self, message: str, *, code: str = "ADAPTER_ERROR", details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.details = details or {}

    def __str__(self) -> str:
        return str(self.args[0]) if self.args else self.code


class ApplicationUnavailableError(AdapterError):
    """The Adobe application could not be reached over COM."""


class ScriptFailedError(AdapterError):
    """The application was reached but the script failed to run or reported failure."""


def _import_win32():
    try:
        import pythoncom  # type: ignore
        import win32com.client  # type: ignore
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise ApplicationUnavailableError(
            "pywin32 is not installed; Adobe applications cannot be automated from this Python environment.",
            code="PYWIN32_MISSING",
        ) from exc
    return pythoncom, win32com.client


def _describe_com_error(exc: BaseException) -> str:
    """Turn a pywintypes.com_error (or anything) into a readable message."""
    text = str(exc)
    args = getattr(exc, "args", None)
    if args:
        parts = []
        for a in args:
            if isinstance(a, tuple):
                # EXCEPINFO: wCode, source, description, helpFile, helpContext, ...
                desc = a[2] if len(a) > 2 else None
                if desc:
                    parts.append(str(desc).strip())
            elif a is not None and not isinstance(a, int):
                s = str(a).strip()
                if s and s not in parts:
                    parts.append(s)
        if parts:
            return " | ".join(parts)
    return text


def _jpath(p: str | Path) -> str:
    """Path literal safe for use inside generated ExtendScript."""
    return str(Path(p).resolve()).replace("\\", "/")


def _write_runner(runner_path: Path, cfg: dict[str, Any], jsx_path: Path) -> str:
    """Create the tiny bootstrap script and return its text."""
    runner_path.parent.mkdir(parents=True, exist_ok=True)
    code = (
        "var AI2ID_CFG = " + json.dumps(cfg, ensure_ascii=True) + ";\n"
        "var AI2ID_RESULT = $.evalFile(File(" + json.dumps(_jpath(jsx_path)) + "));\n"
        "AI2ID_RESULT;\n"
    )
    runner_path.write_text(code, encoding="ascii")
    return code


class ComApp:
    """Context manager around one Adobe COM application object.

    A COM object belongs to the thread that created it, so create the session
    inside the worker thread that performs the job (the pipeline does this).
    """

    def __init__(self, kind: str, progid: str | None = None) -> None:
        if kind not in ("illustrator", "indesign"):
            raise ValueError(f"Unknown COM application kind: {kind}")
        self.kind = kind
        self.progid = progid or (ILLUSTRATOR_PROGID if kind == "illustrator" else INDESIGN_PROGID)
        self.app: Any = None
        self._pythoncom: Any = None
        self._did_init = False

    # ------------------------------------------------------------------ context
    def __enter__(self) -> "ComApp":
        self._pythoncom, wc = _import_win32()
        try:
            self._pythoncom.CoInitialize()
            self._did_init = True
        except Exception:
            # Already initialised on this thread in a compatible mode.
            self._did_init = False
        t0 = time.perf_counter()
        try:
            try:
                self.app = wc.GetActiveObject(self.progid)
            except Exception:
                self.app = None
            if self.app is None:
                self.app = wc.Dispatch(self.progid)
        except Exception as exc:
            self.__exit__(None, None, None)
            label = "Adobe Illustrator" if self.kind == "illustrator" else "Adobe InDesign"
            raise ApplicationUnavailableError(
                f"Could not connect to {label} via COM ({self.progid}): {_describe_com_error(exc)}",
                code="APPLICATION_UNAVAILABLE",
                details={"progid": self.progid, "application": self.kind},
            ) from exc
        log.debug("Connected to %s (%s) in %.2fs", self.progid, self.kind, time.perf_counter() - t0)
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            self.app = None
        finally:
            if self._did_init and self._pythoncom is not None:
                try:
                    self._pythoncom.CoUninitialize()
                except Exception:
                    pass
            self._did_init = False

    # ------------------------------------------------------------------ calls
    def run_jsx(self, jsx_path: Path, cfg: dict[str, Any], runner_path: Path) -> str:
        """Run an adapter script with the given config; return its string result."""
        if self.app is None:
            raise ApplicationUnavailableError("COM application is not connected.", code="NOT_CONNECTED")
        code = _write_runner(runner_path, cfg, jsx_path)
        t0 = time.perf_counter()
        try:
            if self.kind == "illustrator":
                ret = self.app.DoJavaScriptFile(str(runner_path))
            else:
                ret = self.app.DoScript(code, ID_SCRIPT_LANGUAGE_JAVASCRIPT)
        except Exception as exc:
            raise ScriptFailedError(
                f"{self.kind} script failed: {_describe_com_error(exc)}",
                code="COM_SCRIPT_ERROR",
                details={"application": self.kind, "jsx": str(jsx_path)},
            ) from exc
        log.debug("%s script %s returned %r in %.2fs", self.kind, jsx_path.name, ret, time.perf_counter() - t0)
        return "" if ret is None else str(ret)

    def version(self) -> str:
        try:
            return str(self.app.Version)
        except Exception as exc:
            raise AdapterError(f"Could not read {self.kind} version: {_describe_com_error(exc)}", code="VERSION_FAILED") from exc

    def name(self) -> str:
        try:
            return str(self.app.Name)
        except Exception:
            return "Adobe Illustrator" if self.kind == "illustrator" else "Adobe InDesign"
