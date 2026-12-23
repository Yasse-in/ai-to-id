"""Font identity helpers.

Illustrator reports PostScript-style names (``F37ZagmaArabicTrial-Book``),
family (``F37 Zagma Arabic Trial``) and style (``Book``). InDesign addresses
fonts as ``Family\\tStyle`` (``F37 Zagma Arabic Trial\\tBook``) and also exposes
``postscriptName``. The InDesign adapter resolves fonts by postscript name,
then family+style, then full name; when nothing matches, the font is reported
as missing and never silently substituted by the application.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class FontRef:
    postscript: str
    family: str = ""
    style: str = ""

    @classmethod
    def from_run(cls, attrs: dict) -> "FontRef":
        return cls(
            postscript=str(attrs.get("font") or ""),
            family=str(attrs.get("fontFamily") or ""),
            style=str(attrs.get("fontStyle") or ""),
        )

    @property
    def display(self) -> str:
        if self.family or self.style:
            return f"{self.family} {self.style}".strip()
        return self.postscript

    def key(self) -> str:
        return (self.postscript or f"{self.family}|{self.style}").strip().lower()


def font_requirements_from_runs(runs: list[dict]) -> list[FontRef]:
    """Collect distinct fonts referenced by runs in first-use order."""
    seen: set[str] = set()
    out: list[FontRef] = []
    for run in runs:
        attrs = run.get("attributes") or {}
        ref = FontRef.from_run(attrs)
        k = ref.key()
        if k and k not in seen:
            seen.add(k)
            out.append(ref)
    return out
