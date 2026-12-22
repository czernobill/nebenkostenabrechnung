"""Schnittstelle für die spätere Foto- und PDF-Erkennung.

Noch ohne Funktion: ``AKTIV`` ist None. Für die Umsetzung eine Klasse mit der Methode
``erkenne`` schreiben und hier eintragen. Die Oberfläche zeigt ihre Vorschläge dann beim
Hochladen eines Belegs an; übernommen wird nur, was der Benutzer bestätigt.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .modell import Jahr


@dataclass
class Vorschlag:
    art: str          # "kosten" oder "zaehler"
    ziel: str         # ID der Kostenart oder des Zählers
    wert: float
    sicherheit: float  # 0..1
    fundstelle: str = ""


class Erkenner(Protocol):
    def erkenne(self, datei: Path, ordner: str, jahr: Jahr) -> list[Vorschlag]: ...


AKTIV: Erkenner | None = None


def vorschlaege(datei: Path, ordner: str, jahr: Jahr) -> list[Vorschlag]:
    return AKTIV.erkenne(datei, ordner, jahr) if AKTIV else []


def uebernehmen(jahr: Jahr, v: Vorschlag) -> None:
    if v.art == "zaehler":
        jahr.z(v.ziel).ende = v.wert
        return
    k = next(k for k in jahr.kosten if k.id == v.ziel)
    k.betrag, k.bestaetigt = v.wert, True
