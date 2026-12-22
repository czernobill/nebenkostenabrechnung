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
from nebenkosten.speicher import BEISPIEL, ERSTDATEN, Ablage, folgejahr  # noqa: E402

EIGENE = (ERSTDATEN / "2025.json").exists()
nur_eigene = pytest.mark.skipif(not EIGENE, reason="eigene Erstdaten liegen nicht im Repository")


@pytest.fixture
def j25():
    return Jahr.model_validate_json(((ERSTDATEN if EIGENE else BEISPIEL) / "2025.json").read_text(encoding="utf-8"))


@pytest.fixture
def j26(j25):
    j = folgejahr(j25)
    for z in j.zaehler:
        z.ende = z.anfang + (z.vorjahr_verbrauch or 0)
    for k in j.kosten:
        k.bestaetigt = True
    j.strom.bestaetigt = j.mieter[0].bestaetigt = True
    return j


@nur_eigene
def test_2025_auf_den_cent_wie_verschickt(j25):
    m = berechne(j25).mieter[0]
    assert {p.id: p.kosten for p in m.posten} == {
        "grundsteuer": 286.67, "trinkwasser": 297.77, "schmutzwasser": 169.27, "niederschlagswasser": 48.22,
        "stadtraumservice": 82.20, "heizung": 637.05, "allgemeinstrom": 32.40, "schornsteinfeger": 0, "versicherungen": 289.98}
    assert (m.summe, m.saldo) == (1843.56, 556.44)


@nur_eigene
def test_folgejahr_uebernimmt_vorjahreswerte(j25):
    j = folgejahr(j25)
    assert j.z("haupt").anfang == 574.67 and j.z("haupt").ende is None
    assert j.kosten[0].betrag == 929.03 and not j.kosten[0].bestaetigt
    schluessel = {k.id: k.schluessel for k in j.kosten}
    assert schluessel["niederschlagswasser"] == schluessel["schmutzwasser"] == "flaeche"
    assert schluessel["trinkwasser"] == "wasser"
    assert not j.regeln.prozente_runden
    assert j.z("kw_eg").vorjahr_verbrauch == 25.436
    assert berechne(j).ist_entwurf


@nur_eigene
def test_absenderwechsel_im_folgejahr(j25, j26, tmp_path):
    from nebenkosten import export_word
    for j, allein in ((j25, False), (j26, True)):
        e = berechne(j)
        d = docx.Document(str(export_word.schreibe(j, e, e.mieter[0], tmp_path / "x.docx")))
        text = d.element.xml
        assert ("Ich überweise" in text) == allein and ("bei mir" in text) == allein
        assert sum("image" in r.reltype for r in d.part.rels.values()) == (1 if allein else 2)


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


def test_ablage_belege_und_ausgabe(tmp_path):
    a = Ablage(tmp_path)
    a.erstdaten_uebernehmen()
    j = a.neues_jahr(2026)
    assert (tmp_path / "2026" / "03_Versicherungen").is_dir()
    assert not list((tmp_path / "2026").glob("02_*"))
    b1 = a.beleg_ablegen(j, "C:\\x\\Bescheid.pdf", b"1", "01_Grundsteuer")
    b2 = a.beleg_ablegen(j, "Bescheid.pdf", b"2", "01_Grundsteuer")
    assert (b1.datei, b2.datei) == ("Bescheid.pdf", "Bescheid_2.pdf")
    a.beleg_verschieben(j, b1, "alt")
    assert (tmp_path / "2026" / "alt" / "Bescheid.pdf").read_bytes() == b"1"
    dateien = ausgabe.erzeuge(a, a.laden(2025))
    assert [d.suffix for d in dateien] == [".docx", ".xlsx", ".html"]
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


def test_gleichzeitige_aenderung_wird_nicht_ueberschrieben(tmp_path):
    import os
    from nebenkosten.speicher import Konflikt
    a = Ablage(tmp_path)
    a.erstdaten_uebernehmen()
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
