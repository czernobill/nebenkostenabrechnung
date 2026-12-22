"""Laden, Speichern, neues Jahr anlegen und Belege ablegen."""
from __future__ import annotations

import os
import re
import shutil
from datetime import date, timedelta
from pathlib import Path

from .modell import ORDNER, ORDNER_BEI_BEDARF, Beleg, Jahr, Regeln, Zaehler
from .rechner import berechne

WURZEL = Path(__file__).resolve().parent.parent
STRUKTUR = Path(__file__).parent / "vorlagen" / "struktur.json"
DATEI = "abrechnung.json"
ALTE_STAENDE = "Gespeicherte Staende"  # von früheren Versionen angelegt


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

    def speichern(self, j: Jahr, ueberschreiben: bool = False) -> None:
        if not ueberschreiben:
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

    def loeschen(self, jahr: int) -> None:
        """Gespeichertes Jahr endgültig löschen. Belege und erzeugte Dateien bleiben im Ordner."""
        ordner = self.ordner(jahr)
        for f in [ordner / DATEI, *(ordner / ALTE_STAENDE).glob("*.json")]:
            f.unlink(missing_ok=True)
        # Leere Unterordner aufräumen; rmdir entfernt nie einen Ordner mit Inhalt
        for p in [*(x for x in ordner.iterdir() if x.is_dir()), ordner] if ordner.is_dir() else []:
            if not any(p.iterdir()):
                p.rmdir()

    def dateien_im_ordner(self, jahr: int) -> int:
        return sum(1 for o in [*ORDNER, *ORDNER_BEI_BEDARF, "Ausgabe"] for f in (self.ordner(jahr) / o).glob("*") if f.is_file())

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
        ziel_ordner = self.ordner(j.jahr) / ordner
        ziel_ordner.mkdir(parents=True, exist_ok=True)
        ziel = _freier_name(ziel_ordner, sauberer_name(original))
        ziel.write_bytes(inhalt)
        b = Beleg(datei=ziel.name, ordner=ordner, original=original, hinzugefuegt=date.today())
        j.belege.append(b)
        return b

    def belege_abgleichen(self, j: Jahr) -> int:
        """Belegliste an die Ordner anpassen: neue Dateien erfassen, verschobene wiederfinden. Gibt die Zahl neuer Dateien zurück."""
        bekannt = {(b.ordner, b.datei) for b in j.belege}
        unbekannt = []
        for ordner in [*ORDNER, *ORDNER_BEI_BEDARF]:
            pfad = self.ordner(j.jahr) / ordner
            for f in sorted(pfad.iterdir()) if pfad.is_dir() else []:
                if f.is_file() and (ordner, f.name) not in bekannt and not f.name.startswith(("~$", ".")) and f.name.lower() not in ("desktop.ini", "thumbs.db"):
                    unbekannt.append((ordner, f.name))
        for b in j.belege:
            if not self.beleg_pfad(j, b).exists():
                treffer = next((u for u in unbekannt if u[1] == b.datei), None)
                if treffer:
                    b.ordner = treffer[0]
                    unbekannt.remove(treffer)
        for ordner, name in unbekannt:
            j.belege.append(Beleg(datei=name, ordner=ordner, original=name, hinzugefuegt=date.today()))
        return len(unbekannt)

    def beleg_verschieben(self, j: Jahr, b: Beleg, ordner: str) -> None:
        """Belege werden nie gelöscht, höchstens nach „alt“ verschoben."""
        quelle = self.beleg_pfad(j, b)
        ziel_ordner = self.ordner(j.jahr) / ordner
        ziel_ordner.mkdir(parents=True, exist_ok=True)
        ziel = _freier_name(ziel_ordner, b.datei)
        shutil.move(str(quelle), str(ziel))
        b.ordner, b.datei = ordner, ziel.name

    def beleg_pfad(self, j: Jahr, b: Beleg) -> Path:
        return self.ordner(j.jahr) / b.ordner / b.datei


def _inhalt(j: Jahr) -> str:
    """Vergleichsfassung ohne die Werte, die nur aus dem Vorjahr abgeleitet sind."""
    return j.model_dump_json(exclude={"kosten": {"__all__": {"vorjahr"}}, "zaehler": {"__all__": {"vorjahr_verbrauch"}}})


class Werkbank:
    """Geöffnete Jahre im Arbeitsspeicher. Auf die Festplatte kommt nur, was ausdrücklich gespeichert wird."""

    def __init__(self, ablage: Ablage):
        self.ablage = ablage
        self._offen: dict[int, Jahr] = {}
        self._gespeichert: dict[int, str | None] = {}

    def oeffnen(self, jahr: int) -> Jahr:
        """Bereits geöffnetes Jahr mit allen Änderungen, sonst der gespeicherte Stand."""
        datei = self.ablage.ordner(jahr) / DATEI
        if jahr in self._offen and not self.ungespeichert(jahr) and datei.exists() and datei.stat().st_mtime_ns != self._offen[jahr]._stand:
            self.verwerfen(jahr)  # keine eigenen Änderungen, aber die Datei ist neuer
        if jahr not in self._offen:
            j = self.ablage.laden(jahr)
            self._offen[jahr], self._gespeichert[jahr] = j, _inhalt(j)
        self._vorbereiten(self._offen[jahr])
        return self._offen[jahr]

    def einlegen(self, j: Jahr) -> None:
        """Neues, geleertes oder aus einer Datei geladenes Jahr, das noch nicht gespeichert ist."""
        datei = self.ablage.ordner(j.jahr) / DATEI
        j._stand = datei.stat().st_mtime_ns if datei.exists() else None
        self._vorbereiten(j)
        self._offen[j.jahr], self._gespeichert[j.jahr] = j, None

    def _vorbereiten(self, j: Jahr) -> None:
        self.ablage.belege_abgleichen(j)
        self.ablage.vorjahr_eintragen(j)

    def jahre(self) -> list[int]:
        return sorted({*self.ablage.jahre(), *self._offen})

    def ungespeichert(self, jahr: int) -> bool:
        return jahr in self._offen and _inhalt(self._offen[jahr]) != self._gespeichert[jahr]

    def speichern(self, jahr: int, ueberschreiben: bool = False) -> None:
        self.ablage.speichern(self._offen[jahr], ueberschreiben)
        self._gespeichert[jahr] = _inhalt(self._offen[jahr])

    def verwerfen(self, jahr: int) -> None:
        self._offen.pop(jahr, None)
        self._gespeichert.pop(jahr, None)

    def loeschen(self, jahr: int) -> None:
        self.verwerfen(jahr)
        self.ablage.loeschen(jahr)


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
