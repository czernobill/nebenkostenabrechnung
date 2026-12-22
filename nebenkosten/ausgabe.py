"""Erzeugt alle Ausgabedateien eines Jahres im Ordner <Jahr>/Ausgabe."""
from __future__ import annotations

from pathlib import Path

from . import dashboard, export_excel, export_pdf, export_word
from .modell import Jahr
from .rechner import berechne
from .speicher import Ablage, sauberer_name


def erzeuge(ablage: Ablage, j: Jahr) -> list[Path]:
    e = berechne(j)
    ordner = ablage.ordner(j.jahr) / "Ausgabe"
    zusatz = "_ENTWURF" if e.ist_entwurf else ""
    vorjahr = ablage.laden(j.jahr - 1) if j.jahr - 1 in ablage.jahre() else None
    dateien, namen = [], set()
    for me in e.mieter:
        nachname = sauberer_name(me.mieter.name.split()[-1] if me.mieter.name.split() else "Mieter")
        n, stamm = 2, nachname
        while nachname in namen:
            nachname, n = f"{stamm}{n}", n + 1
        namen.add(nachname)
        brief = export_word.schreibe(j, e, me, ordner / f"{j.jahr}_Nebenkostenabrechnung_{nachname}{zusatz}.docx", j.erstellt_am)
        pdf = export_pdf.schreibe(brief)
        dateien += [brief, pdf] if pdf else [brief]
    dateien.append(export_excel.schreibe(j, e, ordner / f"{j.jahr}_Rechenweg{zusatz}.xlsx"))
    dateien.append(dashboard.schreibe(j, e, ordner / f"{j.jahr}_Dashboard{zusatz}.html", vorjahr))
    return dateien
