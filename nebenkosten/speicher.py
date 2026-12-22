"""Laden, Speichern, neues Jahr anlegen und Belege ablegen."""
from __future__ import annotations

import os
import re
import shutil
from datetime import date, datetime, timedelta
from pathlib import Path

from .modell import ORDNER, ORDNER_BEI_BEDARF, Beleg, Jahr, Regeln, Zaehler
from .rechner import berechne

WURZEL = Path(__file__).resolve().parent.parent
STRUKTUR = Path(__file__).parent / "vorlagen" / "struktur.json"
DATEI = "abrechnung.json"
STAENDE = "Gespeicherte Staende"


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

    # ------------------------------------------------- Jahre anlegen und Stände
    def quelle_fuer(self, jahr: int) -> Jahr | None:
        """Nächstgelegenes gespeichertes Jahr als Quelle für Haus- und Mieterdaten, frühere zuerst."""
        jahre = [y for y in self.jahre() if y != jahr]
        return self.laden(min(jahre, key=lambda y: (abs(y - jahr), y > jahr))) if jahre else None

    def jahr_anlegen(self, jahr: int, stammdaten: Jahr | None = None) -> Jahr:
        """Leeres Jahr: Beträge, Preise und Zählerstände kommen erst mit den Unterlagen."""
        if (self.ordner(jahr) / DATEI).exists():
            raise FileExistsError(f"{jahr} gibt es schon.")
        neu = leeres_jahr(jahr, stammdaten)
        self.speichern(neu)
        return neu

    def neu_beginnen(self, jahr: int) -> Jahr:
        """Eingaben leeren. Der bisherige Stand wird vorher gesichert, Belege bleiben im Ordner."""
        alt = self.laden(jahr)
        self.stand_sichern(alt, "vor Neubeginn")
        neu = leeres_jahr(jahr, alt)
        neu._stand = alt._stand
        self.speichern(neu)
        return neu

    def stand_sichern(self, j: Jahr, zusatz: str = "") -> Path:
        """Zusätzliche Kopie des Jahres, die sich später wieder laden lässt."""
        ordner = self.ordner(j.jahr) / STAENDE
        ordner.mkdir(parents=True, exist_ok=True)
        name = f"{j.jahr}_{datetime.now():%Y-%m-%d_%H-%M-%S}" + (f"_{zusatz}" if zusatz else "")
        ziel = _freier_name(ordner, name + ".json")
        ziel.write_text(j.model_dump_json(indent=2), encoding="utf-8")
        return ziel

    def staende(self, jahr: int) -> list[Path]:
        return sorted((self.ordner(jahr) / STAENDE).glob("*.json"), reverse=True)

    def stand_laden(self, inhalt: str) -> Jahr:
        """Gespeicherten Stand zum aktuellen machen; der bisherige wird vorher gesichert."""
        neu = Jahr.model_validate_json(inhalt)
        if (self.ordner(neu.jahr) / DATEI).exists():
            try:
                alt = self.laden(neu.jahr)
                self.stand_sichern(alt, "vor dem Laden")
                neu._stand = alt._stand
            except ValueError:  # beschädigte Datei: Rohfassung aufheben
                shutil.copy(self.ordner(neu.jahr) / DATEI, self.ordner(neu.jahr) / "abrechnung_beschaedigt.json")
        self.speichern(neu)
        return neu

    def vorjahr_eintragen(self, j: Jahr) -> None:
        """Vergleichswerte aus dem Vorjahr, falls es gespeichert ist. Sie füllen keine Felder aus."""
        vor = self.laden(j.jahr - 1) if j.jahr - 1 in self.jahre() else None
        kosten = berechne(vor).kosten if vor else {}
        for k in j.kosten:
            k.vorjahr = kosten.get(k.id) or None
        for z in j.zaehler:
            alt = next((x for x in vor.zaehler if x.id == z.id), None) if vor else None
            if alt and alt.anfang is not None and alt.ende is not None:
                z.vorjahr_verbrauch = round(alt.ende - alt.anfang, 6)
            else:
                z.vorjahr_verbrauch = None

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


def leeres_jahr(jahr: int, quelle: Jahr | None = None) -> Jahr:
    """Neues Jahr ohne Werte aus Rechnungen und Ablesungen.

    Aus ``quelle`` kommt nur, was in keinem Beleg steht: Haus, Mieter, Kostenarten mit Schlüssel und Rechenregeln.
    """
    neu = Jahr.model_validate_json(STRUKTUR.read_text(encoding="utf-8"))
    neu.jahr = jahr
    if quelle is None:
        return neu
    q = quelle.model_copy(deep=True)
    neu.objekt, neu.regeln, neu.allgemeinstrom_satz, neu.zaehlerdatei = q.objekt, q.regeln, q.allgemeinstrom_satz, q.zaehlerdatei
    spaeter = jahr > q.jahr
    if spaeter:
        for feld, wert in q.objekt_folgejahr.items():
            if feld in type(neu.objekt).model_fields:
                setattr(neu.objekt, feld, wert)
        # Die Sonderregel zum Nachrechnen von 2025 gilt nicht für spätere Jahre
        neu.regeln.prozente_runden = Regeln().prozente_runden
    elif jahr == q.jahr:
        neu.objekt_folgejahr, neu.bemerkung = q.objekt_folgejahr, q.bemerkung
    neu.kosten = q.kosten
    for k in neu.kosten:
        k.betrag = k.rechnungsdatum = k.vorjahr = None
        k.bestaetigt = k.berechnung != "betrag"
        if spaeter:
            k.schluessel, k.schluessel_folgejahr = k.schluessel_folgejahr or k.schluessel, None
    neu.zaehler = [Zaehler(id=z.id, name=z.name, einheit=z.einheit, gruppe=z.gruppe) for z in q.zaehler]
    if jahr == q.jahr:
        neu.mieter = q.mieter
        return neu
    # Wer zum Jahreswechsel dort wohnte, wird übernommen und ist noch zu prüfen
    rand = date(q.jahr, 12, 31) if spaeter else date(q.jahr, 1, 1)
    spiel = timedelta(days=3)  # ein Mietende am 30.12. zählt noch als „wohnt dort“
    neu.mieter = [m for m in q.mieter if m.von - spiel <= rand <= m.bis + spiel]
    for m in neu.mieter:
        m.von, m.bis, m.monate, m.bestaetigt = date(jahr, 1, 1), date(jahr, 12, 31), 12, False
    return neu
