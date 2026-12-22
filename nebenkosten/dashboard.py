"""Übersicht als eigenständige HTML-Datei (ohne Internet nutzbar, druckbar)."""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote

from jinja2 import Environment, FileSystemLoader

from .format import datum, euro, prozent, runde, zahl
from .modell import Jahr
from .rechner import REGEL_TEXT, Ergebnis, berechne, fortschritt, regelvergleich, vorjahresvergleich

REITER = {"kosten": "Kosten", "zaehler": "Zähler und Strom", "mieter": "Mieter", "belege": "Belege", "erstellen": "Abrechnung erstellen"}


def abweichung_euro(v) -> str:
    return "±0,00\u00a0€" if v.euro == 0 else ("+" if v.euro > 0 else "−") + euro(abs(v.euro))


def abweichung_prozent(v) -> str:
    if v.anteil is None:
        return "–" if v.euro == 0 else "neu"
    p = runde(v.anteil * 100, 1)
    return "±0\u00a0%" if p == 0 else ("+" if p > 0 else "−") + f"{zahl(abs(p), 1)}\u00a0%"


_env = Environment(loader=FileSystemLoader(Path(__file__).parent / "vorlagen", encoding="utf-8"), autoescape=True)
_env.filters.update(euro=euro, prozent=prozent, datum=datum, zahl=zahl, dproz=abweichung_prozent, deuro=abweichung_euro)


def _balken(j: Jahr, e: Ergebnis, vor: Ergebnis | None) -> list[dict]:
    alt: dict[str, float] = {}
    for m in vor.mieter if vor else []:
        for p in m.posten:
            alt[p.id] = alt.get(p.id, 0) + p.kosten
    zeilen = [{"name": k.name, "neu": runde(sum(p.kosten for m in e.mieter for p in m.posten if p.id == k.id)),
               "alt": alt.get(k.id) if vor else None} for k in j.kosten if k.umlegen]
    groesste = max([z["neu"] for z in zeilen] + [z["alt"] or 0 for z in zeilen] + [1])
    for z in zeilen:
        z["b_neu"], z["b_alt"] = max(0, z["neu"]) / groesste, max(0, z["alt"] or 0) / groesste
    return sorted(zeilen, key=lambda z: -z["neu"])


def _haus(e: Ergebnis) -> list[dict]:
    """Verbrauch je Etage für den Hausquerschnitt; Anteile beziehen sich auf die jeweilige Summe."""
    w, v = e.w, e.verbrauch
    spalten = [("Wasser", "m³", 1, (w["og"], w["eg"], w["allg"])), ("davon warm", "m³", 1, (w["ww_og"], w["ww_eg"], None)),
               ("Heizwärme", "MWh", 2, (v["wmz_og"], v["wmz_eg"], None))]
    raus = []
    for name, einheit, stellen, werte in spalten:
        summe = sum(max(0, x) for x in werte if x is not None) or 1
        raus.append({"name": name, "zellen": [None if x is None else {"wert": f"{zahl(x, stellen)} {einheit}", "p": max(0, x) / summe} for x in werte]})
    return raus


def _zeitleiste(j: Jahr, e: Ergebnis) -> dict:
    a0, T = date(j.jahr, 1, 1), e.tage
    belegt = []
    for i, m in enumerate(e.mieter):
        von, bis = max(m.mieter.von, a0), min(m.mieter.bis, date(j.jahr, 12, 31))
        belegt.append({"art": f"m{i % 2}", "name": m.mieter.name, "von": von, "bis": bis})
    belegt.sort(key=lambda b: b["von"])
    teile, tag = [], a0
    for b in belegt:
        if b["von"] > tag:
            teile.append({"art": "leer", "name": "leer", "von": tag, "bis": b["von"] - timedelta(days=1)})
        teile.append(b)
        tag = max(tag, b["bis"] + timedelta(days=1))
    if tag <= date(j.jahr, 12, 31):
        teile.append({"art": "leer", "name": "leer", "von": tag, "bis": date(j.jahr, 12, 31)})
    for t in teile:
        t["x"], t["b"] = (t["von"] - a0).days / T * 100, ((t["bis"] - t["von"]).days + 1) / T * 100
    monate = [{"name": n, "x": (date(j.jahr, i + 1, 1) - a0).days / T * 100}
              for i, n in enumerate(["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"])]
    return {"teile": teile, "monate": monate}


def html(j: Jahr, e: Ergebnis, vorjahr: Jahr | None = None, eingebettet: bool = False) -> str:
    vor = berechne(vorjahr) if vorjahr else None
    bereiche: dict[str, list] = {}
    for s in e.schritte:
        bereiche.setdefault(s.bereich, []).append(s)
    belege: dict[str, list] = {}
    for b in j.belege:
        belege.setdefault(b.ordner, []).append(b)
    hinweise = [{"stufe": h.stufe, "text": h.text, "reiter": REITER.get(h.reiter, ""),
                 "link": f"/?jahr={j.jahr}&reiter={quote(REITER[h.reiter])}" if eingebettet and h.reiter in REITER else ""}
                for stufe in ("fehlt", "warnung", "info") for h in e.hinweise if h.stufe == stufe]
    stand = fortschritt(j)
    return _env.get_template("dashboard.html").render(
        eingelesen=bool(e.kosten.get("heizung") or any(k.betrag for k in j.kosten)), j=j, e=e, vor=vor, balken=_balken(j, e, vor), haus=_haus(e), zeit=_zeitleiste(j, e), hinweise=hinweise,
        vergleich=[vorjahresvergleich(e, m, vor) if vor else {} for m in e.mieter],
        stand=[(REITER[k], *v) for k, v in stand.items()], fertig=sum(v[0] for v in stand.values()), noetig=sum(v[1] for v in stand.values()),
        bereiche=bereiche, belege=dict(sorted(belege.items())), eingebettet=eingebettet,
        regeln=[(REGEL_TEXT[n][0], an, d) for n, an, d in regelvergleich(j)])


def schreibe(j: Jahr, e: Ergebnis, ziel: Path, vorjahr: Jahr | None = None) -> Path:
    ziel.parent.mkdir(parents=True, exist_ok=True)
    ziel.write_text(html(j, e, vorjahr), encoding="utf-8")
    return ziel
