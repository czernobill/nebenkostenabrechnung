"""python -m pytest"""
import sys
from datetime import date
from pathlib import Path

import docx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nebenkosten import ausgabe  # noqa: E402
from nebenkosten.format import lies_zahl, runde, zahl  # noqa: E402
from nebenkosten.modell import Jahr, Mieter, Zwischenablesung  # noqa: E402
from nebenkosten.rechner import ZAEHLER_MIETER, berechne, bewohnte_monate, gradtage  # noqa: E402
from nebenkosten.speicher import WURZEL, Ablage, Werkbank, leeres_jahr  # noqa: E402

ERSTDATEN, BEISPIEL = WURZEL / "erstdaten", WURZEL / "beispiel"

EIGENE = (ERSTDATEN / "2025.json").exists()
nur_eigene = pytest.mark.skipif(not EIGENE, reason="eigene Erstdaten liegen nicht im Repository")


@pytest.fixture
def j25():
    return Jahr.model_validate_json(((ERSTDATEN if EIGENE else BEISPIEL) / "2025.json").read_text(encoding="utf-8"))


@pytest.fixture
def j26(j25):
    """Vollständiges Folgejahr mit denselben Kosten und Verbräuchen."""
    j, e = leeres_jahr(2026, j25), berechne(j25)
    for k, alt in zip(j.kosten, j25.kosten):
        k.betrag, k.vorjahr, k.bestaetigt = alt.betrag, e.kosten[k.id], True
    for z, alt in zip(j.zaehler, j25.zaehler):
        v = alt.ende - alt.anfang
        z.anfang, z.vorjahr_verbrauch = alt.ende, v
        z.ende = z.anfang + v
    j.strom = j25.strom.model_copy()
    j.mieter[0].bestaetigt = True
    return j


@nur_eigene
def test_2025_auf_den_cent_wie_verschickt(j25):
    m = berechne(j25).mieter[0]
    assert {p.id: p.kosten for p in m.posten} == {
        "grundsteuer": 286.67, "trinkwasser": 297.77, "schmutzwasser": 169.27, "niederschlagswasser": 48.22,
        "stadtraumservice": 82.20, "heizung": 637.05, "allgemeinstrom": 32.40, "schornsteinfeger": 0, "versicherungen": 289.98}
    assert (m.summe, m.saldo) == (1843.56, 556.44)


def test_neues_jahr_ist_leer(j25):
    j = leeres_jahr(2026, j25)
    assert all(k.betrag is None and k.vorjahr is None and k.rechnungsdatum is None for k in j.kosten)
    assert all(z.anfang is None and z.ende is None and z.prognose is None for z in j.zaehler)
    assert j.strom.arbeitspreis_netto == j.strom.gesamt_kwh == 0 and not j.belege and not j.zwischenablesungen
    assert j.objekt.wohnflaeche == j25.objekt.wohnflaeche and j.mieter[0].name == j25.mieter[0].name and not j.mieter[0].bestaetigt
    assert not j.regeln.prozente_runden and next(k for k in j.kosten if k.id == "niederschlagswasser").schluessel == "flaeche"
    e = berechne(j)
    assert e.ist_entwurf and e.kosten["heizung"] == 0
    leer = leeres_jahr(2030)
    assert not leer.mieter and berechne(leer).ist_entwurf


def test_gespeichert_wird_nur_auf_wunsch(tmp_path, j25):
    a = Ablage(tmp_path)
    w = Werkbank(a)
    w.einlegen(j25)
    assert w.jahre() == [2025] and a.jahre() == [] and w.ungespeichert(2025)
    w.speichern(2025)
    assert a.jahre() == [2025] and not w.ungespeichert(2025)
    w.oeffnen(2025).kosten[0].betrag = 1
    assert w.ungespeichert(2025) and a.laden(2025).kosten[0].betrag != 1
    w.verwerfen(2025)
    assert w.oeffnen(2025).kosten[0].betrag != 1 and not w.ungespeichert(2025)
    # Neu beginnen ersetzt den gespeicherten Stand erst beim Speichern
    w.einlegen(leeres_jahr(2025, w.oeffnen(2025)))
    assert w.oeffnen(2025).kosten[0].betrag is None and a.laden(2025).kosten[0].betrag
    w.speichern(2025)
    assert a.laden(2025).kosten[0].betrag is None


