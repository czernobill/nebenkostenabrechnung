"""Zählerstände aus der monatlich gepflegten Excel-Datei übernehmen.

Die Datei wird nur gelesen. ``plane`` stellt die Änderungen zusammen, ``uebernehmen`` trägt sie ein.
"""
from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from openpyxl import load_workbook

from .format import datum, zahl
from .modell import Jahr, Zwischenablesung
from .rechner import TOLERANZ_TAGE, ZAEHLER_MIETER

# Zähler-ID -> Fundstellen (Blatt, Spalte Datum, Spalte Stand). Mehrere Blätter werden zusammengeführt, das letzte hat Vorrang.
BLAETTER = {
    "haupt": [("KW_Wasser_Hauptz.", 1, 2)], "kw_eg": [("KW_EG", 1, 2)], "kw_og": [("KW_OG", 1, 2)],
    "ww_gesamt": [("WW_ges_Keller", 1, 2)], "ww_eg": [("WW_EG_Keller", 1, 2)], "wc_keller": [("KW_WC_Keller", 1, 2)],
    "wc_og": [("KW_WC_OG", 1, 2)],
    "wanne_eg": [("Wohnungszähler_EG", 1, 2), ("Badewanne_EG", 1, 2)],
    "waschbecken_eg": [("Wohnungszähler_EG", 6, 7), ("Waschbecken_EG", 1, 2)],
    "wago": [("StromWAGO", 1, 2)], "shelly": [("ShellyWP", 1, 2)],
    "wmz_boiler": [("WMZ_boiler", 1, 2)], "wmz_eg": [("WMZ_EG", 1, 2)], "wmz_og": [("WMZ_OG", 1, 2)],
}
HAUS_KOMPLETT = ["kw_eg", "wc_keller", "kw_og", "ww_gesamt"]  # zusammen der Verbrauch beider Wohnungen
MAX_LUECKE = 62  # Tage, über die zwischen zwei Ablesungen linear gerechnet wird
Reihe = list[tuple[date, float]]


def _datum(wert) -> date | None:
    if isinstance(wert, datetime):
        return wert.date()
    if isinstance(wert, date):
        return wert
    # In der Datei stehen auch Texte wie „31.11.26“: auf den Monatsletzten begrenzen
    m = re.fullmatch(r"\s*(\d{1,2})\.(\d{1,2})\.(\d{2}|\d{4})\s*", wert) if isinstance(wert, str) else None
    if not m:
        return None
    t, mo, j = int(m[1]), int(m[2]), int(m[3])
    j += 2000 if j < 100 else 0
    if not 1 <= mo <= 12 or t < 1:
        return None
    return date(j, mo, min(t, calendar.monthrange(j, mo)[1]))


def lies(pfad: Path, probleme: dict[str, list[str]] | None = None, ab: date = date.min) -> dict[str, Reihe]:
    wb = load_workbook(pfad, data_only=True)
    reihen: dict[str, Reihe] = {}
    for zid, quellen in BLAETTER.items():
        werte = {}
        for blatt, sd, sw in quellen:
            if blatt not in wb.sheetnames:
                continue
            ws, vorher = wb[blatt], dict(werte)
            for r in range(2, min(ws.max_row, 2000) + 1):
                d, w = _datum(ws.cell(r, sd).value), ws.cell(r, sw).value
                if d and isinstance(w, (int, float)) and not isinstance(w, bool):
                    if d in vorher and d >= ab and abs(vorher[d] - w) > 0.0005 and probleme is not None:
                        probleme.setdefault(zid, []).append(f"{datum(d)}: {zahl(vorher[d], 3)} im Blatt „{quellen[0][0]}“, aber {zahl(w, 3)} im Blatt „{blatt}“")
                    werte[d] = float(w)
        if werte:
            reihen[zid] = sorted(werte.items())
            for (d0, w0), (d1, w1) in zip(reihen[zid], reihen[zid][1:]):
                if d0 >= ab and w1 < w0 - 0.0005 and probleme is not None:
                    probleme.setdefault(zid, []).append(f"Der Stand sinkt von {zahl(w0, 3)} am {datum(d0)} auf {zahl(w1, 3)} am {datum(d1)}")
    return reihen


def stand_am(reihe: Reihe, tag: date) -> tuple[float, str] | None:
    """(Stand, Herkunft) am Ende eines Tages: Ablesung bis 3 Tage daneben, sonst zwischen zwei Ablesungen gerechnet."""
    if not reihe:
        return None
    d, w = min(reihe, key=lambda x: abs((x[0] - tag).days))
    if abs((d - tag).days) <= TOLERANZ_TAGE:
        return w, f"abgelesen {datum(d)}"
    davor, danach = [x for x in reihe if x[0] < tag], [x for x in reihe if x[0] > tag]
    if davor and danach:
        (d0, w0), (d1, w1) = davor[-1], danach[0]
        if (d1 - d0).days <= MAX_LUECKE and w1 >= w0:
            w = w0 + (w1 - w0) * (tag - d0).days / (d1 - d0).days
            return round(w, 3), f"gerechnet zwischen {datum(d0)} und {datum(d1)}"
    return None


def prognose(reihe: Reihe, jahr: int) -> tuple[float, str] | None:
    """Endstand schätzen: letzte Ablesung des Jahres + Verbrauch desselben Restzeitraums im Vorjahr."""
    im_jahr = [x for x in reihe if x[0].year == jahr]
    if not im_jahr:
        return None
    d, w = im_jahr[-1]
    vor = stand_am(reihe, date(jahr - 1, d.month, min(d.day, calendar.monthrange(jahr - 1, d.month)[1])))
    ende = stand_am(reihe, date(jahr - 1, 12, 31))
    if not vor or not ende or ende[0] < vor[0]:
        return None
    return round(w + ende[0] - vor[0], 3), f"Prognose ab {datum(d)}"


