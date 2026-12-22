"""Persönliche Vorgaben für neue Jahre: Haus, Vermieter und Mieter.

Die Datei ``erstdaten/vorgaben.json`` ist privat und gehört nicht ins Repository. Werte stehen darin nach Jahr
gestaffelt: ``{"2025": {...}, "2026": {...}}`` heißt, dass ab 2026 die späteren Angaben gelten.
"""
from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path

from .modell import Jahr, Mieter, Objekt
from .rechner import bewohnte_monate

DATEI = Path(__file__).resolve().parent.parent / "erstdaten" / "vorgaben.json"
MIETER_FELDER = ("anrede", "strasse", "plz_ort", "personen", "kaltmiete", "vorauszahlung_monat")


def lies(datei: Path = DATEI) -> dict | None:
    return json.loads(datei.read_text(encoding="utf-8")) if datei.exists() else None


def stufe(staffel: dict, jahr: int, nach: int | None = None) -> dict:
    """Gültige Werte für ``jahr``. Mit ``nach`` nur, was sich seit diesem Jahr geändert hat."""
    jahre = sorted(int(y) for y in staffel)
    if nach is None:
        gilt = [y for y in jahre if y <= jahr] or jahre[:1]
    else:
        gilt = [y for y in jahre if nach < y <= jahr]
    return {k: v for y in gilt for k, v in staffel[str(y)].items()}


def objekt(v: dict, jahr: int) -> Objekt:
    return Objekt(**stufe(v.get("objekt", {}), jahr))


def mieter(v: dict, jahr: int) -> list[Mieter]:
    liste = []
    for m in v.get("mieter", []):
        von = max(date.fromisoformat(m["von"]) if m.get("von") else date.min, date(jahr, 1, 1))
        bis = min(date.fromisoformat(m["bis"]) if m.get("bis") else date.max, date(jahr, 12, 31))
        if von <= bis:
            liste.append(Mieter(name=m["name"], von=von, bis=bis, monate=bewohnte_monate(von, bis, jahr),
                                bestaetigt=str(jahr) in m["werte"], **stufe(m["werte"], jahr)))
    return sorted(liste, key=lambda m: m.von)


def einsetzen(j: Jahr, v: dict) -> None:
    """Haus und Mieter eines vorhandenen Jahres füllen. Eingetragene Personenzahlen und Beträge bleiben."""
    alt = {m.name.strip().casefold(): m for m in j.mieter}
    neu, haushalt = mieter(v, j.jahr), j.objekt.personen_vermieter
    for m in neu:
        if a := alt.get(m.name.strip().casefold()):
            m.personen, m.kaltmiete = a.personen, m.kaltmiete if a.kaltmiete is None else a.kaltmiete
            m.vorauszahlung_monat = a.vorauszahlung_monat or m.vorauszahlung_monat
    j.mieter, j.objekt = neu, objekt(v, j.jahr)
    j.objekt.personen_vermieter = haushalt or j.objekt.personen_vermieter


def merken(j: Jahr, datei: Path = DATEI) -> None:
    """Haus und Mieter dieses Jahres als Vorgabe ab diesem Jahr festhalten."""
    v = lies(datei) or {}
    v.setdefault("objekt", {})[str(j.jahr)] = j.objekt.model_dump()
    eintraege = {m["name"].strip().casefold(): m for m in v.setdefault("mieter", [])}
    beginn, ende = date(j.jahr, 1, 1), date(j.jahr, 12, 31)
    da = {m.name.strip().casefold() for m in j.mieter}
    for name, e in eintraege.items():
        # Wer in diesem Jahr nicht mehr eingetragen ist, wohnt auch später nicht mehr dort
        if name not in da and (e.get("von") or "") <= ende.isoformat() and (e.get("bis") or "9999") >= beginn.isoformat():
            e["bis"] = date(j.jahr - 1, 12, 31).isoformat()
    for m in j.mieter:
        e = eintraege.get(m.name.strip().casefold())
        if e is None:
            e = {"name": m.name, "von": m.von.isoformat(), "bis": None, "werte": {}}
            v["mieter"].append(e)
        if m.von > beginn:
            e["von"] = m.von.isoformat()
        if m.bis < ende:
            e["bis"] = m.bis.isoformat()
        elif (e.get("bis") or "9999") <= ende.isoformat():
            e["bis"] = None
        e["werte"][str(j.jahr)] = {f: getattr(m, f) for f in MIETER_FELDER}
    datei.parent.mkdir(parents=True, exist_ok=True)
    tmp = datei.with_suffix(".tmp")
    tmp.write_text(json.dumps(v, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, datei)
