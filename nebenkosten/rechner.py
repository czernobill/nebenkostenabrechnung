"""Rechenkern. Reine Funktionen ohne Oberfläche und ohne Dateizugriff.

Jeder Zwischenschritt landet mit Formel in ``Ergebnis.schritte``, damit Dashboard und
Excel-Datei denselben, nachvollziehbaren Rechenweg zeigen.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta

from .format import datum, euro, prozent, runde, zahl
from .modell import SCHLUESSEL_TEXT, Jahr, Mieter

# Zusammensetzung des Wasserverbrauchs: Zähler-ID -> Vorzeichen (wie Blatt „Wasser2025“)
WASSER_EG = {"kw_eg": 1, "waschbecken_eg": 1, "wc_keller": 1, "wc_og": -1, "ww_eg": 1, "wanne_eg": 1}
WASSER_OG = {"kw_og": 1, "ww_gesamt": 1, "ww_eg": -1, "wanne_eg": -1, "wc_og": 1, "waschbecken_eg": -1}
WARMWASSER_EG = {"ww_eg": 1, "wanne_eg": 1}
WARMWASSER_OG = {"ww_gesamt": 1, "ww_eg": -1, "wanne_eg": -1}
HEIZUNG_EG = {"wmz_eg": 1}
# Zähler, die bei einem Mieterwechsel abgelesen werden müssen
ZAEHLER_MIETER = list(WASSER_EG) + ["wmz_eg"]
# Sitzen in der Wohnung und werden nur jährlich abgelesen: bei Mieterwechsel notfalls nach Personentagen geschätzt
NUR_JAEHRLICH = ["waschbecken_eg", "wanne_eg"]

# Gradtagszahlen nach VDI 2067 in Promille: Heizkosten, falls keine Zwischenablesung vorliegt
GRADTAGE = {1: 170, 2: 150, 3: 130, 4: 80, 5: 40, 6: 40 / 3, 7: 40 / 3, 8: 40 / 3, 9: 30, 10: 80, 11: 120, 12: 160}
TOLERANZ_TAGE = 3


@dataclass
class Schritt:
    bereich: str
    name: str
    formel: str
    wert: str


@dataclass
class Hinweis:
    stufe: str  # "fehlt" (nur Entwurf möglich), "warnung", "info"
    text: str
    reiter: str = ""  # Seite der Oberfläche, auf der sich das beheben lässt
    ziele: tuple[str, ...] = ()  # betroffene Zeilen, z. B. "kosten:grundsteuer", "zaehler:haupt", "mieter:0"
    kurz: str = ""  # Text direkt an der Zeile (leer: text)


@dataclass
class Posten:
    id: str
    name: str
    gesamt: float
    schluessel: str
    schluessel_text: str
    anteil: float
    anteil_text: str
    kosten: float


@dataclass
class MieterErgebnis:
    mieter: Mieter
    tage: int
    personentage: float
    f_wasser: float
    f_heizung: float
    f_warmwasser: float
    aufteilung: str  # "ganz", "ablesung" oder "schaetzung"
    stand_von: dict | None
    stand_bis: dict | None
    posten: list[Posten] = field(default_factory=list)

    @property
    def summe(self) -> float:
        return runde(sum(p.kosten for p in self.posten))

    @property
    def saldo(self) -> float:
        """Positiv: Guthaben des Mieters. Negativ: Nachzahlung."""
        return runde(self.mieter.vorauszahlung - self.summe)


@dataclass
class Ergebnis:
    jahr: int
    tage: int
    personentage: float
    leertage: int
    w: dict[str, float]
    verbrauch: dict[str, float]
    schritte: list[Schritt]
    hinweise: list[Hinweis]
    mieter: list[MieterErgebnis]
    kosten: dict[str, float]

    @property
    def ist_entwurf(self) -> bool:
        return any(h.stufe == "fehlt" for h in self.hinweise)

    @property
    def summe_mieter(self) -> float:
        return runde(sum(m.summe for m in self.mieter))


def tage_im_jahr(jahr: int) -> int:
    return 366 if calendar.isleap(jahr) else 365


def bewohnte_monate(von: date, bis: date, jahr: int) -> int:
    """Angefangene Kalendermonate des Mietzeitraums im Abrechnungsjahr."""
    von, bis = max(von, date(jahr, 1, 1)), min(bis, date(jahr, 12, 31))
    return bis.month - von.month + 1 if von <= bis else 0


def gradtage(von: date, bis: date) -> float:
    """Heizkosten-Promille für einen Zeitraum innerhalb eines Jahres."""
    summe, tag = 0.0, von
    while tag <= bis:
        summe += GRADTAGE[tag.month] / calendar.monthrange(tag.year, tag.month)[1]
        tag += timedelta(days=1)
    return summe


def _teile(a: float, b: float) -> float:
    return a / b if b else 0.0


def endstand(j: Jahr, zid: str) -> float:
    """Eingetragener Endstand, sonst Prognose, sonst Anfangsstand + Vorjahresverbrauch.

    Ohne Anfangsstand ist noch nichts eingelesen, dann gilt der Verbrauch als 0.
    """
    z = j.z(zid)
    if z.ende is not None:
        return z.ende
    if z.prognose is not None:
        return z.prognose
    return z.start + (z.vorjahr_verbrauch or 0 if z.anfang is not None else 0)


def verbraeuche(j: Jahr) -> dict[str, float]:
    return {z.id: endstand(j, z.id) - z.start for z in j.zaehler}


def _summe(v: dict[str, float], plan: dict[str, int]) -> float:
    return sum(vz * v[zid] for zid, vz in plan.items())


def _summentext(j: Jahr, v: dict[str, float], plan: dict[str, int]) -> str:
    teile = []
    for i, (zid, vz) in enumerate(plan.items()):
        op = ("− " if vz < 0 else "") if i == 0 else (" − " if vz < 0 else " + ")
        teile.append(f"{op}{zahl(v[zid], 3)} ({j.z(zid).name})")
    return "".join(teile)


def _staende_am(j: Jahr, tag: date) -> dict[str, float] | None:
    """Zählerstände am Ende eines Tages; None, wenn nicht (vollständig) abgelesen."""
    if tag <= date(j.jahr - 1, 12, 31):
        return {z: j.z(z).start for z in ZAEHLER_MIETER}
    if tag >= date(j.jahr, 12, 31):
        return {z: endstand(j, z) for z in ZAEHLER_MIETER}
    # Auszug kurz vor Silvester oder Einzug kurz nach Neujahr: Jahresstände gelten
    if not any(abs((a.datum - tag).days) <= TOLERANZ_TAGE for a in j.zwischenablesungen):
        if (date(j.jahr, 12, 31) - tag).days <= TOLERANZ_TAGE:
            return {z: endstand(j, z) for z in ZAEHLER_MIETER}
        if (tag - date(j.jahr - 1, 12, 31)).days <= TOLERANZ_TAGE:
            return {z: j.z(z).start for z in ZAEHLER_MIETER}
    pflicht = [z for z in ZAEHLER_MIETER if z not in NUR_JAEHRLICH]
    nah = [a for a in j.zwischenablesungen
           if abs((a.datum - tag).days) <= TOLERANZ_TAGE and all(z in a.staende for z in pflicht)]
    if not nah:
        return None
    staende = dict(min(nah, key=lambda a: abs((a.datum - tag).days)).staende)
    for z in NUR_JAEHRLICH:
        if z not in staende:
            staende[z] = j.z(z).start + (endstand(j, z) - j.z(z).start) * _personentage_bis(j, tag)
    return staende


def _personentage_bis(j: Jahr, tag: date) -> float:
    """Anteil der Mieter-Personentage des Jahres, der bis zu diesem Tag angefallen ist (Leerstand zählt nicht)."""
    def summe(bis: date) -> float:
        return sum(max(0, (min(m.bis, bis) - max(m.von, date(j.jahr, 1, 1))).days + 1) * m.personen for m in j.mieter)
    return _teile(summe(tag), summe(date(j.jahr, 12, 31)))


def _geschaetzte_wohnungszaehler(j: Jahr, tage: list[date]) -> list[str]:
    """Namen der Wohnungszähler, die an einem dieser Tage nicht abgelesen wurden."""
    namen = []
    for z in NUR_JAEHRLICH:
        for tag in tage:
            nah = [a for a in j.zwischenablesungen if abs((a.datum - tag).days) <= TOLERANZ_TAGE]
            if nah:
                if not any(z in a.staende for a in nah) and j.z(z).name not in namen:
                    namen.append(j.z(z).name)
    return namen


def berechne(j: Jahr) -> Ergebnis:
    r, o, s = j.regeln, j.objekt, j.strom
    schritte: list[Schritt] = []
    hin: list[Hinweis] = []
    w: dict[str, float] = {}
    T = tage_im_jahr(j.jahr)
    v = verbraeuche(j)

    def schritt(bereich, name, formel, wert):
        schritte.append(Schritt(bereich, name, formel, wert))

    # ---------------------------------------------------------------- Wasser
    B = "Wasser"
    w["eg"], w["og"], w["haupt"] = _summe(v, WASSER_EG), _summe(v, WASSER_OG), v["haupt"]
    w["allg"] = w["haupt"] - w["eg"] - w["og"]
    schritt(B, "Hauszähler", f"{zahl(endstand(j, 'haupt'), 3)} − {zahl(j.z('haupt').start, 3)}", f"{zahl(w['haupt'], 3)} m³")
    schritt(B, "Verbrauch EG (kalt + warm)", _summentext(j, v, WASSER_EG), f"{zahl(w['eg'], 3)} m³")
    schritt(B, "Verbrauch OG/DG (kalt + warm)", _summentext(j, v, WASSER_OG), f"{zahl(w['og'], 3)} m³")
    schritt(B, "Allgemeinwasser (Rest)", f"{zahl(w['haupt'], 3)} − {zahl(w['eg'], 3)} − {zahl(w['og'], 3)}", f"{zahl(w['allg'], 3)} m³")
    if r.allgemeinwasser_voll:
        w["anteil_wasser"] = _teile(w["eg"], w["eg"] + w["og"])
        schritt(B, "Wasseranteil EG", f"{zahl(w['eg'], 3)} / ({zahl(w['eg'], 3)} + {zahl(w['og'], 3)})", prozent(w["anteil_wasser"], 2))
    else:
        q = _teile(w["eg"], w["haupt"])
        if r.prozente_runden:
            q = runde(q * 100, 1) / 100
        w["wasser_zuschlag"] = w["allg"] * q
        w["anteil_wasser"] = _teile(w["eg"] + w["wasser_zuschlag"], w["haupt"])
        schritt(B, "Allgemeinwasser für EG", f"{zahl(w['allg'], 3)} × {prozent(q, 2)} (EG-Anteil am Hauszähler)", f"{zahl(w['wasser_zuschlag'], 3)} m³")
        schritt(B, "Wasseranteil EG", f"({zahl(w['eg'], 3)} + {zahl(w['wasser_zuschlag'], 3)}) / {zahl(w['haupt'], 3)}", prozent(w["anteil_wasser"], 2))

    w["ww_eg"], w["ww_og"] = _summe(v, WARMWASSER_EG), _summe(v, WARMWASSER_OG)
    w["anteil_ww"] = _teile(w["ww_eg"], w["ww_eg"] + w["ww_og"])
    if r.prozente_runden:
        w["anteil_ww"] = runde(w["anteil_ww"] * 100, 1) / 100
    schritt(B, "Warmwasser EG", _summentext(j, v, WARMWASSER_EG), f"{zahl(w['ww_eg'], 3)} m³")
    schritt(B, "Warmwasser OG/DG", _summentext(j, v, WARMWASSER_OG), f"{zahl(w['ww_og'], 3)} m³")
    schritt(B, "Warmwasseranteil EG", f"{zahl(w['ww_eg'], 3)} / ({zahl(w['ww_eg'], 3)} + {zahl(w['ww_og'], 3)})", prozent(w["anteil_ww"], 2))

    # --------------------------------------------------------------- Heizung
    B = "Heizung + Warmwasser"
    w["wago"] = v["wago"]
    w["kwh_allgemein"] = w["wago"] - v["shelly"] - v["zirkulation"]
    w["kwh"] = w["wago"]
    schritt(B, "Strom Heizungsanlage (WAGO)", f"{zahl(endstand(j, 'wago'), 3)} − {zahl(j.z('wago').start, 3)}", f"{zahl(w['wago'], 1)} kWh")
    if r.allgemeinstrom_aus_wago:
        w["kwh"] = w["wago"] - w["kwh_allgemein"]
        schritt(B, "ohne Allgemeinstrom", f"{zahl(v['shelly'], 1)} (Wärmepumpe) + {zahl(v['zirkulation'], 1)} (Zirkulation)", f"{zahl(w['kwh'], 1)} kWh")
    w["quote"] = _teile(w["kwh"], s.gesamt_kwh)
    if r.grundpreis_anteilig:
        w["grundpreis"] = s.grundpreis_netto * w["quote"]
        schritt(B, "Grundpreis anteilig", f"{euro(s.grundpreis_netto)} × {zahl(w['kwh'], 1)} / {zahl(s.gesamt_kwh, 1)} kWh", euro(w["grundpreis"]))
    else:
        w["grundpreis"] = s.grundpreis_netto
    w["hz_ww"] = (s.arbeitspreis_netto * w["kwh"] + w["grundpreis"]) * (1 + s.mwst)
    schritt(B, "Stromkosten Heizung + Warmwasser",
            f"({zahl(s.arbeitspreis_netto, 6, False)} € × {zahl(w['kwh'], 1)} kWh + {euro(w['grundpreis'])}) × {zahl(1 + s.mwst, 2)}", euro(w["hz_ww"]))
    if r.gutschriften_abziehen and (s.bonus or s.netzpauschale):
        voll = w["hz_ww"]
        w["gutschrift"] = s.bonus * w["quote"] + s.netzpauschale
        w["hz_ww"] = voll - w["gutschrift"]
        schritt(B, "abzüglich Gutschriften", f"{euro(voll)} − {euro(s.bonus)} Bonus × {prozent(w['quote'], 2)} − {euro(s.netzpauschale)} Netzentgelt-Pauschale", euro(w["hz_ww"]))
    waerme = v["wmz_eg"] + v["wmz_og"] + v["wmz_boiler"]
    w["anteil_boiler"] = _teile(v["wmz_boiler"], waerme)
    w["k_ww"] = w["hz_ww"] * w["anteil_boiler"]
    w["k_hz"] = w["hz_ww"] - w["k_ww"]
    w["anteil_hz"] = _teile(v["wmz_eg"], v["wmz_eg"] + v["wmz_og"])
    schritt(B, "Anteil Warmwasser an der Wärme", f"{zahl(v['wmz_boiler'], 3)} / ({zahl(v['wmz_eg'], 3)} + {zahl(v['wmz_og'], 3)} + {zahl(v['wmz_boiler'], 3)}) MWh", prozent(w["anteil_boiler"], 2))
    schritt(B, "Kosten Warmwasser", f"{euro(w['hz_ww'])} × {prozent(w['anteil_boiler'], 2)}", euro(w["k_ww"]))
    schritt(B, "Kosten Heizung", f"{euro(w['hz_ww'])} − {euro(w['k_ww'])}", euro(w["k_hz"]))
    schritt(B, "Heizungsanteil EG", f"{zahl(v['wmz_eg'], 3)} / ({zahl(v['wmz_eg'], 3)} + {zahl(v['wmz_og'], 3)}) MWh", prozent(w["anteil_hz"], 2))
    w["eg_hz"], w["eg_ww"] = w["k_hz"] * w["anteil_hz"], w["k_ww"] * w["anteil_ww"]
    schritt(B, "EG: Heizung", f"{euro(w['k_hz'])} × {prozent(w['anteil_hz'], 2)}", euro(w["eg_hz"]))
    schritt(B, "EG: Warmwasser", f"{euro(w['k_ww'])} × {prozent(w['anteil_ww'], 2)}", euro(w["eg_ww"]))
    w["anteil_heizung"] = _teile(w["eg_hz"] + w["eg_ww"], w["hz_ww"])
    schritt(B, "EG gesamt", f"{euro(w['eg_hz'])} + {euro(w['eg_ww'])}", f"{euro(w['eg_hz'] + w['eg_ww'])} = {prozent(w['anteil_heizung'], 1)}")
    if s.gesamt_kwh and s.rechnungsbetrag is not None:
        kontrolle = (s.arbeitspreis_netto * s.gesamt_kwh + s.grundpreis_netto) * (1 + s.mwst)
        schritt(B, "Kontrolle Stromrechnung", f"({zahl(s.arbeitspreis_netto, 6, False)} € × {zahl(s.gesamt_kwh, 1)} kWh + {euro(s.grundpreis_netto)}) × {zahl(1 + s.mwst, 2)}", f"{euro(kontrolle)} (Rechnung: {euro(s.rechnungsbetrag)})")
        if abs(kontrolle - s.rechnungsbetrag) > 2:
            hin.append(Hinweis("warnung", f"Stromrechnung: Aus Preisen und kWh ergeben sich {euro(kontrolle)}, eingetragen sind {euro(s.rechnungsbetrag)}.", "zaehler", ("strom",)))

    # ---------------------------------------------------------- Kostenbeträge
    kosten: dict[str, float] = {}
    for k in j.kosten:
        if k.berechnung == "heizung":
            kosten[k.id] = w["hz_ww"]
        elif k.berechnung == "allgemeinstrom":
            kosten[k.id] = j.allgemeinstrom_satz * o.gesamtflaeche * 12
            schritt("Umlage", "Allgemeinstrom Haus (Pauschale)", f"{zahl(j.allgemeinstrom_satz, 4, False)} € × {zahl(o.gesamtflaeche, 2, False)} m² × 12 Monate", euro(kosten[k.id]))
        else:
            kosten[k.id] = k.betrag or 0.0

    # ----------------------------------------------------------------- Mieter
    a0, a1 = date(j.jahr, 1, 1), date(j.jahr, 12, 31)
    gueltig, belegt = [], [0] * T
    nr = {id(m): i for i, m in enumerate(j.mieter)}
    for m in j.mieter:
        von, bis = max(m.von, a0), min(m.bis, a1)
        if von > bis:
            hin.append(Hinweis("fehlt", f"{m.name}: Mietzeitraum liegt nicht in {j.jahr} oder endet vor dem Beginn.", "mieter", (f"mieter:{nr[id(m)]}",)))
            continue
        for i in range((von - a0).days, (bis - a0).days + 1):
            belegt[i] += 1
        gueltig.append((m, von, bis))
    if any(b > 1 for b in belegt):
        hin.append(Hinweis("fehlt", "Mietzeiträume überschneiden sich.", "mieter", tuple(f"mieter:{nr[id(m)]}" for m, _, _ in gueltig)))
    leer = belegt.count(0)
    pt_mieter = sum(((bis - von).days + 1) * m.personen for m, von, bis in gueltig)
    pt = o.personen_vermieter * T + pt_mieter + (leer if r.leerstand_als_person else 0)
    if leer and gueltig:
        hin.append(Hinweis("info", f"{leer} Tage Leerstand: Diese Kosten tragt ihr als Vermieter.", "mieter"))
    hin.extend(_kurze_luecken(j.jahr, belegt, gueltig, nr))
    if not gueltig:
        hin.append(Hinweis("fehlt", "Es ist kein Mieter für dieses Jahr eingetragen.", "mieter"))

    eg_ww, eg_hz = w["ww_eg"], v["wmz_eg"]
    ergebnisse = []
    for m, von, bis in gueltig:
        tage = (bis - von).days + 1
        zt = tage / T
        f_w = f_ww = f_hz = 1.0
        art, sv, sb = "ganz", None, None
        if tage < T:
            sv, sb = _staende_am(j, von - timedelta(days=1)), _staende_am(j, bis)
            if sv and sb and w["eg"] > 0 and eg_ww > 0 and eg_hz > 0:
                art = "ablesung"
                d = {z: sb[z] - sv[z] for z in ZAEHLER_MIETER}
                f_w, f_ww, f_hz = _summe(d, WASSER_EG) / w["eg"], _summe(d, WARMWASSER_EG) / eg_ww, d["wmz_eg"] / eg_hz
                schritt("Mieterwechsel", f"{m.name}: Wasser", f"{zahl(_summe(d, WASSER_EG), 3)} / {zahl(w['eg'], 3)} m³ (Zwischenablesung)", prozent(f_w, 2))
                schritt("Mieterwechsel", f"{m.name}: Warmwasser", f"{zahl(_summe(d, WARMWASSER_EG), 3)} / {zahl(eg_ww, 3)} m³", prozent(f_ww, 2))
                schritt("Mieterwechsel", f"{m.name}: Heizung", f"{zahl(d['wmz_eg'], 3)} / {zahl(eg_hz, 3)} MWh", prozent(f_hz, 2))
                fehlt = _geschaetzte_wohnungszaehler(j, [von - timedelta(days=1), bis])
                if fehlt:
                    hin.append(Hinweis("warnung", f"{m.name}: {' und '.join(fehlt)} wurden beim Mieterwechsel nicht abgelesen. Ihr Verbrauch ist nach Personentagen verteilt.", "mieter", (f"mieter:{nr[id(m)]}", "zwischen")))
                if min(f_w, f_ww, f_hz) < 0 or max(f_w, f_ww, f_hz) > 1:
                    hin.append(Hinweis("fehlt", f"{m.name}: Die Zwischenablesung passt nicht zu Anfangs- und Endstand.", "mieter", (f"mieter:{nr[id(m)]}", "zwischen")))
            else:
                art = "schaetzung"
                f_w = f_ww = zt
                f_hz = gradtage(von, bis) / 1000
                schritt("Mieterwechsel", f"{m.name}: Wasser und Warmwasser", f"{tage} / {T} Tage (keine Zwischenablesung)", prozent(f_w, 2))
                schritt("Mieterwechsel", f"{m.name}: Heizung", f"{zahl(f_hz * 1000, 1)} von 1.000 Gradtagen (VDI 2067)", prozent(f_hz, 2))
                hin.append(Hinweis("warnung", f"{m.name}: Für den Ein- oder Auszug fehlt eine vollständige Zwischenablesung. Wasser wird nach Tagen, Heizung nach Gradtagszahlen verteilt.", "mieter", (f"mieter:{nr[id(m)]}", "zwischen")))
        me = MieterErgebnis(m, tage, tage * m.personen, f_w, f_hz, f_ww, art, sv, sb)
        for k in j.kosten:
            g = kosten[k.id]
            if k.schluessel == "flaeche":
                a = _teile(o.wohnflaeche, o.gesamtflaeche) * zt
                at = f"{zahl(o.wohnflaeche, 2, False)}/{zahl(o.gesamtflaeche, 2, False)}" + ("" if tage == T else f" × {tage}/{T}")
            elif k.schluessel == "personen":
                a = _teile(me.personentage, pt)
                at = f"{zahl(me.personentage, 1, False).replace('.', '')}/{zahl(pt, 1, False).replace('.', '')}"
            elif k.schluessel == "wasser":
                a = w["anteil_wasser"] * f_w
                at = prozent(a)
            else:
                a = _teile(w["eg_hz"] * f_hz + w["eg_ww"] * f_ww, w["hz_ww"])
                at = prozent(a)
            if not k.umlegen:
                g_druck, kost = 0.0, 0.0
            else:
                g_druck, kost = g, runde(g * a)
            me.posten.append(Posten(k.id, k.name, g_druck, k.schluessel, SCHLUESSEL_TEXT[k.schluessel], a, at, kost))
            genau = prozent(a, 3) if k.schluessel in ("wasser", "heizung") else at
            formel = f"{euro(g)} × {genau}" if k.umlegen else f"{euro(g)} werden nicht umgelegt"
            schritt("Umlage", f"{m.name}: {k.name}", formel, euro(kost))
        schritt("Umlage", f"{m.name}: Summe", "Summe der gerundeten Einzelposten", euro(me.summe))
        schritt("Umlage", f"{m.name}: Vorauszahlung", f"{zahl(m.monate, 2, False)} × {euro(m.vorauszahlung_monat)}", euro(m.vorauszahlung))
        schritt("Umlage", f"{m.name}: {'Guthaben' if me.saldo >= 0 else 'Nachzahlung'}", f"{euro(m.vorauszahlung)} − {euro(me.summe)}", euro(me.saldo))
        ergebnisse.append(me)
        erwartet = bewohnte_monate(von, bis, j.jahr)
        if m.monate != erwartet:
            hin.append(Hinweis("warnung", f"{m.name}: {zahl(m.monate, 1, False)} NK-Zahlungen eingetragen, bewohnt sind {erwartet} Monate.", "mieter", (f"mieter:{nr[id(m)]}",)))
        if not m.bestaetigt:
            hin.append(Hinweis("fehlt", f"Mieterdaten von {m.name} sind für {j.jahr} noch nicht geprüft.", "mieter", (f"mieter:{nr[id(m)]}",)))

    _pruefe_eingaben(j, w, v, hin)
    return Ergebnis(j.jahr, T, pt, leer, w, v, schritte, hin, ergebnisse, kosten)


def _kurze_luecken(jahr: int, belegt: list[int], gueltig: list, nr: dict) -> list[Hinweis]:
    """Ein bis drei leere Tage sind meist ein Tippfehler beim Datum."""
    hinweise, i = [], 0
    while i < len(belegt):
        if belegt[i]:
            i += 1
            continue
        n = i
        while n < len(belegt) and not belegt[n]:
            n += 1
        if n - i <= 3 and gueltig:
            erster, letzter = date(jahr, 1, 1) + timedelta(days=i), date(jahr, 1, 1) + timedelta(days=n - 1)
            wer = [m for m, von, bis in gueltig if bis == erster - timedelta(days=1) or von == letzter + timedelta(days=1)]
            zeit = datum(erster) if n - i == 1 else f"{datum(erster)} bis {datum(letzter)}"
            hinweise.append(Hinweis("warnung", f"Die Wohnung ist nur am {zeit} leer. Stimmt das Datum bei {' und '.join(m.name for m in wer)}?" if n - i == 1
                                    else f"Die Wohnung ist nur vom {zeit} leer. Stimmt das Datum bei {' und '.join(m.name for m in wer)}?",
                                    "mieter", tuple(f"mieter:{nr[id(m)]}" for m in wer)))
        i = n
    return hinweise


def _optionale_zaehler(j: Jahr) -> set[str]:
    """Zähler, die nur bei gesetztem Schalter in die Umlage einfließen."""
    return set() if j.regeln.allgemeinstrom_aus_wago else {"shelly", "zirkulation"}


def _pruefe_eingaben(j: Jahr, w: dict, v: dict, hin: list[Hinweis]) -> None:
    def neu(stufe, text, reiter, ziele=(), kurz=""):
        hin.append(Hinweis(stufe, text, reiter, tuple(ziele), kurz))

    # ------------------------------------------------------------------ Kosten
    eingabe = [k for k in j.kosten if k.berechnung == "betrag" and k.umlegen]
    leer = [k for k in eingabe if k.betrag is None]
    offen = [k for k in eingabe if k.betrag is not None and not k.bestaetigt]
    if leer:
        neu("fehlt", "Betrag fehlt: " + ", ".join(k.name for k in leer), "kosten", [f"kosten:{k.id}" for k in leer], "Betrag fehlt")
    if offen:
        neu("fehlt", "Noch nicht geprüft: " + ", ".join(k.name for k in offen), "kosten",
            [f"kosten:{k.id}" for k in offen], "Noch nicht geprüft")
    for k in eingabe:
        if k.bestaetigt and k.vorjahr and k.betrag is not None and not 0.7 <= k.betrag / k.vorjahr <= 1.4:
            neu("warnung", f"{k.name}: {euro(k.betrag)} statt {euro(k.vorjahr)} im Vorjahr.", "kosten", [f"kosten:{k.id}"], "Starke Abweichung zum Vorjahr")
        if k.rechnungsdatum and k.rechnungsdatum < date(j.jahr - 1, 1, 1):
            neu("warnung", f"{k.name}: Das Rechnungsdatum {datum(k.rechnungsdatum)} liegt weit vor {j.jahr}.", "kosten", [f"kosten:{k.id}"],
                f"Rechnungsdatum liegt weit vor {j.jahr}")

    # ------------------------------------------------------------------ Zähler
    if not (j.strom.arbeitspreis_netto and j.strom.gesamt_kwh):
        neu("fehlt", "Strompreise und Gesamtverbrauch fehlen.", "zaehler", ["strom"])
    elif not j.strom.bestaetigt:
        neu("fehlt", "Strompreise und Gesamtverbrauch sind noch nicht geprüft.", "zaehler", ["strom"])
    if (j.strom.bonus or j.strom.netzpauschale) and not j.regeln.gutschriften_abziehen:
        neu("warnung", f"Die Stromrechnung enthält Gutschriften ({euro(j.strom.bonus)} Bonus, {euro(j.strom.netzpauschale)} Netzentgelt-Pauschale), die nicht an die Mieter weitergegeben werden. "
            "Einstellbar unter „Rechenregeln“.", "zaehler", ["strom"], "Gutschriften werden nicht weitergegeben")
    optional = _optionale_zaehler(j)
    leer = [z for z in j.zaehler if z.id not in optional and z.anfang is None]
    if leer:
        neu("fehlt", "Zählerstände fehlen: " + ", ".join(z.name for z in leer), "zaehler", [f"zaehler:{z.id}" for z in leer], "Zählerstände fehlen")
    fehlt = [z for z in j.zaehler if z.id not in optional and z.anfang is not None and z.ende is None]
    if fehlt:
        neu("fehlt", "Endstand fehlt, gerechnet wird mit einer Schätzung: " + ", ".join(z.name for z in fehlt), "zaehler",
            [f"zaehler:{z.id}" for z in fehlt], "Endstand fehlt")
    if w["haupt"] > 0:
        q = w["allg"] / w["haupt"]
        if q < -0.005:
            neu("warnung", f"Die Wohnungszähler zeigen zusammen {zahl(-w['allg'], 1)} m³ mehr als der Hauszähler.", "zaehler", ["zaehler:haupt"])
        elif q > 0.15:
            neu("warnung", f"{zahl(w['allg'], 1)} m³ ({prozent(q)}) des Wassers sind keiner Wohnung zugeordnet. Das ist ungewöhnlich viel, bitte die Zählerstände prüfen.",
                "zaehler", ["zaehler:haupt"])
    if j.regeln.allgemeinstrom_aus_wago and w["kwh_allgemein"] < 0:
        neu("warnung", "Wärmepumpe und Zirkulation verbrauchen laut Zählern mehr als der WAGO-Zähler.", "zaehler", ["zaehler:wago", "zaehler:shelly"])
    if 0 < j.strom.gesamt_kwh < w["wago"]:
        neu("warnung", f"Der WAGO-Zähler zeigt mit {zahl(w['wago'], 0)} kWh mehr als der Gesamtverbrauch laut Stromrechnung ({zahl(j.strom.gesamt_kwh, 0)} kWh).",
            "zaehler", ["strom", "zaehler:wago"])
    for z in j.zaehler:
        if z.ende is None or z.anfang is None or z.id in optional:
            continue
        if v[z.id] < 0:
            neu("fehlt", f"{z.name}: Der Endstand ist kleiner als der Anfangsstand.", "zaehler", [f"zaehler:{z.id}"], "Endstand ist kleiner als der Anfangsstand")
        elif z.vorjahr_verbrauch and z.vorjahr_verbrauch > 1 and not 0.5 <= v[z.id] / z.vorjahr_verbrauch <= 1.7:
            neu("warnung", f"{z.name}: {zahl(v[z.id], 1)} {z.einheit} statt {zahl(z.vorjahr_verbrauch, 1)} {z.einheit} im Vorjahr. Ablesefehler?",
                "zaehler", [f"zaehler:{z.id}"], "Starke Abweichung zum Vorjahr, Ablesefehler?")

    # ------------------------------------------------------------------ Mieter
    for i, m in enumerate(j.mieter):
        luecken = [n for n, wert in [("Name", "" if m.name == "Neuer Mieter" else m.name), ("Anrede", m.anrede), ("Straße", m.strasse), ("PLZ und Ort", m.plz_ort)] if not wert.strip()]
        if m.vorauszahlung_monat <= 0:
            luecken.append("NK-Vorauszahlung")
        if luecken:
            neu("warnung", f"{m.name}: {', '.join(luecken)} fehlt.", "mieter", [f"mieter:{i}"])
    grenzen = [t for m in j.mieter for t in (m.von - timedelta(days=1), m.bis)]
    for i, a in enumerate(j.zwischenablesungen):
        ziel = [f"zwischen:{i}"]
        ohne = [j.z(z).name for z in ZAEHLER_MIETER if z not in a.staende]
        if ohne:
            neu("warnung", f"Zwischenablesung {datum(a.datum)}: {', '.join(ohne)} fehlt.", "mieter", ziel)
        falsch = [j.z(z).name for z, wert in a.staende.items() if wert < j.z(z).start or (j.z(z).ende is not None and wert > j.z(z).ende)]
        if falsch:
            neu("fehlt", f"Zwischenablesung {datum(a.datum)}: {', '.join(falsch)} liegt nicht zwischen Anfangs- und Endstand.", "mieter", ziel)
        if not any(abs((a.datum - t).days) <= TOLERANZ_TAGE for t in grenzen):
            neu("warnung", f"Die Zwischenablesung vom {datum(a.datum)} passt zu keinem Ein- oder Auszug.", "mieter", ziel)
    o = j.objekt
    luecken = [n for n, wert in [("Vermieter", o.vermieter), ("Straße", o.strasse), ("PLZ und Ort", o.plz_ort), ("Ort im Briefkopf", o.ort), ("Grußzeile", o.gruss),
                                 ("Gesamtwohnfläche", o.gesamtflaeche), ("Fläche Mietwohnung", o.wohnflaeche)] if not wert]
    if luecken:
        neu("fehlt", f"Haus und Vermieter: {', '.join(luecken)} fehlt.", "mieter", ["haus"])

    # ------------------------------------------------------------------ Belege
    vorhanden = {b.ordner for b in j.belege}
    ohne = list(dict.fromkeys(k.ordner for k in j.kosten if k.umlegen and k.berechnung != "allgemeinstrom" and k.ordner not in vorhanden))
    if ohne:
        neu("warnung", "Noch keine Belege in: " + ", ".join(ohne), "belege", [f"ordner:{o}" for o in ohne], "Beleg fehlt")
    neu("info", f"Abrechnungsfrist für {j.jahr}: Die Abrechnung muss bis {datum(date(j.jahr + 1, 12, 31))} beim Mieter sein (§ 556 Abs. 3 BGB).", "erstellen")


def fortschritt(j: Jahr) -> dict[str, tuple[int, int]]:
    """Je Seite: (erledigte, nötige) Angaben."""
    kosten = [k for k in j.kosten if k.berechnung == "betrag" and k.umlegen]
    zaehler = [z for z in j.zaehler if z.id not in _optionale_zaehler(j)]
    return {
        "kosten": (sum(k.bestaetigt and k.betrag is not None for k in kosten), len(kosten)),
        "zaehler": (sum(z.anfang is not None and z.ende is not None for z in zaehler) + (j.strom.bestaetigt and j.strom.arbeitspreis_netto > 0), len(zaehler) + 1),
        "mieter": (sum(m.bestaetigt for m in j.mieter), max(1, len(j.mieter))),
    }


@dataclass
class Vergleich:
    """Abweichung zum Vorjahr."""
    vorher: float
    jetzt: float

    @property
    def euro(self) -> float:
        return runde(self.jetzt - self.vorher)

    @property
    def anteil(self) -> float | None:
        return None if abs(self.vorher) < 0.005 else (self.jetzt - self.vorher) / self.vorher


def vorjahresvergleich(e: Ergebnis, me: MieterErgebnis, vor: Ergebnis) -> dict[str, tuple[Vergleich, Vergleich]]:
    """Je Kostenart (und "summe"): (Haus, Mieteranteil) gegenüber dem Vorjahr.

    Der Mieteranteil des Vorjahres wird auf denselben Zeitraum umgerechnet: nach Tagen, Heizung nach Gradtagen.
    """
    if not vor.mieter:
        return {}
    zeit = me.tage / e.tage
    vor_zeit = sum(m.tage for m in vor.mieter) / vor.tage
    von, bis = max(me.mieter.von, date(e.jahr, 1, 1)), min(me.mieter.bis, date(e.jahr, 12, 31))
    ergebnis, summen = {}, [0.0, 0.0]
    for p in me.posten:
        alt = [x for m in vor.mieter for x in m.posten if x.id == p.id]
        if p.schluessel == "heizung":
            anteil = vor.w["eg_hz"] * gradtage(von, bis) / 1000 + vor.w["eg_ww"] * zeit
        else:
            anteil = sum(x.kosten for x in alt) * zeit / vor_zeit
        haus = alt[0].gesamt if alt else 0.0
        ergebnis[p.id] = (Vergleich(haus, p.gesamt), Vergleich(anteil, p.kosten))
        summen[0] += haus
        summen[1] += anteil
    ergebnis["summe"] = (Vergleich(summen[0], sum(p.gesamt for p in me.posten)), Vergleich(summen[1], me.summe))
    return ergebnis


REGEL_TEXT = {
    "grundpreis_anteilig": ("Strom-Grundpreis nur anteilig der Heizung zurechnen",
                            "Aus: Der ganze Grundpreis des Stromvertrags zählt zur Heizung. An: nur der kWh-Anteil des WAGO-Zählers."),
    "allgemeinstrom_aus_wago": ("Allgemeinstrom aus dem WAGO-Zähler herausrechnen",
                                "Aus: WAGO zählt komplett als Heizungsanlage. An: Nur Wärmepumpe (Shelly) und Zirkulation zählen zur Heizung."),
    "gutschriften_abziehen": ("Strom-Gutschriften von den Heizkosten abziehen",
                              "An: Die Netzentgelt-Pauschale (§ 14a EnWG) zählt ganz zur Heizung, der Bonus mit dem kWh-Anteil der Heizung."),
    "allgemeinwasser_voll": ("Allgemeinwasser vollständig auf beide Wohnungen verteilen",
                             "Aus: wie in der Excel 2025, ein kleiner Rest bleibt bei euch. An: Der Rest wird voll nach Verbrauch verteilt."),
    "leerstand_als_person": ("Leerstand als eine Person zählen",
                             "An: Bei leerer Wohnung tragt ihr den Personenanteil. Betrifft nur Jahre mit Leerstand."),
    "prozente_runden": ("Prozentwerte zwischendurch runden",
                        "So hat die Excel 2025 gerechnet. Nur zum Nachrechnen der verschickten Abrechnung."),
}


# Nur für 2025 sinnvoll; in anderen Jahren blendet die Oberfläche die Regel aus
NUR_2025 = {"prozente_runden"}


def sichtbare_regeln(j: Jahr) -> list[str]:
    return [n for n in REGEL_TEXT if n not in NUR_2025 or j.jahr == 2025 or getattr(j.regeln, n)]


def regelvergleich(j: Jahr) -> list[tuple[str, bool, float]]:
    """Wie ändert sich die Mietersumme, wenn genau ein Schalter umgelegt wird?"""
    basis = berechne(j).summe_mieter
    zeilen = []
    for name in sichtbare_regeln(j):
        k = j.model_copy(deep=True)
        an = getattr(k.regeln, name)
        setattr(k.regeln, name, not an)
        zeilen.append((name, an, runde(berechne(k).summe_mieter - basis)))
    return zeilen
