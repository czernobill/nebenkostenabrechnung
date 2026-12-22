"""Rechenweg als Excel-Datei mit echten Formeln: Eingaben ändern, Excel rechnet nach."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as L

from .modell import SCHLUESSEL_TEXT, Jahr
from .rechner import (HEIZUNG_EG, REGEL_TEXT, WARMWASSER_EG, WARMWASSER_OG, WASSER_EG, WASSER_OG, ZAEHLER_MIETER,
                      Ergebnis, endstand, gradtage, sichtbare_regeln)

F = "Arial"
EINGABE, FORMEL, LINK = Font(name=F, size=10, color="0000FF"), Font(name=F, size=10), Font(name=F, size=10, color="008000")
FETT, TITEL = Font(name=F, size=10, bold=True), Font(name=F, size=14, bold=True)
KLEIN = Font(name=F, size=9, italic=True, color="666666")
KOPF = PatternFill("solid", fgColor="D9D9D9")
OFFEN = PatternFill("solid", fgColor="FFFF00")
OBEN = Border(top=Side(style="thin"))
EUR, PROZ, M3, TAG = '#,##0.00 "€"', "0.00%", "#,##0.000", "DD.MM.YYYY"


class Blatt:
    def __init__(self, wb, titel, breiten, ueberschrift):
        self.ws = wb.create_sheet(titel)
        self.titel, self.z = titel, 1
        for i, b in enumerate(breiten, 1):
            self.ws.column_dimensions[L(i)].width = b
        self.ws.sheet_view.showGridLines = False
        self.zeile([ueberschrift], [TITEL])
        self.z += 1

    def zeile(self, werte, stile=None, formate=None, fuellung=None):
        for i, w in enumerate(werte):
            if w is None:
                continue
            c = self.ws.cell(self.z, i + 1, w)
            st = stile[i] if stile and i < len(stile) and stile[i] else None
            c.font = st or (FORMEL if isinstance(w, str) else EINGABE)
            if formate and i < len(formate) and formate[i]:
                c.number_format = formate[i]
            if isinstance(w, str) and i and not w.startswith("="):
                c.alignment = Alignment(indent=1)
            if fuellung:
                c.fill = fuellung
        self.z += 1
        return self.z - 1

    def kopf(self, namen):
        r = self.zeile(namen, [FETT] * len(namen), fuellung=KOPF)
        for c in self.ws[r]:
            c.alignment = Alignment(wrap_text=True, vertical="top")
        return r

    def ref(self, spalte, zeile):
        return f"'{self.titel}'!${spalte}${zeile}"


def schreibe(j: Jahr, e: Ergebnis, ziel: Path) -> Path:
    wb = Workbook()
    wb.remove(wb.active)
    r, o, s = j.regeln, j.objekt, j.strom
    A: dict[str, str] = {}  # Name -> Zelladresse

    # ------------------------------------------------------------- Eingaben
    b = Blatt(wb, "Eingaben", [60, 16, 14, 16, 18, 34], f"Nebenkosten {j.jahr}: Eingaben")
    b.zeile(["Blau = Eingabe, Schwarz = Formel, Grün = Verweis auf ein anderes Blatt, Gelb = noch nicht bestätigt oder geschätzt"], [KLEIN])
    b.z += 1
    b.kopf(["Haus", "Wert", "Einheit"])
    for key, name, wert, einheit, fmt in [
        ("gesamtflaeche", "Gesamtwohnfläche", o.gesamtflaeche, "m²", "0.00"), ("wohnflaeche", "Wohnfläche Mietwohnung", o.wohnflaeche, "m²", "0.00"),
        ("pers_v", "Personen Vermieter", o.personen_vermieter, "Personen", "0.##"), ("tage", "Tage im Jahr", e.tage, "Tage", "0"),
        ("leer", "Leerstand", e.leertage, "Tage", "0"), ("leer_p", "Personen je Leerstandstag", 1 if r.leerstand_als_person else 0, "Personen", "0"),
        ("satz", "Allgemeinstrom-Pauschale", j.allgemeinstrom_satz, "€/m² im Monat", "0.0000")]:
        A[key] = b.ref("B", b.zeile([name, wert, einheit], formate=[None, fmt]))
    b.z += 1
    b.kopf(["Stromvertrag " + s.versorger, "Wert", "Einheit"])
    for key, name, wert, einheit, fmt in [
        ("ap", "Arbeitspreis netto", s.arbeitspreis_netto, "€/kWh", "0.000000"), ("gp", "Grundpreis netto", s.grundpreis_netto, "€/Jahr", EUR),
        ("mwst", "Mehrwertsteuer", s.mwst, "", "0%"), ("kwh_ges", "Gesamtverbrauch laut Rechnung", s.gesamt_kwh, "kWh", "#,##0.0"),
        ("bonus", "Neukundenbonus brutto", s.bonus, "€", EUR), ("pausch", "Netzentgelt-Pauschale brutto", s.netzpauschale, "€", EUR)]:
        A[key] = b.ref("B", b.zeile([name, wert, einheit], formate=[None, fmt], fuellung=None if s.bestaetigt else OFFEN))
    b.z += 1
    b.kopf(["Zähler", "Stand Anfang", "Stand Ende", "Verbrauch", "Verbrauch Vorjahr", "Anmerkung"])
    for z in j.zaehler:
        geschaetzt = z.ende is None
        n = b.zeile([f"{z.name} ({z.einheit})", z.anfang, endstand(j, z.id), None, z.vorjahr_verbrauch,
                     ("Endstand geschätzt: " + (z.prognose_text or "Vorjahresverbrauch")) if geschaetzt else None],
                    [None] * 5 + [KLEIN], [None, M3, M3, None, M3])
        c = b.ws.cell(n, 4, f"=C{n}-B{n}")
        c.font, c.number_format = FORMEL, M3
        if geschaetzt:
            b.ws.cell(n, 3).fill = OFFEN
        A["v_" + z.id], A["a_" + z.id], A["e_" + z.id] = b.ref("D", n), b.ref("B", n), b.ref("C", n)
    b.z += 1
    b.kopf(["Rechenregel", "Schalter", "Erklärung"])
    for k in sichtbare_regeln(j):
        name, erkl = REGEL_TEXT[k]
        b.zeile([name, "an" if getattr(r, k) else "aus", erkl], [None, None, KLEIN])
    b.zeile(["Schalter bitte in der Software ändern. Die Formeln in dieser Datei passen zur Einstellung oben."], [KLEIN])

    def summe(plan):
        return "=" + "".join(("+" if vz > 0 else "-") + A["v_" + z] for z, vz in plan.items()).lstrip("+")

    # --------------------------------------------------------------- Wasser
    b = Blatt(wb, "Wasser", [38, 16, 70], "Wasserverbrauch und Anteile")
    b.kopf(["Schritt", "Ergebnis", "Rechenweg"])

    def rechnung(key, name, formel, fmt, text, fett=False):
        n = b.zeile([name, formel, text], [FETT if fett else None, FETT if fett else None, KLEIN], [None, fmt])
        A[key] = b.ref("B", n)

    wort = lambda plan: " ".join(("+ " if vz > 0 else "− ") + j.z(z).name for z, vz in plan.items()).removeprefix("+ ")
    rund = (lambda x: f"ROUND({x},3)") if r.prozente_runden else (lambda x: x)
    rt = ", auf 0,1 % gerundet" if r.prozente_runden else ""
    rechnung("haupt", "Hauszähler (m³)", "=" + A["v_haupt"], M3, "Endstand − Anfangsstand")
    rechnung("eg", "Verbrauch EG (m³)", summe(WASSER_EG), M3, wort(WASSER_EG))
    rechnung("og", "Verbrauch OG/DG (m³)", summe(WASSER_OG), M3, wort(WASSER_OG))
    rechnung("allg", "Allgemeinwasser (m³)", f"={A['haupt']}-{A['eg']}-{A['og']}", M3, "Hauszähler − EG − OG/DG")
    if r.allgemeinwasser_voll:
        rechnung("a_w", "Wasseranteil EG", f"=IF({A['eg']}+{A['og']}=0,0,{A['eg']}/({A['eg']}+{A['og']}))", PROZ, "EG / (EG + OG/DG)", True)
    else:
        quote = rund(f"{A['eg']}/{A['haupt']}")
        rechnung("zuschlag", "Allgemeinwasser für EG (m³)", f"=IF({A['haupt']}=0,0,{A['allg']}*{quote})", M3, "Allgemeinwasser × (EG / Hauszähler)" + rt)
        rechnung("a_w", "Wasseranteil EG", f"=IF({A['haupt']}=0,0,({A['eg']}+{A['zuschlag']})/{A['haupt']})", PROZ, "(EG + Allgemeinwasser für EG) / Hauszähler", True)
    b.z += 1
    rechnung("ww_eg", "Warmwasser EG (m³)", summe(WARMWASSER_EG), M3, wort(WARMWASSER_EG))
    rechnung("ww_og", "Warmwasser OG/DG (m³)", summe(WARMWASSER_OG), M3, wort(WARMWASSER_OG))
    ww = f"{A['ww_eg']}/({A['ww_eg']}+{A['ww_og']})"
    rechnung("a_ww", "Warmwasseranteil EG", f"=IF({A['ww_eg']}+{A['ww_og']}=0,0,{rund(ww)})", PROZ, "Warmwasser EG / Warmwasser gesamt" + rt, True)

    # -------------------------------------------------------------- Heizung
    b = Blatt(wb, "Heizung", [42, 16, 70], "Heizung und Warmwasser")
    b.kopf(["Schritt", "Ergebnis", "Rechenweg"])
    if r.allgemeinstrom_aus_wago:
        rechnung("kwh", "Strom für Heizung + Warmwasser (kWh)", f"={A['v_shelly']}+{A['v_zirkulation']}", M3, "Wärmepumpe (Shelly) + Zirkulation")
    else:
        rechnung("kwh", "Strom für Heizung + Warmwasser (kWh)", f"={A['v_wago']}", M3, "WAGO-Zähler: Endstand − Anfangsstand")
    if r.grundpreis_anteilig:
        rechnung("gp_h", "Grundpreis netto, anteilig", f"=IF({A['kwh_ges']}=0,0,{A['gp']}*{A['kwh']}/{A['kwh_ges']})", EUR, "Grundpreis × Heizungsstrom / Gesamtverbrauch")
    else:
        rechnung("gp_h", "Grundpreis netto", f"={A['gp']}", EUR, "Voller Grundpreis des Vertrags")
    ab, abt = "", ""
    if r.gutschriften_abziehen:
        ab, abt = f"-{A['bonus']}*IF({A['kwh_ges']}=0,0,{A['kwh']}/{A['kwh_ges']})-{A['pausch']}", " − Bonus × kWh-Anteil − Netzentgelt-Pauschale"
    rechnung("hz_ww", "Kosten Heizung + Warmwasser", f"=({A['ap']}*{A['kwh']}+{A['gp_h']})*(1+{A['mwst']}){ab}", EUR, "(Arbeitspreis × kWh + Grundpreis) × (1 + MwSt.)" + abt, True)
    b.z += 1
    waerme = f"({A['v_wmz_eg']}+{A['v_wmz_og']}+{A['v_wmz_boiler']})"
    rechnung("a_b", "Anteil Warmwasser an der Wärme", f"=IF({waerme}=0,0,{A['v_wmz_boiler']}/{waerme})", PROZ, "Boiler / (EG + OG + Boiler)")
    rechnung("k_ww", "Kosten Warmwasser", f"={A['hz_ww']}*{A['a_b']}", EUR, "Kosten × Anteil Warmwasser")
    rechnung("k_hz", "Kosten Heizung", f"={A['hz_ww']}-{A['k_ww']}", EUR, "Kosten − Warmwasser")
    hz = f"({A['v_wmz_eg']}+{A['v_wmz_og']})"
    rechnung("a_hz", "Heizungsanteil EG", f"=IF({hz}=0,0,{A['v_wmz_eg']}/{hz})", PROZ, "Wärmemenge EG / (EG + OG)")
    b.z += 1
    rechnung("eg_hz", "EG: Heizung", f"={A['k_hz']}*{A['a_hz']}", EUR, "Kosten Heizung × Heizungsanteil EG")
    rechnung("eg_ww", "EG: Warmwasser", f"={A['k_ww']}*{A['a_ww']}", EUR, "Kosten Warmwasser × Warmwasseranteil EG")
    rechnung("eg_ges", "EG: Heizung + Warmwasser", f"={A['eg_hz']}+{A['eg_ww']}", EUR, "Summe", True)

    # --------------------------------------------------------------- Mieter
    b = Blatt(wb, "Mieter", [44] + [22] * max(1, len(e.mieter)), "Mieter und Zeitanteile")
    b.kopf(["", *[m.mieter.name for m in e.mieter]])
    M: list[dict[str, str]] = [{} for _ in e.mieter]

    def mzeile(key, name, werte, fmt=None):
        n = b.zeile([name, *werte], formate=[None] + [fmt] * len(werte))
        for i in range(len(e.mieter)):
            M[i][key] = b.ref(L(i + 2), n)

    a0, a1 = date(j.jahr, 1, 1), date(j.jahr, 12, 31)
    zeitraum = [(max(m.mieter.von, a0), min(m.mieter.bis, a1)) for m in e.mieter]
    mzeile("von", "Mietbeginn im Jahr", [x[0] for x in zeitraum], TAG)
    mzeile("bis", "Mietende im Jahr", [x[1] for x in zeitraum], TAG)
    mzeile("tage", "Tage", [f"={m['bis']}-{m['von']}+1" for m in M], "0")
    mzeile("pers", "Personen", [m.mieter.personen for m in e.mieter], "0.##")
    mzeile("pt", "Personentage", [f"={m['tage']}*{m['pers']}" for m in M], "0.##")
    n = b.zeile(["Personentage im ganzen Haus", f"={A['pers_v']}*{A['tage']}+{A['leer']}*{A['leer_p']}" + "".join("+" + m["pt"] for m in M)], formate=[None, "0.##"])
    A["pt"] = b.ref("B", n)
    mzeile("vz_m", "Vorauszahlung im Monat", [m.mieter.vorauszahlung_monat for m in e.mieter], EUR)
    mzeile("mon", "Anzahl Zahlungen", [m.mieter.monate for m in e.mieter], "0.##")
    b.z += 1
    b.kopf(["Anteil des Mieters am Jahresverbrauch der Wohnung"])
    arten = {"ganz": "ganzes Jahr", "ablesung": "Zwischenablesung", "schaetzung": "Tage / Gradtagszahlen"}
    mzeile("art", "Ermittelt über", [arten[m.aufteilung] for m in e.mieter])
    faktor_zeile = b.z
    b.z += 3
    abl = [i for i, m in enumerate(e.mieter) if m.aufteilung == "ablesung"]
    formeln: dict[tuple[int, int], tuple] = {}
    if abl:
        b.z += 1
        b.kopf(["Zählerstände zu Ein- und Auszug"])
        for i in abl:
            sp = L(i + 2)
            zz = {}
            for zid in ZAEHLER_MIETER:
                werte = [f"{e.mieter[i].mieter.name}: {j.z(zid).name}, Verbrauch"] + [None] * i
                n = b.zeile(werte + [f"={e.mieter[i].stand_bis[zid]}-{e.mieter[i].stand_von[zid]}"], [None] * (i + 1) + [EINGABE], [None] * (i + 1) + [M3])
                zz[zid] = f"{sp}{n}"
            teil = lambda plan: "(" + "".join(("+" if vz > 0 else "-") + zz[z] for z, vz in plan.items()).lstrip("+") + ")"
            formeln[i] = (f"={teil(WASSER_EG)}/{A['eg']}", f"={teil(WARMWASSER_EG)}/{A['ww_eg']}", f"={teil(HEIZUNG_EG)}/{A['v_wmz_eg']}")
    ende = b.z
    b.z = faktor_zeile
    F3 = []
    for i, m in enumerate(e.mieter):
        if m.aufteilung == "ganz":
            F3.append((1, 1, 1))
        elif m.aufteilung == "ablesung":
            F3.append(formeln[i])
        else:
            t = f"={M[i]['tage']}/{A['tage']}"
            F3.append((t, t, round(gradtage(*zeitraum[i]) / 1000, 10)))
    for k, (key, name) in enumerate([("f_w", "Wasser"), ("f_ww", "Warmwasser"), ("f_hz", "Heizung")]):
        mzeile(key, name, [f[k] for f in F3], PROZ)
    b.z = ende

    # ----------------------------------------------------- Abrechnung je Mieter
    for i, me in enumerate(e.mieter):
        m = M[i]
        name = "Abrechnung" if len(e.mieter) == 1 else f"Abrechnung {i + 1}"
        b = Blatt(wb, name, [26, 16, 20, 14, 16, 16, 15, 12, 34], f"Nebenkostenabrechnung {j.jahr}: {me.mieter.name}")
        b.kopf(["Kostenart", "Gesamtkosten des Hauses", "Verteilungsschlüssel", "Anteil", "Ihre Kosten", "Haus im Vorjahr", "Abweichung Haus in €", "in %", "Notiz"])
        start = b.z
        for k in j.kosten:
            if k.berechnung == "heizung":
                g, gs = "=" + A["hz_ww"], LINK
            elif k.berechnung == "allgemeinstrom":
                g, gs = f"={A['satz']}*{A['gesamtflaeche']}*12", FORMEL
            else:
                g, gs = (k.betrag or 0), EINGABE
            anteil = {
                "flaeche": f"={A['wohnflaeche']}/{A['gesamtflaeche']}*{m['tage']}/{A['tage']}",
                "personen": f"={m['pt']}/{A['pt']}",
                "wasser": f"={A['a_w']}*{m['f_w']}",
                "heizung": f"=IF({A['hz_ww']}=0,0,({A['eg_hz']}*{m['f_hz']}+{A['eg_ww']}*{m['f_ww']})/{A['hz_ww']})",
            }[k.schluessel]
            n = b.z
            kost = f"=ROUND(B{n}*D{n},2)" if k.umlegen else 0
            notiz = "; ".join(x for x in [None if k.umlegen else "wird nicht umgelegt", k.notiz] if x) or None
            b.zeile([k.name, g, SCHLUESSEL_TEXT[k.schluessel], anteil, kost, k.vorjahr,
                     None if k.vorjahr is None else f"=B{n}-F{n}", None if not k.vorjahr else f"=B{n}/F{n}-1", notiz],
                    [None, gs, None, FORMEL, FORMEL, None, FORMEL, FORMEL, KLEIN], [None, EUR, None, PROZ, EUR, EUR, '+#,##0.00 "€";-#,##0.00 "€";0.00 "€"', "+0.0%;-0.0%;0.0%"])
            if not k.bestaetigt:
                b.ws.cell(n, 2).fill = OFFEN
        sn = b.zeile(["Summe", None, None, None, f"=SUM(E{start}:E{b.z - 1})"], [FETT, None, None, None, FETT], [None] * 4 + [EUR])
        for c in b.ws[sn][:9]:
            c.border = OBEN
        b.z += 1
        vn = b.zeile(["Vorauszahlung", None, None, None, f"={m['vz_m']}*{m['mon']}"], formate=[None] * 4 + [EUR])
        b.zeile(["Guthaben (+) / Nachzahlung (−)", None, None, None, f"=E{vn}-E{sn}"], [FETT, None, None, None, FETT], [None] * 4 + [EUR])
        b.ws.freeze_panes = b.ws.cell(start, 1)

    # -------------------------------------------------------------- Hinweise
    b = Blatt(wb, "Hinweise", [14, 120], "Prüfhinweise")
    for h in e.hinweise:
        b.zeile([{"fehlt": "Fehlt", "warnung": "Prüfen", "info": "Info"}[h.stufe], h.text], [FETT])
        b.ws.cell(b.z - 1, 2).alignment = Alignment(wrap_text=True, vertical="top")

    if j.belege:
        b = Blatt(wb, "Belege", [22, 46, 34, 20, 16, 26], "Belege und Rechnungsdaten")
        b.kopf(["Ordner", "Datei", "Aussteller", "Rechnungsnummer", "Rechnungsdatum", "Zeitraum"])
        for x in sorted(j.belege, key=lambda x: (x.ordner, x.datei)):
            b.zeile([x.ordner, x.datei, x.aussteller or None, x.nummer or None, x.rechnungsdatum, x.zeitraum or None], formate=[None] * 4 + [TAG])

    # Abrechnung nach vorn
    erste = [w for w in wb.worksheets if w.title.startswith("Abrechnung")]
    wb._sheets = erste + [w for w in wb.worksheets if w not in erste]
    wb.active = 0
    for w in wb.worksheets:
        w.page_setup.orientation, w.page_setup.paperSize, w.page_setup.fitToWidth, w.page_setup.fitToHeight = "landscape", 9, 1, 0
        w.sheet_properties.pageSetUpPr.fitToPage = True
    wb.calculation.fullCalcOnLoad = True
    ziel.parent.mkdir(parents=True, exist_ok=True)
    wb.save(ziel)
    return ziel
