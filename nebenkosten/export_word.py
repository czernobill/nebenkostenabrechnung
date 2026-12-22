"""Abrechnung als Word-Datei: füllt die Platzhalter in vorlagen/abrechnung.docx."""
from __future__ import annotations

import copy
import re
from datetime import date
from pathlib import Path

import docx
from docx.oxml.ns import qn

from .format import datum, euro, zahl
from .modell import Jahr
from .rechner import Ergebnis, MieterErgebnis

_ORDNER = Path(__file__).parent / "vorlagen"
VORLAGE = _ORDNER / "abrechnung.docx"  # eigene Vorlage mit Unterschrift, nicht im Repository
VORLAGE_NEUTRAL = _ORDNER / "abrechnung_neutral.docx"
PLATZHALTER = re.compile(r"\{\{(\w+)\}\}")


def _fuelle(element, werte: dict[str, str]) -> None:
    for t in element.iter(qn("w:t")):
        if t.text and "{{" in t.text:
            t.text = PLATZHALTER.sub(lambda m: werte.get(m.group(1), m.group(0)), t.text)


def _entferne_zweite_unterschrift(d) -> None:
    """Das erste Bild der Vorlage samt Bilddatei entfernen, wenn es zwei Unterschriften gibt."""
    bilder = [b for b in d.element.body.iter(qn("w:drawing")) if next(b.iter(qn("a:blip")), None) is not None]
    if len(bilder) < 2:
        return
    bild = bilder[0]
    rid = next(bild.iter(qn("a:blip"))).get(qn("r:embed"))
    absatz = bild.getparent().getparent()
    absatz.getparent().remove(absatz)
    d.part.rels.pop(rid)


def _ganz(x: float) -> str:
    return zahl(x, 1, False).replace(".", "")


def schreibe(j: Jahr, e: Ergebnis, me: MieterErgebnis, ziel: Path, stand: date | None = None) -> Path:
    o, m = j.objekt, me.mieter
    von, bis = max(m.von, date(j.jahr, 1, 1)), min(m.bis, date(j.jahr, 12, 31))
    guthaben = me.saldo >= 0
    betrag = euro(abs(me.saldo))
    werte = {
        "VERMIETER": o.vermieter, "OBJ_STRASSE": o.strasse, "OBJ_ORT": o.plz_ort, "TELEFON": o.telefon,
        "EMAIL": o.email, "ORT": o.ort, "GRUSS": o.gruss, "DATUM": datum(stand or date.today()), "JAHR": str(j.jahr),
        "ZEITRAUM": f"01.01.{j.jahr} – 31.12.{j.jahr}", "NUTZUNG": f"{datum(von)} - {datum(bis)}",
        "ZR_KURZ": f"01.01.{j.jahr} - 31.12.{j.jahr}",
        "M_NAME": m.name, "M_STRASSE": m.strasse, "M_ORT": m.plz_ort, "ANREDE": m.anrede or f"Guten Tag {m.name}",
        "VZ_RECHNUNG": f"{zahl(m.monate, 2, False)} x {euro(m.vorauszahlung_monat)} = {euro(m.vorauszahlung)}",
        "VZ": euro(m.vorauszahlung), "SUMME": euro(me.summe), "SALDO": betrag,
        "SALDO_ART": "Rückzahlung" if guthaben else "Nachzahlung",
        "SALDO_VZ": f"- {betrag}" if me.saldo > 0 else betrag,
        "SALDO_TEXT": "Zu erstattender Betrag" if guthaben else "Nachzuzahlender Betrag",
        "MIR_UNS": "mir" if o.allein else "uns",
        "ZAHLTEXT": ("Ich überweise" if o.allein else "Wir überweisen") + " Dir das Geld auf das hinterlegte Konto." if guthaben
        else f"Bitte überweise {'mir' if o.allein else 'uns'} den Betrag auf das Dir bekannte Konto.",
        "TAGE": str(me.tage), "TAGE_JAHR": str(e.tage), "FLAECHE": zahl(o.wohnflaeche, 2, False),
        "FLAECHE_GES": zahl(o.gesamtflaeche, 2, False), "PERS": _ganz(m.personen),
        "PERS_GES": _ganz(m.personen + o.personen_vermieter), "PT": _ganz(me.personentage), "PT_GES": _ganz(e.personentage),
    }
    d = docx.Document(str(VORLAGE if VORLAGE.exists() else VORLAGE_NEUTRAL))
    if o.allein:
        _entferne_zweite_unterschrift(d)
    kosten = next(t for t in d.tables if "{{K_NAME}}" in "".join(c.text for r in t.rows for c in r.cells))
    muster = next(r._tr for r in kosten.rows if "{{K_NAME}}" in r.cells[0].text)
    for p in me.posten:
        zeile = copy.deepcopy(muster)
        muster.addprevious(zeile)
        _fuelle(zeile, {"K_NAME": p.name, "K_GESAMT": euro(p.gesamt), "K_SCHL": p.schluessel_text,
                        "K_ANTEIL": p.anteil_text, "K_KOSTEN": euro(p.kosten)})
    muster.getparent().remove(muster)
    _fuelle(d.element.body, werte)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    d.save(str(ziel))
    return ziel
