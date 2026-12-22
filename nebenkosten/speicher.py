"""Laden, Speichern, neues Jahr anlegen und Belege ablegen."""
from __future__ import annotations

import os
import re
import shutil
from datetime import date
from pathlib import Path

from .modell import ORDNER, ORDNER_BEI_BEDARF, Beleg, Jahr, Regeln
from .rechner import berechne, endstand

WURZEL = Path(__file__).resolve().parent.parent
ERSTDATEN = WURZEL / "erstdaten"  # eigene Daten, nicht im Repository
BEISPIEL = WURZEL / "beispiel"  # erfundene Daten zum Ausprobieren
DATEI = "abrechnung.json"


class Konflikt(Exception):
    """Die Datei wurde inzwischen an anderer Stelle geändert."""


class Ablage:
    """Ein Ordner je Jahr: <wurzel>/<Jahr>/{abrechnung.json, 01_Grundsteuer, …, Ausgabe}."""

    def __init__(self, wurzel: Path | None = None):
        self.wurzel = Path(wurzel) if wurzel else WURZEL / "Abrechnungen"
        self.wurzel.mkdir(parents=True, exist_ok=True)

    def ordner(self, jahr: int) -> Path:
        return self.wurzel / str(jahr)

    def jahre(self) -> list[int]:
        return sorted(int(p.parent.name) for p in self.wurzel.glob(f"*/{DATEI}") if p.parent.name.isdigit())

    def laden(self, jahr: int) -> Jahr:
        datei = self.ordner(jahr) / DATEI
        stand = datei.stat().st_mtime_ns
        j = Jahr.model_validate_json(datei.read_text(encoding="utf-8"))
        j._stand = stand
        return j

    def pruefe_stand(self, j: Jahr) -> None:
        datei = self.ordner(j.jahr) / DATEI
        if j._stand is not None and datei.exists() and datei.stat().st_mtime_ns != j._stand:
            raise Konflikt(f"{j.jahr} wurde inzwischen an anderer Stelle geändert.")

    def speichern(self, j: Jahr) -> None:
        self.pruefe_stand(j)
        self.ordner_anlegen(j.jahr)
        ziel = self.ordner(j.jahr) / DATEI
        # Erst daneben schreiben, dann tauschen: Ein Absturz zerstört nie die alte Datei.
        tmp = ziel.with_suffix(".tmp")
        tmp.write_text(j.model_dump_json(indent=2), encoding="utf-8")
        os.replace(tmp, ziel)
        j._stand = ziel.stat().st_mtime_ns

    def ordner_anlegen(self, jahr: int) -> None:
        for name in [*ORDNER, "Ausgabe"]:
            (self.ordner(jahr) / name).mkdir(parents=True, exist_ok=True)

    def erstdaten_uebernehmen(self) -> None:
        """Beim allerersten Start: eigene Erstdaten übernehmen, sonst die Beispieldaten."""
        if self.jahre():
            return
        for f in sorted(ERSTDATEN.glob("*.json")) or sorted(BEISPIEL.glob("*.json")):
            self.speichern(Jahr.model_validate_json(f.read_text(encoding="utf-8")))

    # --------------------------------------------------------------- neues Jahr
    def neues_jahr(self, jahr: int) -> Jahr:
        if (self.ordner(jahr) / DATEI).exists():
            raise FileExistsError(f"{jahr} gibt es schon.")
        if jahr - 1 not in self.jahre():
            raise FileNotFoundError(f"Für {jahr} fehlen die Daten von {jahr - 1}.")
        neu = folgejahr(self.laden(jahr - 1))
        self.speichern(neu)
        return neu

    # ------------------------------------------------------------------- Belege
    def beleg_ablegen(self, j: Jahr, original: str, inhalt: bytes, ordner: str) -> Beleg:
        self.pruefe_stand(j)
        ziel_ordner = self.ordner(j.jahr) / ordner
        ziel_ordner.mkdir(parents=True, exist_ok=True)
        ziel = _freier_name(ziel_ordner, sauberer_name(original))
        ziel.write_bytes(inhalt)
        b = Beleg(datei=ziel.name, ordner=ordner, original=original, hinzugefuegt=date.today())
        j.belege.append(b)
        self.speichern(j)
        return b

    def belege_abgleichen(self, j: Jahr) -> int:
        """Dateien erfassen, die von Hand in die Belegordner kopiert wurden. Gibt ihre Anzahl zurück."""
        bekannt = {(b.ordner, b.datei) for b in j.belege}
        neu = 0
        for ordner in [*ORDNER, *ORDNER_BEI_BEDARF]:
            pfad = self.ordner(j.jahr) / ordner
            for f in sorted(pfad.iterdir()) if pfad.is_dir() else []:
                if f.is_file() and (ordner, f.name) not in bekannt and not f.name.startswith(("~$", ".")) and f.name.lower() not in ("desktop.ini", "thumbs.db"):
                    j.belege.append(Beleg(datei=f.name, ordner=ordner, original=f.name, hinzugefuegt=date.today()))
                    neu += 1
        if neu:
            self.speichern(j)
        return neu

    def beleg_verschieben(self, j: Jahr, b: Beleg, ordner: str) -> None:
        """Belege werden nie gelöscht, höchstens nach „alt“ verschoben."""
        self.pruefe_stand(j)
        quelle = self.beleg_pfad(j, b)
        ziel_ordner = self.ordner(j.jahr) / ordner
        ziel_ordner.mkdir(parents=True, exist_ok=True)
        ziel = _freier_name(ziel_ordner, b.datei)
        shutil.move(str(quelle), str(ziel))
        b.ordner, b.datei = ordner, ziel.name
        self.speichern(j)

    def beleg_pfad(self, j: Jahr, b: Beleg) -> Path:
        return self.ordner(j.jahr) / b.ordner / b.datei