def test_loeschen_laesst_belege_stehen(tmp_path, j25):
    a = Ablage(tmp_path)
    w = Werkbank(a)
    for jahr in (2025, 2026):
        w.einlegen(j25 if jahr == 2025 else leeres_jahr(2026, j25))
        w.speichern(jahr)
    (tmp_path / "2025" / "MVV" / "r.pdf").write_bytes(b"1")
    w.loeschen(2025)
    w.loeschen(2026)
    assert w.jahre() == a.jahre() == []
    assert [str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*") if p.is_file()] == [str(Path("2025/MVV/r.pdf"))]
    assert not (tmp_path / "2026").exists()


def test_brief_in_ich_form_mit_hoechstens_einer_unterschrift(j25, tmp_path):
    from nebenkosten import export_word
    for betrag, satz in ((200, "Ich überweise Dir"), (1, "Bitte überweise mir")):
        j25.mieter[0].vorauszahlung_monat = betrag
        e = berechne(j25)
        d = docx.Document(str(export_word.schreibe(j25, e, e.mieter[0], tmp_path / "x.docx")))
        text = d.element.xml
        assert satz in text and "bei mir" in text and "bei uns" not in text and "{{" not in text
        assert sum("image" in r.reltype for r in d.part.rels.values()) <= 1


def test_alte_dateien_mit_option_allein_bleiben_lesbar(j25):
    import json
    roh = json.loads(j25.model_dump_json())
    roh["objekt"]["allein"], roh["objekt_folgejahr"] = True, {"allein": True, "gruss": "M"}
    j = Jahr.model_validate(roh)
    assert leeres_jahr(2026, j).objekt.gruss == "M"


def test_vollstaendiges_jahr_ist_kein_entwurf(j26):
    assert not berechne(j26).ist_entwurf


def _wechsel(j, tag):
    m = j.mieter[0]
    m.bis = tag
    j.mieter.append(Mieter(name="B", von=date.fromordinal(tag.toordinal() + 1), bis=date(j.jahr, 12, 31), monate=1))


@pytest.mark.parametrize("ablesung", [False, True])
def test_mieterwechsel_ohne_leerstand_verteilt_dieselbe_summe(j26, ablesung):
    voll = berechne(j26).summe_mieter
    _wechsel(j26, date(2026, 4, 30))
    if ablesung:
        j26.zwischenablesungen = [Zwischenablesung(datum=date(2026, 4, 30), staende={
            z: j26.z(z).anfang + 0.4 * (j26.z(z).ende - j26.z(z).anfang) for z in ZAEHLER_MIETER})]
    e = berechne(j26)
    assert [m.aufteilung for m in e.mieter] == ["ablesung" if ablesung else "schaetzung"] * 2
    assert e.summe_mieter == pytest.approx(voll, abs=0.1)
    if ablesung:
        assert e.mieter[0].f_wasser == pytest.approx(0.4)


def test_ueberschneidung_und_leerstand(j26):
    _wechsel(j26, date(2026, 6, 30))
    j26.mieter[1].von = date(2026, 6, 15)
    assert any("überschneiden" in h.text for h in berechne(j26).hinweise)
    j26.mieter[1].von = date(2026, 8, 1)
    e = berechne(j26)
    assert e.leertage == 31 and e.personentage == (j26.objekt.personen_vermieter + 1) * 365


def test_falscher_endstand_wird_gemeldet(j26):
    j26.z("kw_eg").ende = 1
    assert berechne(j26).ist_entwurf


def test_bewohnte_monate():
    f = lambda a, b: bewohnte_monate(a, b, 2026)
    assert f(date(2026, 1, 1), date(2026, 3, 31)) == 3
    assert f(date(2026, 4, 15), date(2027, 3, 31)) == 9
    assert f(date(2022, 8, 1), date(2026, 12, 31)) == 12
    assert f(date(2025, 1, 1), date(2025, 12, 31)) == 0


def test_gradtage_und_zahlen():
    assert gradtage(date(2026, 1, 1), date(2026, 12, 31)) == pytest.approx(1000)
    assert gradtage(date(2028, 1, 1), date(2028, 12, 31)) == pytest.approx(1000)
    assert lies_zahl("1.234,56 €") == 1234.56 and lies_zahl("1234.5") == 1234.5 and lies_zahl("") is None
    assert runde(2.675) == 2.68 and zahl(1234.5) == "1.234,50"
    with pytest.raises(ValueError):
        lies_zahl("abc")


def test_ablage_belege_und_ausgabe(tmp_path, j25):
    a = Ablage(tmp_path)
    a.speichern(j25)
    j = leeres_jahr(2026, j25)
    a.speichern(j)
    assert (tmp_path / "2026" / "03_Versicherungen").is_dir()
    assert not list((tmp_path / "2026").glob("02_*"))
    b1 = a.beleg_ablegen(j, "C:\\x\\Bescheid.pdf", b"1", "01_Grundsteuer")
    b2 = a.beleg_ablegen(j, "Bescheid.pdf", b"2", "01_Grundsteuer")
    assert (b1.datei, b2.datei) == ("Bescheid.pdf", "Bescheid_2.pdf")
    a.beleg_verschieben(j, b1, "alt")
    assert (tmp_path / "2026" / "alt" / "Bescheid.pdf").read_bytes() == b"1"
    (tmp_path / "2026" / "MVV" / "von Hand.pdf").write_bytes(b"3")
    (tmp_path / "2026" / "MVV" / "Thumbs.db").write_bytes(b"4")
    assert a.belege_abgleichen(j) == 1 and a.belege_abgleichen(j) == 0
    assert j.belege[-1].datei == "von Hand.pdf"
    (tmp_path / "2026" / "MVV" / "von Hand.pdf").rename(tmp_path / "2026" / "05_Strom" / "von Hand.pdf")
    assert a.belege_abgleichen(j) == 0 and j.belege[-1].ordner == "05_Strom"
    dateien = ausgabe.erzeuge(a, a.laden(2025))
    assert [d.suffix for d in dateien if d.suffix != ".pdf"] == [".docx", ".xlsx", ".html"]
    d = docx.Document(str(dateien[0]))
    from nebenkosten.format import zahl as z
    assert "{{" not in d.element.xml and z(berechne(a.laden(2025)).summe_mieter) in d.element.xml


def _reihen():
    """Monatsstände: je Tag 0,1 (Winter und Sommer gleich), letzte Ablesung 30.11.2026."""
    from datetime import timedelta
    tage = [date(2024, 12, 31) + timedelta(days=30 * i) for i in range(24)]
    r = [(t, round((t - date(2024, 12, 31)).days * 0.1, 3)) for t in tage if t <= date(2026, 11, 30)]
    return sorted(r + [(date(2025, 12, 31), 36.5)])


def test_zaehlerimport_grenzen_prognose_und_handwerte(j26):
    from nebenkosten import zaehlerimport as zi
    for z in j26.zaehler:
        z.ende = None
    _wechsel(j26, date(2026, 3, 31))
    j26.zwischenablesungen = [Zwischenablesung(datum=date(2026, 3, 31), staende={"kw_eg": 99.0})]
    reihen = {z: _reihen() for z in zi.BLAETTER if z not in ("wanne_eg", "waschbecken_eg")}
    zi.uebernehmen(j26, zi.plane(j26, reihen))
    assert j26.z("wc_og").anfang == 36.5
    assert j26.z("wc_og").prognose == pytest.approx(73.0, abs=0.05) and j26.z("wc_og").ende is None
    s = j26.zwischenablesungen[0].staende
    assert s["kw_eg"] == 99.0 and s["wc_og"] == pytest.approx(45.5, abs=0.4) and "wanne_eg" not in s
    assert zi.plane(j26, reihen) == []
    e = berechne(j26)
    assert [m.aufteilung for m in e.mieter] == ["ablesung", "ablesung"]
    assert sum(m.f_warmwasser for m in e.mieter) == pytest.approx(1)
    assert zi._datum("31.11.26") == date(2026, 11, 30) and zi._datum("??") is None


def test_gleichzeitige_aenderung_wird_nicht_ueberschrieben(tmp_path, j25):
    import os
    from nebenkosten.speicher import Konflikt
    a = Ablage(tmp_path)
    a.speichern(j25)
    x, y = a.laden(2025), a.laden(2025)
    y.bemerkung = "neu"
    a.speichern(y)
    p = tmp_path / "2025" / "abrechnung.json"
    os.utime(p, ns=(p.stat().st_atime_ns, p.stat().st_mtime_ns + 10_000_000))
    with pytest.raises(Konflikt):
        a.speichern(x)
    assert a.laden(2025).bemerkung == "neu"


def test_hinweise_zeigen_auf_zeilen(j26):
    j26.z("haupt").ende = None
    j26.kosten[0].bestaetigt = False
    j26.mieter[0].bis = date(2026, 12, 30)
    e = berechne(j26)
    ziele = {z for h in e.hinweise if h.stufe != "info" for z in h.ziele}
    assert {"zaehler:haupt", f"kosten:{j26.kosten[0].id}", "mieter:0", "ordner:MVV"} <= ziele
    assert e.mieter[0].aufteilung == "ablesung"  # ein Tag vor Silvester gilt der Jahresstand
    assert all(h.reiter in ("kosten", "zaehler", "mieter", "belege", "erstellen") for h in e.hinweise)


def test_vergleich_zum_vorjahr(j25, j26):
    from nebenkosten.rechner import vorjahresvergleich
    j25.regeln.prozente_runden = False
    vor = berechne(j25)
    voll = vorjahresvergleich(berechne(j26), berechne(j26).mieter[0], vor)
    assert voll["grundsteuer"][1].euro == 0 and voll["heizung"][1].euro == 0
    _wechsel(j26, date(2026, 3, 31))
    j26.kosten[0].betrag *= 1.1
    e = berechne(j26)
    v = vorjahresvergleich(e, e.mieter[0], vor)["grundsteuer"]
    assert v[0].anteil == pytest.approx(0.1) and v[1].anteil == pytest.approx(0.1, abs=0.001)


# ------------------------------------------------ Belegerkennung (erfundene Rechnungstexte)
MVV = """Rechnung Nr. 111222333
Mannheim, 05.01.2027
Ihr Verbrauch und Ihre Kosten vom 01.01.2026 bis zum 31.12.2026
Wasser 100 m³ 300,00EUR
MVV Energie AG
1.000,50EURGesamtsumme netto 980,87 EUR; MwSt. 19,63 EUR
Ihre Wasserkosten (brutto, inkl. MwSt. 7%) 300,00EUR
01.01.26 30.06.26 Schmutzwassergebühr 181 2,00000 EUR/m³ 50,000 m³ 100,00 EUR
01.07.26 31.12.26 Schmutzwassergebühr 184 3,00000 EUR/m³ 50,000 m³ 150,50 EUR
01.01.26 31.12.26 Niederschlagswassergebühr 365 1,00000 EUR/m2/a 150,00 m2 150,00 EUR
Abfallentsorgungsgebühren gesamt: 300,00
"""
STROM = """Naturwerke GmbH
Zusammenfassung für den Zeitraum 01.01.2026 – 31.12.2026
Ihre Energiekosten für 2.000 kWh {energie} EUR
Neukundenbonus -100,00 EUR
Rechnungsnummer
{nr}
{tag}. Januar 2027
01.01.2026 – 31.12.2026 2.000 kWh 25,00 ct/kWh 500,00 EUR
01.01.2026 – 31.12.2026 365 Tag(e) 100,00 EUR/Jahr 100,00 EUR
{pausch}Summe netto 1,00 EUR
"""
KONTO = """Export Umsatzliste
16.11.26 Stadt Mannheim
123/Grundsteuer B 2026 Musterweg
-1.232,28
17.08.26 Stadt Mannheim
123/Grundsteuer B 2026 Musterweg
-232,25
17.04.25 STADT MANNHEIM
123 Grundsteuer
-24,89
18.04.25 Supermarkt
-99,99
"""


def test_mvv_rechnung_mit_preiswechsel():
    from nebenkosten import erkennung as er
    d = er._mvv(MVV)
    assert {w.ziel.split(":")[1]: w.wert for w in d.werte} == {"trinkwasser": 300, "schmutzwasser": 250.5, "niederschlagswasser": 150, "stadtraumservice": 300}
    assert d.jahr == 2026 and d.datum == date(2027, 1, 5) and all(ok for ok, _ in d.pruefungen)


def test_stromkorrektur_ersetzt_alte_rechnung(j26):
    from nebenkosten import erkennung as er
    alt = er._naturwerke(STROM.format(energie="714,00", nr="1111111", tag="8", pausch=""))
    neu = er._naturwerke("Wir haben die\\nRechnung für Ihren Stromverbrauch korrigiert.\\n".replace("\\n", "\n")
                         + STROM.format(energie="595,00", nr="2222222", tag="28", pausch="Netz Pauschale §14a EnWG\n01.01.2026 – 31.12.2026 -100,00 EUR\n"))
    liste, pruefungen = er.vorschlaege(j26, [neu, alt])
    er.uebernehmen(j26, [v for v in liste if v.auswaehlen])
    s = j26.strom
    assert (s.arbeitspreis_netto, s.grundpreis_netto, s.gesamt_kwh, s.bonus, s.netzpauschale, s.rechnungsbetrag) == (0.25, 100, 2000, 100, 119, 714)
    assert neu.korrektur and next(k for k in j26.kosten if k.id == "heizung").rechnungsdatum == date(2027, 1, 28)
    assert [v.auswaehlen for v in liste] == [True] * 6 + [False] * 6
    j26.strom.gesamt_kwh = 10 * berechne(j26).w["kwh"]
    vorher = berechne(j26).w["hz_ww"]
    j26.regeln.gutschriften_abziehen = True
    assert vorher - berechne(j26).w["hz_ww"] == pytest.approx(100 / 10 + 119)


def test_kontoauszug_nach_steuerjahr_und_falsches_jahr(j26):
    from nebenkosten import erkennung as er
    d = er._grundsteuer_kontoauszug(KONTO)
    assert {j: w[0].wert for j, w in d.werte_je_jahr.items()} == {2026: 1464.53, 2025: 24.89}
    liste, pruefungen = er.vorschlaege(j26, [d])
    assert liste[0].wert.wert == 1464.53 and any(not ok and "2 von 4" in t for ok, t in pruefungen)
    j26.jahr = 2030
    assert er.vorschlaege(j26, [d])[0] == []


def test_unlesbare_dateien():
    from nebenkosten import erkennung as er
    assert er.erkenne(b"\xff\xd8 Foto")[0] is None and er.erkenne(b"%PDF-1.4 kaputt")[0] is None
    assert lies_zahl("5.741") == 5741 and lies_zahl("0.272") == 0.272 and lies_zahl("35.61") == 35.61


def test_import_fuehrt_mehrere_blaetter_zusammen(tmp_path):
    from datetime import datetime
    from openpyxl import Workbook
    from nebenkosten import zaehlerimport as zi
    wb = Workbook()
    alt, neu = wb.active, wb.create_sheet("Badewanne_EG")
    alt.title = "Wohnungszähler_EG"
    for zeile in (["x"], ["Datum"], [datetime(2024, 12, 31), 5], [datetime(2025, 12, 31), 15]):
        alt.append(zeile)
    for zeile in (["Datum"], [datetime(2026, 3, 31), 17], [datetime(2026, 4, 30), 17.5]):
        neu.append(zeile)
    wb.save(tmp_path / "z.xlsx")
    r = zi.lies(tmp_path / "z.xlsx")["wanne_eg"]
    assert [w for _, w in r] == [5, 15, 17, 17.5]
    assert zi.stand_am(r, date(2026, 3, 31)) == (17, "abgelesen 31.03.2026")
    assert zi._wie_vorjahr(r, 2026)[0] == pytest.approx(17.5 + 10 * 245 / 365, abs=0.001)


VORGABEN = {
    "objekt": {"2025": {"vermieter": "V", "personen_vermieter": 3}, "2026": {"personen_vermieter": 4}},
    "mieter": [{"name": "A", "von": None, "bis": "2026-03-31", "werte": {"2025": {"strasse": "S", "personen": 1}, "2026": {"personen": 2}}},
               {"name": "B", "von": "2026-05-01", "bis": None, "werte": {"2026": {"vorauszahlung_monat": 200}}}],
    "schluessel": {"2025": {"schmutzwasser": "wasser"}, "2026": {"schmutzwasser": "flaeche"}},
}


def test_vorgaben_fuellen_haus_und_mieter(j25):
    zeit = lambda j: [(m.name, m.von.isoformat()[5:], m.bis.isoformat()[5:], m.monate, m.personen) for m in j.mieter]
    schluessel = lambda j: next(k.schluessel for k in j.kosten if k.id == "schmutzwasser")
    for quelle in (None, j25):
        assert zeit(leeres_jahr(2024, quelle, VORGABEN)) == [("A", "01-01", "12-31", 12, 1)]
        j = leeres_jahr(2026, quelle, VORGABEN)
        assert zeit(j) == [("A", "01-01", "03-31", 3, 2), ("B", "05-01", "12-31", 8, 1)]
        assert j.mieter[0].strasse == "S" and (j.objekt.vermieter, j.objekt.personen_vermieter) == ("V", 4) and schluessel(j) == "flaeche"
        j = leeres_jahr(2027, quelle, VORGABEN)
        assert zeit(j) == [("B", "01-01", "12-31", 12, 1)] and not j.mieter[0].bestaetigt
    assert schluessel(leeres_jahr(2025, None, VORGABEN)) == "wasser"


def test_vorgaben_merken_und_einsetzen(tmp_path):
    import json
    from nebenkosten import vorgaben as vg
    datei = tmp_path / "v.json"
    datei.write_text(json.dumps(VORGABEN), encoding="utf-8")
    j = leeres_jahr(2028, None, vg.lies(datei))
    j.mieter[0].bis = date(2028, 6, 30)
    j.mieter.append(Mieter(name="C", von=date(2028, 7, 1), bis=date(2028, 12, 31), personen=3))
    j.objekt.telefon = "1"
    vg.merken(j, datei)
    v = vg.lies(datei)
    assert [m.name for m in vg.mieter(v, 2027)] == ["B"] and [m.name for m in vg.mieter(v, 2029)] == ["C"]
    assert [(m.name, m.von, m.bis, m.monate, m.personen) for m in vg.mieter(v, 2028)] == [("B", date(2028, 1, 1), date(2028, 6, 30), 6, 1), ("C", date(2028, 7, 1), date(2028, 12, 31), 6, 3)]
    assert vg.objekt(v, 2029).telefon == "1" and vg.objekt(v, 2027).telefon == ""
    alt = leeres_jahr(2025)
    alt.mieter = [Mieter(name="a", strasse="falsch", von=date(2025, 1, 1), bis=date(2025, 12, 31), personen=5, vorauszahlung_monat=220)]
    vg.einsetzen(alt, v)
    assert (alt.mieter[0].strasse, alt.mieter[0].personen, alt.mieter[0].vorauszahlung_monat) == ("S", 5, 220)


def test_alter_zaehler_zirkulation_entfaellt(j25):
    import json
    roh = json.loads(j25.model_dump_json())
    roh["zaehler"].append({"id": "zirkulation", "name": "Zirkulation", "einheit": "kWh", "gruppe": "strom", "anfang": 0, "ende": 50})
    j = Jahr.model_validate(roh)
    assert len(j.zaehler) == len(j25.zaehler) and berechne(j).mieter[0].saldo == berechne(j25).mieter[0].saldo


def test_speichern_unter_eigenem_namen(tmp_path, j25):
    from nebenkosten.speicher import speichername
    a = Ablage(tmp_path)
    w = Werkbank(a)
    w.einlegen(j25)
    w.speichern(2025)
    w.oeffnen(2025).kosten[0].betrag = 1
    w.speichern_unter(2025, "Korrektur")
    assert w.name(2025) == "Korrektur" and not w.ungespeichert(2025) and set(a.speicherungen(2025)) == {"", "Korrektur"}
    w.oeffnen(2025).kosten[0].betrag = 2
    w.speichern(2025)
    assert a.laden(2025, "").kosten[0].betrag == 929.03 or not EIGENE
    assert a.laden(2025, "").kosten[0].betrag != 2 and a.laden(2025, "Korrektur").kosten[0].betrag == 2
    # Der Vorjahresvergleich folgt der geladenen Speicherung
    vj = lambda: (w.einlegen(leeres_jahr(2026)), w.oeffnen(2026).kosten[0].vorjahr)[1]
    assert vj() == 2
    w.laden(2025, "")
    assert vj() != 2 and w.oeffnen(2025).kosten[0].betrag != 2
    w.loeschen(2025, "")
    assert a.speicherungen(2025) == ["Korrektur"] and a.jahre() == [2025] and w.oeffnen(2025).kosten[0].betrag == 2
    w.loeschen(2025)
    assert a.jahre() == []
    assert speichername("standard", []) == "" and speichername("KORREKTUR", ["Korrektur"]) == "Korrektur" and speichername("a/b: c?", []) == "a-b- c-"
    for falsch in (" . ", "CON"):
        with pytest.raises(ValueError):
            speichername(falsch, [])


def test_import_meldet_widersprueche(tmp_path):
    from datetime import datetime
    from openpyxl import Workbook
    from nebenkosten import zaehlerimport as zi
    wb = Workbook()
    alt, neu, gut = wb.active, wb.create_sheet("Badewanne_EG"), wb.create_sheet("KW_EG")
    alt.title = "Wohnungszähler_EG"
    for zeile in (["x"], ["Datum"], [datetime(2025, 12, 31), 15]):
        alt.append(zeile)
    for zeile in (["Datum"], [datetime(2025, 12, 31), 35], [datetime(2026, 3, 31), 17]):
        neu.append(zeile)
    for zeile in (["Datum"], [datetime(2025, 12, 31), 1], [datetime(2026, 3, 31), 1]):
        gut.append(zeile)
    wb.save(tmp_path / "z.xlsx")
    p = {}
    zi.lies(tmp_path / "z.xlsx", p)
    assert list(p) == ["wanne_eg"] and len(p["wanne_eg"]) == 2


def test_pdf_aus_word(tmp_path, j25, monkeypatch):
    from nebenkosten import export_pdf, export_word
    e = berechne(j25)
    brief = export_word.schreibe(j25, e, e.mieter[0], tmp_path / "Brief Müller.docx")
    if export_pdf._word_da() or export_pdf._libreoffice():
        from pypdf import PdfReader
        pdf = export_pdf.schreibe(brief)
        assert pdf.name == "Brief Müller.pdf" and zahl(e.summe_mieter) in "".join(s.extract_text() for s in PdfReader(pdf).pages)
    # Ohne Word und LibreOffice bleibt keine veraltete PDF liegen
    monkeypatch.setattr(export_pdf, "_word_da", lambda: False)
    monkeypatch.setattr(export_pdf, "_libreoffice", lambda: None)
    (tmp_path / "Brief Müller.pdf").write_bytes(b"alt")
    assert export_pdf.schreibe(brief) is None and not (tmp_path / "Brief Müller.pdf").exists()
