"""Rechnungen lokal auslesen: PDF-Text plus feste Regeln je Absender. Es verlässt nichts den Rechner.

Neuer Absender: Funktion ``_name(text) -> Dokument | None`` schreiben und in ``LESER`` eintragen.
Scans und Fotos enthalten keinen Text und werden als „nicht erkannt“ gemeldet.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import date

from pypdf import PdfReader

from .format import datum, euro, lies_zahl, runde, zahl
from .modell import Beleg, Jahr

B = r"(-?\d{1,3}(?:\.\d{3})*,\d{2})"  # Betrag 1.234,56
D = r"(\d{2}\.\d{2}\.(?:\d{4}|\d{2}))"
MONATE = ["januar", "februar", "märz", "april", "mai", "juni", "juli", "august", "september", "oktober", "november", "dezember"]


@dataclass
class Wert:
    ziel: str  # "kosten:<id>" oder "strom:<feld>"
    name: str
    wert: float
    fundstelle: str
    einheit: str = "€"


@dataclass
class Dokument:
    typ: str
    aussteller: str
    ordner: str
    datum: date | None = None
    nummer: str = ""
    von: date | None = None
    bis: date | None = None
    korrektur: bool = False
    werte: list[Wert] = field(default_factory=list)
    pruefungen: list[tuple[bool, str]] = field(default_factory=list)
    hinweise: list[str] = field(default_factory=list)
    werte_je_jahr: dict[int, list[Wert]] = field(default_factory=dict)  # Kontoauszug über mehrere Jahre
    raten: dict[int, list[tuple[date, float]]] = field(default_factory=dict)

    def fuer_jahr(self, jahr: int) -> list[Wert]:
        if self.werte_je_jahr:
            return self.werte_je_jahr.get(jahr, [])
        return self.werte if self.jahr in (None, jahr) else []

    @property
    def jahr(self) -> int | None:
        return self.bis.year if self.bis else self.datum.year if self.datum else None

    @property
    def zeitraum(self) -> str:
        return f"{datum(self.von)} bis {datum(self.bis)}" if self.von and self.bis else ""


def _tag(t: str) -> date:
    teile = [int(x) for x in t.split(".")]
    return date(teile[2] + (2000 if teile[2] < 100 else 0), teile[1], teile[0])


def _eins(muster: str, text: str, flags=re.S) -> str | None:
    m = re.search(muster, text, flags)
    return m[1] if m else None


def _summe(muster: str, text: str) -> float | None:
    treffer = re.findall(muster, text)
    return runde(sum(lies_zahl(t) for t in treffer)) if treffer else None


def _gleich(name: str, a: float, b: float, spielraum: float = 0.02) -> tuple[bool, str]:
    ok = abs(a - b) <= spielraum + 1e-9
    return ok, f"{name}: {euro(a)} " + ("stimmt" if ok else f"weicht von {euro(b)} ab")


# ------------------------------------------------------------------ Absender
def _mvv(t: str) -> Dokument | None:
    if "MVV Energie" not in t or "Wasserkosten" not in t:
        return None
    d = Dokument("Wasser, Abwasser und Müll", "MVV Energie / Stadt Mannheim", "MVV")
    d.nummer = _eins(r"Rechnung Nr\. (\d+)", t) or ""
    if x := _eins(r"Mannheim, " + D, t):
        d.datum = _tag(x)
    if m := re.search(rf"Ihre Kosten vom {D} bis zum {D}", t):
        d.von, d.bis = _tag(m[1]), _tag(m[2])
    funde = [
        ("trinkwasser", "Trinkwasser", _summe(rf"Wasserkosten \(brutto[^)]*\)\s*{B}", t), "Ihre Wasserkosten (brutto)"),
        ("schmutzwasser", "Schmutzwasser", _summe(rf"Schmutzwassergebühr [^\n]*?m³ {B} EUR", t), "Bescheid Entwässerung"),
        ("niederschlagswasser", "Niederschlagswasser", _summe(rf"Niederschlagswassergebühr [^\n]*?m2 {B} EUR", t), "Bescheid Entwässerung"),
        ("stadtraumservice", "Stadtraumservice", _summe(rf"Abfallentsorgungsgebühren gesamt: {B}", t), "Bescheid Abfallentsorgung"),
    ]
    d.werte = [Wert(f"kosten:{i}", n, w, f) for i, n, w, f in funde if w is not None]
    gesamt = _eins(rf"{B}\s*EUR\s*Gesamtsumme netto", t) or _eins(rf"Gesamtsumme netto [^\n]*?{B}\s*EUR\s*$", t, re.M)
    if gesamt and len(d.werte) == 4:
        d.pruefungen.append(_gleich("Summe aller Leistungen", sum(w.wert for w in d.werte), lies_zahl(gesamt)))
    if m3 := _eins(r"Wasser (\d+) m³", t):
        d.hinweise.append(f"wasser_m3={m3}")
    return d


def _naturwerke(t: str) -> Dokument | None:
    if "Naturwerke" not in t or "ct/kWh" not in t:
        return None
    d = Dokument("Strom", "Naturwerke GmbH", "05_Strom", korrektur=bool(re.search(r"Rechnung für Ihren Stromverbrauch korrigiert", t)))
    d.nummer = _eins(r"Rechnungsnummer\s+(\d{6,})", t) or ""
    if m := re.search(r"(\d{1,2})\. (" + "|".join(MONATE) + r") (\d{4})", t, re.I):
        d.datum = date(int(m[3]), MONATE.index(m[2].lower()) + 1, int(m[1]))
    if m := re.search(rf"für den Zeitraum {D}\s*[–-]\s*{D}", t):
        d.von, d.bis = _tag(m[1]), _tag(m[2])
    preise = [(lies_zahl(k), lies_zahl(p), lies_zahl(n)) for k, p, n in re.findall(rf"([\d.]+(?:,\d+)?) kWh ([\d,]+) ct/kWh {B} EUR", t)]
    grund = [(int(g), lies_zahl(p), lies_zahl(n)) for g, p, n in re.findall(rf"(\d+) Tag\(e\) {B} EUR/Jahr {B} EUR", t)]
    energie = _eins(rf"Energiekosten für [\d.,]+ kWh {B} EUR", t)
    if not preise or not grund or not energie:
        return d
    kwh = sum(p[0] for p in preise)
    arbeit, grundpreis = sum(p[2] for p in preise), runde(sum(g[2] for g in grund))
    ap = preise[0][1] / 100 if len({p[1] for p in preise}) == 1 else arbeit / kwh
    # §14a-Pauschale: Nettobeträge zwischen der Überschrift und „Summe netto“
    block = _eins(r"Netz Pauschale §14a EnWG(.*?)Summe netto", t) or ""
    pauschale = -runde(sum(lies_zahl(x[2]) for x in re.findall(rf"{D}\s*[–-]\s*{D}\s+{B} EUR", block)) * 1.19)
    bonus = -(lies_zahl(_eins(rf"Neukundenbonus {B} EUR", t) or "0,00"))
    voll = runde(lies_zahl(energie) + pauschale)
    d.werte = [
        Wert("strom:arbeitspreis_netto", "Arbeitspreis netto", round(ap, 8), "Kosten für Strom im Detail", "€/kWh"),
        Wert("strom:grundpreis_netto", "Grundpreis netto", grundpreis, "Kosten für Strom im Detail"),
        Wert("strom:gesamt_kwh", "Gesamtverbrauch", kwh, "Ihr Verbrauch", "kWh"),
        Wert("strom:rechnungsbetrag", "Stromkosten brutto vor Gutschriften", voll, "Ihre Energiekosten"),
        Wert("strom:bonus", "Neukundenbonus brutto", abs(bonus), "Zusammenfassung"),
        Wert("strom:netzpauschale", "Netzentgelt-Pauschale §14a brutto", abs(pauschale), "Kosten für Strom im Detail"),
    ]
    d.pruefungen.append(_gleich("Preise × Verbrauch", runde((ap * kwh + grundpreis) * 1.19), voll, 0.05))
    if ende := _eins(rf"Ihre Energiekosten \(brutto\) {B} EUR", t):
        d.pruefungen.append(_gleich("Kosten abzüglich Gutschriften", runde(voll - abs(bonus) - abs(pauschale)), lies_zahl(ende)))
    return d


def _versicherung(t: str) -> Dokument | None:
    if not re.search(r"M\s?E\s?C\s?K\s?L\s?E\s?N\s?B\s?U\s?R\s?G\s?I\s?S\s?C\s?H\s?E|Mecklenburgische", t) or "Versicherungsschein" not in t:
        return None
    d = Dokument("Gebäudeversicherung", "Mecklenburgische Versicherung", "03_Versicherungen")
    d.nummer = _eins(r"Versicherungsschein-Nr\. ([\d-]+)", t) or ""
    if x := _eins(r"den " + D, t):
        d.datum = _tag(x)
    if x := _eins(r"Fälligkeit: " + D, t):
        d.bis = _tag(x)  # Zuordnung nach Zahlung: Es zählt das Jahr der Fälligkeit
        d.hinweise.append(f"Fällig am {x}, zugeordnet nach dem Jahr der Zahlung")
    b = _eins(rf"Beitrag in Höhe von {B} EUR", t) or _eins(rf"Beitrag {B} EUR", t)
    if b:
        d.werte = [Wert("kosten:versicherungen", "Versicherungen", lies_zahl(b), "Beitrag")]
        if oben := _eins(rf"WOHNGEBÄUDE {B} EUR", t):
            d.pruefungen.append(_gleich("Beitrag auf Seite 1 und 2", lies_zahl(oben), lies_zahl(b)))
    return d


def _grundsteuer_kontoauszug(t: str) -> Dokument | None:
    if "Umsatzliste" not in t or "Grundsteuer" not in t:
        return None
    d = Dokument("Grundsteuer (Kontoauszug)", "Stadt Mannheim", "01_Grundsteuer")
    raten: dict[int, list[tuple[date, float]]] = {}
    for tag, text, betrag in re.findall(rf"^{D} (.*?)\n{B}\s*$", t, re.S | re.M):
        if "Grundsteuer" not in text:
            continue
        # Das Steuerjahr steht meist im Verwendungszweck, sonst gilt das Buchungsjahr
        jahr = int(_eins(r"Grundsteuer [AB] (\d{4})", text) or _tag(tag).year)
        raten.setdefault(jahr, []).append((_tag(tag), -lies_zahl(betrag)))
    for jahr, liste in raten.items():
        d.werte_je_jahr[jahr] = [Wert("kosten:grundsteuer", "Grundsteuer", runde(sum(b for _, b in liste)), f"{len(liste)} Raten {jahr}")]
    d.raten = raten
    return d


LESER = [_mvv, _naturwerke, _versicherung, _grundsteuer_kontoauszug]


def erkenne(inhalt: bytes) -> tuple[Dokument | None, str]:
    """(Dokument, "") oder (None, Grund)."""
    if not inhalt.startswith(b"%PDF"):
        return None, "Nur PDF-Dateien lassen sich auslesen. Bitte Werte von Hand eintragen."
    try:
        text = "\n".join(s.extract_text() or "" for s in PdfReader(io.BytesIO(inhalt)).pages)
    except Exception as f:
        return None, f"Die PDF-Datei lässt sich nicht lesen ({type(f).__name__})."
    if len(text.strip()) < 40:
        return None, "Die PDF-Datei enthält nur ein Bild (Scan). Bitte Werte von Hand eintragen."
    for leser in LESER:
        d = leser(text)
        if d and (d.werte or d.werte_je_jahr):
            return d, ""
        if d:
            return None, f"{d.aussteller} erkannt, aber die Beträge nicht gefunden. Der Aufbau der Rechnung hat sich wohl geändert."
    return None, "Unbekannter Absender. Bitte Werte von Hand eintragen."


# --------------------------------------------------------- Abgleich und Übernahme
@dataclass
class Vorschlag:
    wert: Wert
    dokument: Dokument
    bisher: float | None
    auswaehlen: bool
    bemerkung: str = ""


def _bisher(j: Jahr, ziel: str) -> float | None:
    art, feld = ziel.split(":")
    if art == "strom":
        return getattr(j.strom, feld)
    return next((k.betrag for k in j.kosten if k.id == feld), None)


def rechnungsdatum(d: Dokument, jahr: int) -> date | None:
    raten = d.raten.get(jahr)
    return max(t for t, _ in raten) if raten else d.datum


def vorschlaege(j: Jahr, dokumente: list[Dokument]) -> tuple[list[Vorschlag], list[tuple[bool, str]]]:
    """Werte für dieses Jahr und Prüfungen. Bei mehreren Rechnungen zum selben Wert gilt die neueste."""
    liste, pruefungen = [], []
    neueste: dict[str, Dokument] = {}
    for d in dokumente:
        for w in d.fuer_jahr(j.jahr):
            alt = neueste.get(w.ziel)
            if alt is None or (d.datum or date.min) > (alt.datum or date.min):
                neueste[w.ziel] = d
    for d in dokumente:
        werte = d.fuer_jahr(j.jahr)
        if not werte:
            jahre = ", ".join(map(str, sorted(d.werte_je_jahr))) or d.jahr
            pruefungen.append((False, f"{d.typ}{f' vom {datum(d.datum)}' if d.datum else ''} gehört zu {jahre}, nicht zu {j.jahr}. Es wird nichts übernommen."))
            continue
        for w in werte:
            aktuell = neueste[w.ziel] is d
            liste.append(Vorschlag(w, d, _bisher(j, w.ziel), aktuell, "" if aktuell else f"ersetzt durch die Rechnung vom {datum(neueste[w.ziel].datum)}"))
        ersetzt = all(neueste[w.ziel] is not d for w in werte)
        pruefungen += [(ok, f"{d.typ} vom {datum(d.datum)}: {text}" if d.datum else f"{d.typ}: {text}") for ok, text in d.pruefungen]
        if d.korrektur and not ersetzt:
            pruefungen.append((True, f"{d.typ}: Das ist eine Rechnungskorrektur, sie ersetzt die frühere Rechnung."))
        if d.von and d.bis and (d.von, d.bis) != (date(j.jahr, 1, 1), date(j.jahr, 12, 31)):
            pruefungen.append((False, f"{d.typ}: Der Zeitraum {d.zeitraum} ist nicht das volle Jahr {j.jahr}."))
        for h in d.hinweise:
            if h.startswith("wasser_m3="):
                z, m3 = j.z("haupt"), float(h.split("=")[1])
                if z.ende is not None and z.anfang is not None:
                    v = z.ende - z.anfang
                    pruefungen.append((abs(v - m3) <= 2, f"Wasserverbrauch: Rechnung {zahl(m3, 0)} m³, Hauszähler {zahl(v, 1)} m³"))
            else:
                pruefungen.append((True, f"{d.typ}: {h}"))
        raten = d.raten.get(j.jahr)
        if raten:
            pruefungen.append((len(raten) == 4, f"Grundsteuer: {len(raten)} von 4 Vierteljahresraten gefunden"))
    return liste, pruefungen


def beschrifte(beleg: Beleg, d: Dokument, jahr: int) -> None:
    """Rechnungsdaten am abgelegten Beleg festhalten."""
    beleg.aussteller, beleg.nummer, beleg.zeitraum = d.aussteller, d.nummer, d.zeitraum
    beleg.rechnungsdatum = rechnungsdatum(d, jahr)


def uebernehmen(j: Jahr, gewaehlt: list[Vorschlag]) -> None:
    for v in gewaehlt:
        art, feld = v.wert.ziel.split(":")
        tag = rechnungsdatum(v.dokument, j.jahr)
        if art == "strom":
            setattr(j.strom, feld, v.wert.wert)
            j.strom.bestaetigt = True
            for k in j.kosten:
                if k.berechnung == "heizung":
                    k.rechnungsdatum = tag
            continue
        for k in j.kosten:
            if k.id == feld:
                k.betrag, k.bestaetigt, k.rechnungsdatum = v.wert.wert, True, tag