def _wie_vorjahr(reihe: Reihe, jahr: int) -> tuple[float, str] | None:
    """Selten abgelesen: ab der letzten Ablesung derselbe Tagesverbrauch wie im Durchschnitt des Vorjahres."""
    a, b = stand_am(reihe, date(jahr - 2, 12, 31)), stand_am(reihe, date(jahr - 1, 12, 31))
    if not a or not b or b[0] < a[0]:
        return None
    d, w = max((x for x in reihe if x[0].year == jahr), default=(date(jahr - 1, 12, 31), b[0]))
    tage = (date(jahr, 12, 31) - d).days
    return round(w + (b[0] - a[0]) * tage / (date(jahr, 12, 31) - date(jahr - 1, 12, 31)).days, 3), f"Prognose ab {datum(d)} mit Vorjahresverbrauch"


def prognose_haupt(reihen: dict[str, Reihe], jahr: int) -> tuple[float, str] | None:
    """Hauszähler: Hängt seine Ablesung zurück, folgt er den Einzelzählern, die zusammen das ganze Haus abdecken."""
    im_jahr = [x for x in reihen.get("haupt", []) if x[0].year == jahr]
    anfang = stand_am(reihen.get("haupt", []), date(jahr - 1, 12, 31))
    if not im_jahr or not anfang:
        return None
    d, w = im_jahr[-1]

    def summe(tag: date) -> float | None:
        teile = [stand_am(reihen.get(z, []), tag) for z in HAUS_KOMPLETT]
        if tag == date(jahr, 12, 31):
            teile = [t or prognose(reihen.get(z, []), jahr) for t, z in zip(teile, HAUS_KOMPLETT)]
        return None if None in teile else sum(t[0] for t in teile)

    s0, s1, s2 = summe(date(jahr - 1, 12, 31)), summe(d), summe(date(jahr, 12, 31))
    if None in (s0, s1, s2) or s1 <= s0 or s2 < s1:
        return None
    return round(w + (s2 - s1) * (w - anfang[0]) / (s1 - s0), 3), f"Prognose ab {datum(d)} nach Einzelzählern"


@dataclass
class Aenderung:
    zid: str
    name: str
    feld: str  # "anfang", "ende", "prognose" oder "zwischen"
    tag: date
    alt: float | None
    neu: float
    herkunft: str


def _grenzen(j: Jahr) -> list[date]:
    """Tage, an denen für einen Mieterwechsel abgelesen sein muss."""
    a0, a1, tage = date(j.jahr, 1, 1), date(j.jahr, 12, 31), set()
    for m in j.mieter:
        if a0 < m.von <= a1:
            tage.add(m.von - timedelta(days=1))
        if a0 <= m.bis < a1:
            tage.add(m.bis)
    return sorted(tage)


def plane(j: Jahr, reihen: dict[str, Reihe]) -> list[Aenderung]:
    plan = []

    def dazu(z, feld, tag, alt, treffer):
        if treffer and (alt is None or abs(alt - treffer[0]) > 1e-6):
            plan.append(Aenderung(z.id, z.name, feld, tag, alt, treffer[0], treffer[1]))

    for z in j.zaehler:
        reihe = reihen.get(z.id)
        if not reihe:
            continue
        dazu(z, "anfang", date(j.jahr - 1, 12, 31), z.anfang, stand_am(reihe, date(j.jahr - 1, 12, 31)))
        ende = stand_am(reihe, date(j.jahr, 12, 31))
        if ende:
            dazu(z, "ende", date(j.jahr, 12, 31), z.ende, ende)
        elif z.ende is None:
            p = prognose_haupt(reihen, j.jahr) if z.id == "haupt" else None
            if not p and not prognose(reihe, j.jahr):
                p = _wie_vorjahr(reihe, j.jahr)
            dazu(z, "prognose", date(j.jahr, 12, 31), z.prognose, p or prognose(reihe, j.jahr))
    for tag in _grenzen(j):
        vorhanden = next((a.staende for a in j.zwischenablesungen if a.datum == tag), {})
        for zid in ZAEHLER_MIETER:
            # Von Hand eingetragene Zwischenstände bleiben stehen
            if zid not in vorhanden and reihen.get(zid):
                dazu(j.z(zid), "zwischen", tag, None, stand_am(reihen[zid], tag))
    return plan


def uebernehmen(j: Jahr, plan: list[Aenderung]) -> None:
    for a in plan:
        if a.feld == "zwischen":
            ablesung = next((x for x in j.zwischenablesungen if x.datum == a.tag), None)
            if ablesung is None:
                ablesung = Zwischenablesung(datum=a.tag)
                j.zwischenablesungen.append(ablesung)
            ablesung.staende[a.zid] = a.neu
            continue
        z = j.z(a.zid)
        setattr(z, a.feld, a.neu)
        if a.feld == "prognose":
            z.prognose_text = a.herkunft
        elif a.feld == "ende":
            z.prognose, z.prognose_text = None, ""
    j.zwischenablesungen.sort(key=lambda x: x.datum)


FELD_TEXT = {"anfang": "Stand Anfang", "ende": "Stand Ende", "prognose": "Prognose Ende", "zwischen": "Zwischenablesung"}


def zeilen(plan: list[Aenderung]) -> list[dict]:
    return [{"nr": i, "zaehler": a.name, "feld": FELD_TEXT[a.feld], "tag": datum(a.tag), "alt": zahl(a.alt, 3),
             "neu": zahl(a.neu, 3), "herkunft": a.herkunft} for i, a in enumerate(plan)]