def sauberer_name(name: str) -> str:
    name = re.split(r"[\\/]", name)[-1]
    name = re.sub(r'[<>:"|?*\x00-\x1f]', "_", name).strip(" .")
    return name or "Beleg"


def _freier_name(ordner: Path, name: str) -> Path:
    ziel, stamm, endung, n = ordner / name, Path(name).stem, Path(name).suffix, 2
    while ziel.exists():
        ziel, n = ordner / f"{stamm}_{n}{endung}", n + 1
    return ziel


def folgejahr(alt: Jahr) -> Jahr:
    """Neues Jahr mit Vorjahreswerten; alles Übernommene ist als „ungeprüft“ markiert."""
    neu = alt.model_copy(deep=True)
    neu._stand = None
    jahr = alt.jahr + 1
    e = berechne(alt)
    neu.jahr, neu.bemerkung, neu.erstellt_am = jahr, "", None
    for feld, wert in neu.objekt_folgejahr.items():
        setattr(neu.objekt, feld, wert)
    neu.objekt_folgejahr = {}
    neu.belege, neu.zwischenablesungen = [], []
    neu.regeln = alt.regeln.model_copy()
    # Die Sonderregel zum Nachrechnen von 2025 gilt nicht für neue Jahre
    neu.regeln.prozente_runden = Regeln().prozente_runden
    for k in neu.kosten:
        k.vorjahr = e.kosten[k.id]
        k.schluessel = k.schluessel_folgejahr or k.schluessel
        k.schluessel_folgejahr = None
        k.rechnungsdatum = None
        k.bestaetigt = k.berechnung != "betrag"
    for z in neu.zaehler:
        ende = endstand(alt, z.id)
        z.prognose, z.prognose_text = None, ""
        z.vorjahr_verbrauch = round(ende - z.anfang, 6)
        z.anfang, z.ende = (0.0, None) if z.id == "zirkulation" else (ende, None)
    neu.strom.bestaetigt = False
    neu.strom.rechnungsbetrag = None
    neu.strom.bonus = 0
    # Wer am 31.12. noch wohnte, wird übernommen
    neu.mieter = [m for m in neu.mieter if m.bis >= date(alt.jahr, 12, 31)]
    for m in neu.mieter:
        m.von, m.bis, m.monate, m.bestaetigt = date(jahr, 1, 1), date(jahr, 12, 31), 12, False
    return neu
