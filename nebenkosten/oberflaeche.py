"""Lokale Browser-Oberfläche (NiceGUI). Gespeichert wird nur über den Knopf „Speichern“."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import webbrowser
from datetime import date, datetime
from pathlib import Path

from fastapi.responses import HTMLResponse
from nicegui import app, ui, run

from . import ausgabe, dashboard, erkennung, zaehlerimport, vorgaben
from .format import datum, euro, lies_zahl, zahl
from .modell import ORDNER, ORDNER_BEI_BEDARF, SCHLUESSEL_TEXT, Jahr, Kostenart, Mieter, Zwischenablesung
from .rechner import REGEL_TEXT, ZAEHLER_MIETER, fortschritt, Vergleich, berechne, bewohnte_monate, endstand, regelvergleich, sichtbare_regeln
from .speicher import STANDARD, Ablage, Konflikt, Werkbank, leeres_jahr, speichername

ablage: Ablage
werkbank: Werkbank
CSS = Path(__file__).parent / "vorlagen" / "oberflaeche.css"
SCHLUESSEL = {"flaeche": "Wohnfläche", "personen": "Personen", "wasser": "Wasserverbrauch"}
BELEGORDNER = {o: o for o in [*ORDNER, *ORDNER_BEI_BEDARF]}


def _vorjahr(jahr: int) -> Jahr | None:
    return ablage.laden(jahr - 1) if jahr - 1 in ablage.jahre() else None


def gehe_zu_seite(url: str) -> None:
    """Innerhalb der Software wechseln. Offene Änderungen bleiben dabei erhalten, deshalb ohne Rückfrage des Browsers."""
    ui.run_javascript(f"window.nkUngespeichert = false; window.location.href = {json.dumps(url)}")


def _oeffne(pfad: Path) -> None:
    """Datei oder Ordner mit dem Standardprogramm des Rechners öffnen."""
    if sys.platform == "win32":
        os.startfile(pfad)  # noqa: S606
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(pfad)])


@app.get("/dashboard/{jahr}")
def dashboard_seite(jahr: int) -> HTMLResponse:
    if jahr not in werkbank.jahre():
        return HTMLResponse("Dieses Jahr gibt es nicht.", status_code=404)
    j = werkbank.oeffnen(jahr)
    return HTMLResponse(dashboard.html(j, berechne(j), _vorjahr(jahr), eingebettet=True))


class Seite:
    def __init__(self, jahr: int):
        self.j = werkbank.oeffnen(jahr)
        self.e = berechne(self.j)
        self.live: list = []  # (Element, Funktion): nach jeder Änderung erneuern, solange das Element existiert

    # ------------------------------------------------------------- Hilfsmittel
    def geaendert(self) -> None:
        self.e = berechne(self.j)
        self.live = [(el, f) for el, f in self.live if not el.is_deleted]
        for el, f in list(self.live):
            if not el.is_deleted:
                f()

    def folge(self, element, f) -> None:
        """Anzeige jetzt füllen und nach jeder Änderung erneuern."""
        f()
        self.live.append((element, f))

    # ------------------------------------------------ Fehler und fehlende Werte
    def markiere(self, zeile, *ziele: str) -> None:
        """Zeile einfärben und Meldung zeigen, solange es Hinweise zu einem der Ziele gibt."""
        with zeile:
            meldung = ui.label().classes("nk-meldung")

        def zeigen():
            treffer = [h for h in self.e.hinweise if h.stufe != "info" and set(h.ziele) & set(ziele)]
            fehlt = any(h.stufe == "fehlt" for h in treffer)
            zeile.classes(remove="nk-fehlt nk-warnung", add="nk-fehlt" if fehlt else "nk-warnung" if treffer else "")
            meldung.set_text("\n".join(dict.fromkeys(h.kurz or h.text for h in treffer)))
            meldung.set_visibility(bool(treffer))
        self.folge(zeile, zeigen)

    def meldungen(self, reiter: str) -> None:
        """Alles, was auf dieser Seite fehlt oder nicht stimmt, gesammelt am Seitenanfang."""
        liste = ui.column().classes("nk-liste")

        def zeigen():
            liste.clear()
            with liste:
                treffer = sorted((h for h in self.e.hinweise if h.reiter == reiter and h.stufe != "info"), key=lambda h: h.stufe != "fehlt")
                for h in treffer:
                    with ui.row().classes(f"items-start gap-3 no-wrap nk-{h.stufe}"):
                        ui.icon("error" if h.stufe == "fehlt" else "help").classes("text-xl").style(f"color:var(--{'fehlt' if h.stufe == 'fehlt' else 'warn'})")
                        ui.label(h.text)
                if not treffer:
                    with ui.row().classes("items-center gap-3 nk-ok"):
                        ui.icon("check_circle").classes("text-xl")
                        ui.label("Auf dieser Seite ist alles vollständig.")
        self.folge(liste, zeigen)

    def zahl_am_reiter(self, reiter: str) -> None:
        marke = ui.label().classes("nk-zahl")

        def zeigen():
            stufen = [h.stufe for h in self.e.hinweise if h.reiter == reiter and h.stufe != "info"]
            # Zählt betroffene Zeilen, nicht Meldungen
            zeilen = {z for h in self.e.hinweise if h.reiter == reiter and h.stufe != "info" for z in (h.ziele or (h.text,))}
            marke.set_text(str(len(zeilen)))
            marke.set_visibility(bool(stufen))
            marke.classes(remove="nur-warnung", add="" if "fehlt" in stufen else "nur-warnung")
        self.folge(marke, zeigen)

    def zahlfeld(self, label, objekt, feld, *, stellen=2, einheit="", leer_ok=False, breite="w-40", danach=None, platzhalter="", minimum=0, nullen_leer=False):
        """Eingabefeld für deutsche Zahlen (1.234,56). Übernimmt beim Verlassen des Felds."""
        lesen = (lambda: objekt.get(feld)) if isinstance(objekt, dict) else (lambda: getattr(objekt, feld))

        def anzeige():
            w = lesen()
            return "" if w is None or (w == 0 and nullen_leer) else zahl(w, stellen, fest=stellen == 2)

        def uebernehmen():
            if inp.value == anzeige():
                return
            try:
                wert = lies_zahl(inp.value)
                if wert is None and nullen_leer:
                    wert = 0.0
                if wert is None and not leer_ok:
                    raise ValueError("Bitte eine Zahl eingeben")
                if wert is not None and wert < minimum:
                    raise ValueError("Der Wert darf nicht negativ sein")
            except ValueError as f:
                text = str(f) if str(f).startswith(("Bitte", "Der")) else "Bitte eine Zahl eingeben, z. B. 1.234,56"
                inp.props(f'error error-message="{text}"')
                return
            inp.props(remove="error error-message")
            if isinstance(objekt, dict):
                objekt.pop(feld, None) if wert is None else objekt.__setitem__(feld, wert)
            else:
                setattr(objekt, feld, wert)
            if danach:
                danach()
            inp.value = anzeige()
            self.geaendert()

        platzhalter = platzhalter or ("0" if leer_ok or nullen_leer else "")
        inp = ui.input(label, value=anzeige(), placeholder=platzhalter).classes(breite).props(f'dense outlined suffix="{einheit}" inputmode=decimal {"stack-label" if platzhalter else ""}')
        inp.on("blur", uebernehmen).on("keydown.enter", uebernehmen)
        return inp

    def textfeld(self, label, objekt, feld, breite="w-64"):
        def uebernehmen():
            if inp.value != getattr(objekt, feld):
                setattr(objekt, feld, inp.value or "")
                self.geaendert()
        inp = ui.input(label, value=getattr(objekt, feld)).classes(breite).props("dense outlined").on("blur", uebernehmen)
        return inp

    def datumsfeld(self, label, objekt, feld, leer_ok=False, danach=None):
        def uebernehmen():
            try:
                wert = date.fromisoformat(inp.value) if inp.value else None
            except ValueError:
                return
            if (wert is None and not leer_ok) or wert == getattr(objekt, feld) or (wert and wert.year < 1990):
                return
            setattr(objekt, feld, wert)
            if danach:
                danach()
            self.geaendert()
        w = getattr(objekt, feld)
        inp = ui.input(label, value=w.isoformat() if w else "").props("type=date dense outlined stack-label").classes("w-40")
        inp.on("blur", uebernehmen)
        return inp

    def haken(self, objekt, text="geprüft"):
        def setzen(ev):
            if objekt.bestaetigt != ev.value:
                objekt.bestaetigt = ev.value
                self.geaendert()
        box = ui.checkbox(text, value=objekt.bestaetigt, on_change=setzen)
        self.folge(box, lambda: box.set_value(objekt.bestaetigt))
        return box

    def titel(self, text, erklaerung=""):
        ui.label(text).classes("nk-titel")
        if erklaerung:
            ui.label(erklaerung).classes("text-sm text-gray-600 dark:text-gray-400 max-w-3xl")

    # -------------------------------------------------------------- Reiter
    def uebersicht(self):
        rahmen = ui.element("iframe").props(f'src="/dashboard/{self.j.jahr}" title="Übersicht"').classes("w-full border-0").style("height:calc(100vh - 185px)")
        self.live.append((rahmen, lambda: rahmen.run_method("setAttribute", "src", f"/dashboard/{self.j.jahr}")))

    def mieteranteil(self, k: Kostenart | None):
        """Anteil des Mieters an einer Kostenart (None: Summe), aktualisiert sich bei jeder Eingabe."""
        with ui.column().classes("w-40 gap-0"):
            if k:
                ui.label("Mieteranteil").classes("text-xs text-gray-600 dark:text-gray-400")
            betrag = ui.label().classes("font-medium")
            details = ui.label().classes("text-xs whitespace-pre-line text-gray-600 dark:text-gray-400")

        def zeigen():
            e = self.e
            if k is None:
                werte = [(m.mieter.name, m.summe, "") for m in e.mieter]
            else:
                werte = [(m.mieter.name, p.kosten, p.anteil_text) for m in e.mieter for p in m.posten if p.id == k.id]
            betrag.set_text(euro(sum(w for _, w, _ in werte)))
            if k and not k.umlegen:
                text = "wird nicht umgelegt"
            elif len(werte) == 1:
                text = werte[0][2]
            else:
                text = "\n".join(f"{n}: {euro(w)}" for n, w, _ in werte)
            details.set_text(text)
        self.folge(details, zeigen)

    @ui.refreshable_method
    def kosten(self):
        j = self.j
        self.titel("Kosten des Hauses", "Die Beträge kommen aus den eingelesenen Rechnungen. Du kannst sie auch von Hand eintragen.")
        self.meldungen("kosten")
        with ui.column().classes("nk-block"):
            self._kostenzeilen()

    def _kostenzeilen(self):
        j = self.j
        for k in j.kosten:
            with ui.row().classes("items-center gap-3 nk-zeile") as zeile:
                with ui.column().classes("w-48 gap-0"):
                    ui.label(k.name).classes("font-medium")
                    if k.notiz:
                        ui.label(k.notiz).classes("text-xs text-gray-600 dark:text-gray-400")
                with ui.column().classes("w-40 gap-0"):
                    if k.berechnung == "betrag":
                        self.zahlfeld("Betrag", k, "betrag", einheit="€", leer_ok=True, danach=lambda k=k: setattr(k, "bestaetigt", k.betrag is not None)).classes("nk-ziel")
                    else:
                        lab = ui.label().classes("w-40 text-right pr-3")
                        self.folge(lab, lambda lab=lab, k=k: lab.set_text(euro(self.e.kosten[k.id])))
                    if k.vorjahr is not None:
                        vj = ui.label().classes("w-40 text-right pr-3 text-xs whitespace-pre-line text-gray-600 dark:text-gray-400")

                        def zum_vorjahr(vj=vj, k=k):
                            if k.vorjahr is None or not self.e.kosten[k.id]:
                                vj.set_text("" if k.vorjahr is None else f"Vorjahr: {euro(k.vorjahr)}")
                                return
                            v = Vergleich(k.vorjahr, self.e.kosten[k.id])
                            vj.set_text(f"Vorjahr: {euro(k.vorjahr)}" + ("" if v.euro == 0 else f"\n{dashboard.abweichung_euro(v)}, {dashboard.abweichung_prozent(v)}"))
                        self.folge(vj, zum_vorjahr)
                self.mieteranteil(k)
                if k.berechnung == "betrag":
                    def wechsel(ev, k=k):
                        k.schluessel = ev.value
                        self.geaendert()
                    ui.select(SCHLUESSEL, value=k.schluessel, label="Schlüssel", on_change=wechsel).props("dense outlined").classes("w-40")
                    self.datumsfeld("Rechnungsdatum", k, "rechnungsdatum", leer_ok=True)

                    def umlage(ev, k=k):
                        k.umlegen = ev.value
                        self.geaendert()
                    with ui.column().classes("gap-0"):
                        ui.checkbox("umlegen", value=k.umlegen, on_change=umlage).props("dense")
                        self.haken(k).props("dense")
                    if k.id.startswith("eigene_"):
                        def weg(k=k):
                            j.kosten.remove(k)
                            self.geaendert()
                            self.kosten.refresh()
                        ui.button(icon="delete", on_click=weg).props("flat round dense aria-label=Entfernen")
                else:
                    ui.label("wird aus „Zähler und Strom“ berechnet" if k.berechnung == "heizung" else "Pauschale je m²").classes("text-sm text-gray-600 dark:text-gray-400")
            self.markiere(zeile, f"kosten:{k.id}", *(["strom"] if k.berechnung == "heizung" else []))
        with ui.row().classes("items-center gap-3 nk-zeile"):
            ui.label("Summe Mieteranteil").classes("w-48 font-medium")
            ui.label().classes("w-40")
            self.mieteranteil(None)
        with ui.row().classes("items-center gap-3 mt-3"):
            self.zahlfeld("Allgemeinstrom-Pauschale", j, "allgemeinstrom_satz", stellen=4, einheit="€/m² je Monat", breite="w-64")
            neu = ui.input("Weitere Kostenart").props("dense outlined")

            def dazu():
                name = (neu.value or "").strip()
                if not name:
                    ui.notify("Bitte zuerst einen Namen eingeben.")
                    return
                nummer = 1 + max([int(k.id.split("_")[1]) for k in j.kosten if k.id.startswith("eigene_")] or [0])
                j.kosten.append(Kostenart(id=f"eigene_{nummer}", name=name, bestaetigt=False))
                self.geaendert()
                self.kosten.refresh()
            ui.button("Hinzufügen", on_click=dazu).props("outline")

    def zaehler(self):
        j = self.j
        self.titel("Zählerstände", "Die Stände kommen aus deiner Excel-Datei oder von Hand. Fehlt nur der Endstand, rechnet die Software mit einer Schätzung und kennzeichnet das Ergebnis als Entwurf.")
        with ui.row().classes("items-center gap-3 mt-2"):
            pfad = self.textfeld("Excel-Datei mit Ablesungen", j, "zaehlerdatei", "w-[32rem] max-w-full")
            ui.button("Zählerstände einlesen", on_click=lambda: self.einlesen(pfad.value)).props("outline")
        self.meldungen("zaehler")
        for gruppe, name in [("wasser", "Wasser"), ("strom", "Strom"), ("waerme", "Wärmemenge")]:
            with ui.column().classes("nk-block"):
                ui.label(name).classes("nk-titel")
                self._zaehlerzeilen(gruppe)
        with ui.column().classes("nk-block"):
            self._stromrechnung()

    def _zaehlerzeilen(self, gruppe: str):
        j = self.j
        for z in [z for z in j.zaehler if z.gruppe == gruppe]:
            with ui.row().classes("items-center gap-3 nk-zeile") as zeile:
                ui.label(z.name).classes("w-56")
                self.zahlfeld("Stand Anfang", z, "anfang", stellen=3, einheit=z.einheit, leer_ok=True).classes("nk-ziel" if z.anfang is None else "")
                self.zahlfeld("Stand Ende", z, "ende", stellen=3, einheit=z.einheit, leer_ok=True,
                              platzhalter=f"ca. {zahl(endstand(j, z.id), 1)}" if z.anfang is not None and (z.vorjahr_verbrauch or z.prognose is not None) else "").classes("nk-ziel")
                lab = ui.label().classes("text-sm w-96")

                def zeigen(z=z, lab=lab):
                    v = endstand(j, z.id) - z.start
                    if z.anfang is None and z.ende is None:
                        lab.set_text(f"Vorjahr {zahl(z.vorjahr_verbrauch, 1)} {z.einheit}" if z.vorjahr_verbrauch else "")
                        return
                    vj = f", Vorjahr {zahl(z.vorjahr_verbrauch, 1 if z.einheit != 'MWh' else 3)}" if z.vorjahr_verbrauch is not None else ""
                    lab.set_text(f"{'Verbrauch' if z.ende is not None else 'geschätzt'}: {zahl(v, 3)} {z.einheit}{vj}" + (f" ({z.prognose_text})" if z.ende is None and z.prognose_text else ""))
                    lab.classes(replace="text-sm w-96 " + ("text-red-700 dark:text-red-300" if v < 0 else "" if z.ende is not None else "text-gray-600 dark:text-gray-400"))
                self.folge(lab, zeigen)
            self.markiere(zeile, f"zaehler:{z.id}")

    def _stromrechnung(self):
        s = self.j.strom
        pruef = lambda: setattr(s, "bestaetigt", True)
        self.titel("Stromrechnung", "Preise netto, wie auf der Rechnung. Der Bruttobetrag dient nur zur Kontrolle.")
        with ui.row().classes("items-center gap-3 nk-zeile") as zeile:
            self.textfeld("Versorger", s, "versorger", "w-48")
            self.zahlfeld("Arbeitspreis netto", s, "arbeitspreis_netto", stellen=6, nullen_leer=True, einheit="€/kWh", danach=pruef, breite="w-48")
            self.zahlfeld("Grundpreis netto", s, "grundpreis_netto", nullen_leer=True, einheit="€/Jahr", danach=pruef, breite="w-44")
            self.zahlfeld("Gesamtverbrauch", s, "gesamt_kwh", stellen=3, nullen_leer=True, einheit="kWh", danach=pruef, breite="w-44")
            self.zahlfeld("Kosten brutto vor Gutschriften", s, "rechnungsbetrag", einheit="€", leer_ok=True, breite="w-60")
            self.zahlfeld("Neukundenbonus brutto", s, "bonus", nullen_leer=True, einheit="€", breite="w-48")
            self.zahlfeld("Netzentgelt-Pauschale brutto", s, "netzpauschale", nullen_leer=True, einheit="€", breite="w-56")
            self.haken(s)
        self.markiere(zeile, "strom")

    def einlesen(self, pfad: str):
        """Excel-Datei lesen, Änderungen zeigen, erst nach Bestätigung übernehmen."""
        datei = Path((pfad or "").strip().strip('"'))
        if not pfad or not datei.is_file():
            ui.notify("Diese Datei wurde nicht gefunden. Bitte den vollständigen Pfad eintragen.", type="negative")
            return
        try:
            probleme: dict[str, list[str]] = {}
            reihen = zaehlerimport.lies(datei, probleme, ab=date(self.j.jahr - 2, 12, 31))
            namen = {z.id: z.name for z in self.j.zaehler}
            # Widersprüchliche Zähler bleiben außen vor, bis die Datei stimmt
            plan = zaehlerimport.plane(self.j, {k: r for k, r in reihen.items() if k not in probleme})
        except PermissionError:
            ui.notify("Die Datei ist gesperrt. Bitte in Excel schließen und noch einmal versuchen.", type="negative")
            return
        except Exception as f:  # beschädigte oder fremde Datei
            ui.notify(f"Die Datei lässt sich nicht lesen: {f}", type="negative")
            return
        if not plan and not probleme:
            ui.notify("Alles ist schon auf dem Stand der Datei.")
            return
        spalten = [{"name": n, "label": t, "field": n, "align": "right" if n in ("alt", "neu") else "left"} for n, t in
                   [("zaehler", "Zähler"), ("feld", "Feld"), ("tag", "Stichtag"), ("alt", "Bisher"), ("neu", "Neu"), ("herkunft", "Herkunft")]]
        with ui.dialog(value=True) as d, ui.card().classes("max-w-none"):
            ui.label(f"{len(plan)} Werte aus {datei.name}").classes("text-lg font-medium")
            for zid, texte in probleme.items():
                with ui.column().classes("gap-0").style("color:var(--fehlt)"):
                    ui.label(f"{namen.get(zid, zid)} wird nicht übernommen. Bitte in der Excel-Datei korrigieren und neu einlesen:").classes("font-medium")
                    for t in texte:
                        ui.label(t).classes("text-sm")
            ui.table(columns=spalten, rows=zaehlerimport.zeilen(plan), row_key="nr").props("dense flat virtual-scroll").style("max-height:60vh")

            def ja():
                zaehlerimport.uebernehmen(self.j, plan)
                self.geaendert()
                d.close()
                gehe_zu_seite(f"/?jahr={self.j.jahr}&reiter=Zähler und Strom")
            with ui.row():
                if plan:
                    ui.button("Übernehmen", on_click=ja)
                ui.button("Abbrechen" if plan else "Schließen", on_click=d.close).props("flat")

    @ui.refreshable_method
    def mieter(self):
        j = self.j
        self.titel("Mieter", "Bei Ein- oder Auszug im Jahr das Datum anpassen und den nächsten Mieter hinzufügen. Alle Anteile werden dann tagesgenau berechnet.")
        self.meldungen("mieter")
        for i, m in enumerate(list(j.mieter)):
            ok = lambda m=m: setattr(m, "bestaetigt", True)

            def zeitraum(m=m):
                """Neuer Zeitraum: Zahl der NK-Zahlungen folgt den bewohnten Monaten."""
                m.monate, m.bestaetigt = bewohnte_monate(m.von, m.bis, j.jahr), True
            with ui.column().classes("nk-block") as karte:
                with ui.row().classes("items-center gap-3"):
                    self.textfeld("Name", m, "name")
                    self.textfeld("Anrede im Brief", m, "anrede", "w-48")
                    self.textfeld("Straße", m, "strasse")
                    self.textfeld("PLZ und Ort", m, "plz_ort")

                    def weg(m=m):
                        j.mieter = [x for x in j.mieter if x is not m]
                        self.geaendert()
                        self.mieter.refresh()
                    with ui.dialog() as frage, ui.card():
                        ui.label(f"{m.name} aus {j.jahr} entfernen?")
                        with ui.row():
                            ui.button("Entfernen", on_click=lambda f=frage, w=weg: (f.close(), w()))
                            ui.button("Abbrechen", on_click=frage.close).props("flat")
                    ui.space()
                    ui.button(icon="delete", on_click=frage.open).props('flat round aria-label="Mieter entfernen"').tooltip("Mieter entfernen")
                with ui.row().classes("items-center gap-3"):
                    self.datumsfeld("Mietbeginn", m, "von", danach=zeitraum)
                    self.datumsfeld("Mietende", m, "bis", danach=zeitraum)
                    self.zahlfeld("Personen", m, "personen", stellen=1, breite="w-28", danach=ok)
                    self.zahlfeld("Kaltmiete", m, "kaltmiete", einheit="€/Monat", leer_ok=True, breite="w-44")
                    self.zahlfeld("NK-Vorauszahlung", m, "vorauszahlung_monat", einheit="€/Monat", breite="w-44", danach=ok)
                    anzahl = self.zahlfeld("Anzahl NK-Zahlungen", m, "monate", stellen=1, breite="w-44", danach=ok)
                    self.folge(anzahl, lambda f=anzahl, m=m: f.set_value(zahl(m.monate, 1, False)))
                    self.haken(m)
            self.markiere(karte, f"mieter:{i}")

        def dazu():
            von = max((m.bis for m in j.mieter), default=date(j.jahr - 1, 12, 31))
            von = date.fromordinal(von.toordinal() + 1)
            if von.year != j.jahr:
                von = date(j.jahr, 12, 31) if j.mieter else date(j.jahr, 1, 1)
                if j.mieter:
                    ui.notify("Bitte beim bisherigen Mieter zuerst das Mietende eintragen.")
                    return
            j.mieter.append(Mieter(name="Neuer Mieter", von=von, bis=date(j.jahr, 12, 31), monate=bewohnte_monate(von, date(j.jahr, 12, 31), j.jahr), plz_ort=j.objekt.plz_ort, strasse=j.objekt.strasse, bestaetigt=False))
            self.geaendert()
            self.mieter.refresh()
        ui.button("Mieter hinzufügen", on_click=dazu).props("outline")

        self.titel("Zwischenablesungen", "Zählerstände am Tag des Auszugs und am Tag vor dem Einzug. Ohne Ablesung verteilt die Software Wasser nach Tagen und Heizung nach Gradtagszahlen.")
        for i, a in enumerate(list(j.zwischenablesungen)):
            with ui.column().classes("nk-block") as karte:
                with ui.row().classes("items-center gap-3"):
                    self.datumsfeld("Abgelesen am", a, "datum")
                    for zid in ZAEHLER_MIETER:
                        z = j.z(zid)
                        self.zahlfeld(z.name, a.staende, zid, stellen=3, einheit=z.einheit, leer_ok=True, breite="w-44")

                    def weg(a=a):
                        j.zwischenablesungen = [x for x in j.zwischenablesungen if x is not a]
                        self.geaendert()
                        self.mieter.refresh()
                    ui.space()
                    ui.button(icon="delete", on_click=weg).props('flat round aria-label="Zwischenablesung löschen"').tooltip("Zwischenablesung löschen")
            self.markiere(karte, f"zwischen:{i}")

        def ablesung():
            da = {a.datum for a in j.zwischenablesungen}
            tage = sorted(set(zaehlerimport._grenzen(j)))
            if not tage:
                ui.notify(f"{j.jahr} gibt es keinen Ein- oder Auszug. Eine Zwischenablesung ist nicht nötig.")
                return
            offen = [t for t in tage if t not in da]
            if not offen:
                ui.notify("Für jeden Ein- und Auszug gibt es schon eine Zwischenablesung.")
                return
            j.zwischenablesungen.append(Zwischenablesung(datum=offen[0]))
            self.geaendert()
            self.mieter.refresh()
        ui.button("Zwischenablesung hinzufügen", on_click=ablesung).props("outline")

        o = j.objekt
        self.titel("Haus und Vermieter")
        with ui.column().classes("nk-block") as haus:
            self._haus(o)
        self.markiere(haus, "haus")

        def einsetzen():
            vorgaben.einsetzen(j, vorgaben.lies())
            self.geaendert()
            self.mieter.refresh()
            ui.notify("Haus und Mieter sind mit den Vorgaben gefüllt. Bitte noch speichern.")

        def merken():
            vorgaben.merken(j)
            self.mieter.refresh()
            ui.notify(f"Gemerkt. Neue Jahre ab {j.jahr} starten mit diesen Angaben.")
        self.titel("Vorgaben für neue Jahre", "Neue Jahre starten mit deinen gemerkten Angaben zu Vermieter, Haus und Mietern. Nach einem Umzug oder Mieterwechsel hier neu merken.")
        with ui.row().classes("items-center gap-3"):
            if vorgaben.lies():
                ui.button(f"Vorgaben in {j.jahr} einsetzen", on_click=einsetzen).props("outline").tooltip("Namen, Adressen, Flächen und Mietzeiten. Personenzahlen und Beträge, die schon eingetragen sind, bleiben.")
            ui.button("Angaben als Vorgabe merken", on_click=merken).props("outline")

    def _haus(self, o):
        with ui.row().classes("items-center gap-3"):
            self.zahlfeld("Gesamtwohnfläche", o, "gesamtflaeche", einheit="m²")
            self.zahlfeld("Fläche Mietwohnung", o, "wohnflaeche", einheit="m²")
            self.zahlfeld("Personen in deinem Haushalt", o, "personen_vermieter", stellen=1)
        with ui.row().classes("items-center gap-3"):
            for name, feld in [("Vermieter", "vermieter"), ("Straße", "strasse"), ("PLZ und Ort", "plz_ort"), ("Ort im Briefkopf", "ort"), ("Telefon", "telefon"), ("E-Mail", "email"), ("Grußzeile", "gruss")]:
                self.textfeld(name, o, feld)


    @ui.refreshable_method
    def belege(self):
        j = self.j
        self.titel("Belege", "Ordner wählen, Dateien auswählen oder hineinziehen. Sie werden in die Ordnerstruktur des Jahres kopiert, die Originale bleiben liegen.")
        self.meldungen("belege")
        with ui.row().classes("items-start gap-4 nk-block"):
            ziel = ui.select(BELEGORDNER, value=ORDNER[0], label="Ordner").props("dense outlined").classes("w-56")

            async def hoch(ev):
                b = ablage.beleg_ablegen(j, ev.file.name, await ev.file.read(), ziel.value)
                dok, _ = erkennung.erkenne(ablage.beleg_pfad(j, b).read_bytes())
                if dok:
                    erkennung.beschrifte(b, dok, j.jahr)
                ui.notify(f"{b.datei} liegt jetzt in {b.ordner}.")
                self.geaendert()
                liste.refresh()
            ui.upload(label="Dateien auswählen", multiple=True, auto_upload=True, on_upload=hoch).props("flat bordered").classes("w-96")
            ui.button("Jahresordner öffnen", on_click=lambda: _oeffne(ablage.ordner(j.jahr))).props("outline")

        @ui.refreshable
        def liste():
            nach_ordner = {}
            for b in sorted(j.belege, key=lambda b: (b.ordner, b.datei)):
                nach_ordner.setdefault(b.ordner, []).append(b)
            for o in [*ORDNER[:-1], *[o for o in nach_ordner if o not in ORDNER[:-1]]]:
                with ui.column().classes("nk-block gap-0") as block:
                    ui.label(o).classes("nk-titel")
                    if o not in nach_ordner:
                        ui.label("Noch kein Beleg abgelegt.").classes("text-sm text-gray-600 dark:text-gray-400")
                    for b in nach_ordner.get(o, []):
                        belegzeile(b)
                self.markiere(block, f"ordner:{o}")

        def belegzeile(b):
            with ui.row().classes("items-center gap-3 nk-zeile" + ("" if ablage.beleg_pfad(j, b).exists() else " nk-fehlt")):
                ui.label(b.datei).classes("w-96 break-all")
                ui.label(", ".join(x for x in [b.aussteller, b.nummer, datum(b.rechnungsdatum) if b.rechnungsdatum else ""] if x) or f"abgelegt {datum(b.hinzugefuegt)}").classes("w-80 text-sm")
                if not ablage.beleg_pfad(j, b).exists():
                    ui.label("Die Datei fehlt im Ordner").classes("nk-meldung").style("flex-basis:auto")
                    return
                ui.button("Öffnen", on_click=lambda b=b: _oeffne(ablage.beleg_pfad(j, b))).props("flat dense")

                def verschieben(ev, b=b):
                    ablage.beleg_verschieben(j, b, ev.value)
                    self.geaendert()
                    liste.refresh()
                ui.select(BELEGORDNER, value=b.ordner, label="Verschieben nach", on_change=verschieben).props("dense outlined").classes("w-52")
        liste()

    # --------------------------------------------------- Unterlagen einlesen
    def unterlagen(self):
        j = self.j
        self.titel("Unterlagen einlesen", f"Rechnungen und Zählerstände für {j.jahr} auslesen, prüfen und übernehmen. Alles geschieht auf diesem PC.")
        eingelesen: list[dict] = []  # {"name", "inhalt", "beleg", "dok", "grund"}

        with ui.column().classes("nk-block"):
            ui.label("1. Rechnungen").classes("nk-titel")
            ui.label("PDF-Rechnungen von MVV, Naturwerke und Mecklenburgischer sowie der DKB-Kontoauszug zur Grundsteuer werden erkannt. Mehrere Dateien auf einmal sind möglich.").classes("text-sm max-w-3xl")
            with ui.row().classes("items-start gap-4"):
                hochladen = ui.upload(label="Rechnungen auswählen", multiple=True, auto_upload=True).props('flat bordered accept=".pdf"').classes("w-96")
                abgelegte = ui.button("Schon abgelegte Belege auslesen").props("outline")
            ergebnis = ui.column().classes("w-full gap-2")

        def dazu(name, inhalt, beleg=None):
            if any(x["inhalt"] == inhalt for x in eingelesen):
                return
            dok, grund = erkennung.erkenne(inhalt)
            eingelesen.append({"name": name, "inhalt": inhalt, "beleg": beleg, "dok": dok, "grund": grund})

        async def hoch(ev):
            dazu(ev.file.name, await ev.file.read())
            zeigen()

        def alte():
            if ablage.belege_abgleichen(j):
                self.geaendert()
                self.belege.refresh()
            for b in j.belege:
                pfad = ablage.beleg_pfad(j, b)
                if b.ordner != "alt" and pfad.exists():
                    dazu(b.datei, pfad.read_bytes(), b)
            if not eingelesen:
                ui.notify("Für dieses Jahr sind noch keine Belege abgelegt.")
            zeigen()
        hochladen.on_upload(hoch)
        abgelegte.on_click(alte)

        def zeigen():
            ergebnis.clear()
            erkannt = [x for x in eingelesen if x["dok"]]
            liste, pruefungen = erkennung.vorschlaege(j, [x["dok"] for x in erkannt])
            with ergebnis:
                for x in eingelesen:
                    if not x["dok"]:
                        self._pruefzeile(False, f"{x['name']}: {x['grund']} Den Beleg kannst du unter „Belege“ ablegen.")
                for ok, text in pruefungen:
                    self._pruefzeile(ok, text)
                if not liste:
                    return
                haken = []
                with ui.element("table").classes("nk-tabelle"):
                    with ui.element("tr"):
                        for t in ("Übernehmen", "Wert", "Aus der Rechnung", "Bisher", "Quelle"):
                            with ui.element("th"):
                                ui.label(t)
                    for v in liste:
                        with ui.element("tr"):
                            with ui.element("td"):
                                haken.append((ui.checkbox(value=v.auswaehlen).props(f'dense aria-label="{v.wert.name} übernehmen"'), v))
                            with ui.element("td"):
                                ui.label(v.wert.name)
                            with ui.element("td"):
                                ui.label(self._wert(v.wert.wert, v.wert.einheit)).classes("font-medium")
                            with ui.element("td"):
                                ui.label(self._wert(v.bisher, v.wert.einheit))
                            with ui.element("td"):
                                ui.label(f"{v.dokument.aussteller}, {datum(erkennung.rechnungsdatum(v.dokument, j.jahr))}: {v.wert.fundstelle}" + (f" ({v.bemerkung})" if v.bemerkung else "")).classes("text-sm")

                def ja():
                    gewaehlt = [v for box, v in haken if box.value]
                    for x in erkannt:
                        meine = [v for v in liste if v.dokument is x["dok"]]
                        if not meine:
                            continue  # gehört zu einem anderen Jahr
                        ordner = x["dok"].ordner if any(v.auswaehlen for v in meine) else "alt"
                        if x["beleg"] is None:
                            x["beleg"] = ablage.beleg_ablegen(j, x["name"], x["inhalt"], ordner)
                        elif ordner == "alt":
                            ablage.beleg_verschieben(j, x["beleg"], ordner)
                        erkennung.beschrifte(x["beleg"], x["dok"], j.jahr)
                    erkennung.uebernehmen(j, gewaehlt)
                    self.geaendert()
                    gehe_zu_seite(f"/?jahr={j.jahr}&reiter=Unterlagen einlesen&fertig={len(gewaehlt)}")
                ui.button("Ausgewählte Werte übernehmen und Belege ablegen", on_click=ja)

        with ui.column().classes("nk-block"):
            ui.label("2. Zählerstände").classes("nk-titel")
            with ui.row().classes("items-center gap-3"):
                pfad = self.textfeld("Excel-Datei mit Ablesungen", j, "zaehlerdatei", "w-[32rem] max-w-full")
                ui.button("Zählerstände einlesen", on_click=lambda: self.einlesen(pfad.value)).props("outline")
        with ui.column().classes("nk-block"):
            ui.label("3. Prüfen und erstellen").classes("nk-titel")
            stand = ui.label()

            def fertig():
                n = len({z for h in self.e.hinweise if h.stufe == "fehlt" for z in (h.ziele or (h.text,))})
                stand.set_text("Alle nötigen Angaben sind da." if n == 0 else f"Noch {n} {'Angabe fehlt' if n == 1 else 'Angaben fehlen'} oder {'ist' if n == 1 else 'sind'} nicht geprüft.")
            self.folge(stand, fertig)
            ui.button("Zur Abrechnung", on_click=lambda: self.gehe_zu("Abrechnung erstellen")).props("outline")

    @staticmethod
    def _wert(w, einheit) -> str:
        return "–" if w is None else euro(w) if einheit == "€" else f"{zahl(w, 6, False)} {einheit}"

    @staticmethod
    def _pruefzeile(ok: bool, text: str) -> None:
        with ui.row().classes("items-start gap-3 no-wrap px-3 py-2 rounded " + ("nk-ok" if ok else "nk-warnung")).style("font-weight:400"):
            ui.icon("check_circle" if ok else "help").classes("text-xl")
            ui.label(text)

    def regeln(self):
        j = self.j
        self.titel("Rechenregeln", "Hinter jeder Regel steht, wie sich der Mieteranteil ändert, wenn du sie umlegst.")
        block = ui.column().classes("nk-block gap-0")
        for name in sichtbare_regeln(j):
            text, erkl = REGEL_TEXT[name]
            with block, ui.row().classes("items-center gap-3 nk-zeile"):
                def setzen(ev, name=name):
                    setattr(j.regeln, name, ev.value)
                    self.geaendert()
                ui.switch(value=getattr(j.regeln, name), on_change=setzen).props(f'aria-label="{text}"')
                with ui.column().classes("gap-0 w-[34rem] max-w-full"):
                    ui.label(text)
                    ui.label(erkl).classes("text-sm text-gray-600 dark:text-gray-400")
                lab = ui.label().classes("text-right w-28")

                def zeigen(name=name, lab=lab):
                    d = next(d for n, _, d in regelvergleich(j) if n == name)
                    lab.set_text(("+" if d > 0 else "") + euro(d))
                self.folge(lab, zeigen)

    def erstellen(self):
        j = self.j
        self.titel("Abrechnung erstellen", "Erzeugt die Abrechnung je Mieter als Word-Datei und PDF, die Excel-Datei mit Formeln und das Dashboard als HTML-Datei im Ordner „Ausgabe“.")

        status = ui.column().classes("nk-liste")

        def zeigen():
            status.clear()
            with status:
                if self.e.ist_entwurf:
                    ui.label("Es fehlen noch Angaben. Die Dateien bekommen den Zusatz „ENTWURF“.").classes("font-medium")
                for h in sorted((h for h in self.e.hinweise if h.stufe != "info"), key=lambda h: h.stufe != "fehlt"):
                    with ui.row().classes(f"items-start gap-3 no-wrap nk-{h.stufe}"):
                        ui.icon("error" if h.stufe == "fehlt" else "help").classes("text-xl").style(f"color:var(--{'fehlt' if h.stufe == 'fehlt' else 'warn'})")
                        ui.label(h.text).classes("grow")
                        if h.reiter in dashboard.REITER:
                            ui.button(f"{dashboard.REITER[h.reiter]} öffnen", on_click=lambda n=dashboard.REITER[h.reiter]: self.gehe_zu(n)).props("flat dense")
                if not any(h.stufe != "info" for h in self.e.hinweise):
                    with ui.row().classes("items-center gap-3 nk-ok"):
                        ui.icon("check_circle").classes("text-xl")
                        ui.label("Alles vollständig. Die Abrechnung kann verschickt werden.")
        self.folge(status, zeigen)
        with ui.row().classes("items-center gap-3 nk-block"):
            self.datumsfeld("Datum im Brief", j, "erstellt_am", leer_ok=True)
            ui.label("leer = heute").classes("text-sm text-gray-600 dark:text-gray-400")

            async def los():
                knopf.props("loading")
                try:
                    dateien = await run.io_bound(ausgabe.erzeuge, ablage, j)
                except PermissionError as f:
                    ui.notify(f"{Path(f.filename).name if f.filename else 'Eine Datei'} ist noch in einem anderen Programm geöffnet. Bitte schließen und noch einmal versuchen.", type="negative", timeout=8000)
                    return
                finally:
                    knopf.props(remove="loading")
                ergebnis.clear()
                with ergebnis:
                    for p in dateien:
                        with ui.row().classes("items-center"):
                            ui.label(p.name)
                            ui.button("Öffnen", on_click=lambda p=p: _oeffne(p)).props("flat dense")
                    if not any(p.suffix == ".pdf" for p in dateien) and self.e.mieter:
                        ui.label("Die PDF konnte nicht erstellt werden. Dafür muss Microsoft Word oder LibreOffice auf diesem PC installiert sein.").style("color:var(--warn)")
                ui.notify("Die Dateien liegen im Ordner „Ausgabe“.", type="positive")
            knopf = ui.button("Dateien erstellen", on_click=los)
            ui.button("Ausgabeordner öffnen", on_click=lambda: _oeffne(ablage.ordner(j.jahr) / "Ausgabe")).props("outline")
        ergebnis = ui.column().classes("gap-1 mt-2")


def ergebnisleiste(s: Seite, tabs, namen: list[str]) -> None:
    """Immer sichtbare Leiste unten: Rückerstattung (grün) oder Nachforderung (rot) je Mieter."""
    with ui.footer().classes("p-0 gap-0 justify-end").style("background:var(--tief);color:var(--text)") as fuss:
        with ui.row().classes("items-center gap-3 px-6 py-3 mr-auto no-wrap"):
            zurueck_knopf = ui.button("Zurück", icon="chevron_left", on_click=lambda: gehe(-1)).props("outline")
            weiter_knopf = ui.button(on_click=lambda: gehe(1)).props("icon-right=chevron_right")

        def gehe(schritt: int):
            ziel = namen.index(tabs.value) + schritt
            if 0 <= ziel < len(namen):
                tabs.set_value(namen[ziel])
                ui.run_javascript("window.scrollTo(0, 0)")

        def beschrifte():
            i = namen.index(tabs.value) if tabs.value in namen else 0
            zurueck_knopf.set_visibility(i > 0)
            weiter_knopf.set_visibility(i < len(namen) - 1)
            if i < len(namen) - 1:
                weiter_knopf.set_text(f"Weiter: {namen[i + 1]}")
        tabs.on_value_change(beschrifte)
        beschrifte()

        @ui.refreshable
        def leiste():
            details = lambda: tabs.set_value("Übersicht")
            e = s.e
            # Die Allgemeinstrom-Pauschale allein ergibt noch kein sinnvolles Ergebnis
            eingelesen = e.kosten.get("heizung") or any(k.betrag for k in s.j.kosten)
            if not e.mieter:
                with ui.row().classes("px-5 py-4"):
                    ui.label("Noch kein Mieter eingetragen")
            for m in e.mieter:
                if not eingelesen:
                    with ui.row().classes("items-center px-5 py-4"):
                        ui.label(f"{m.mieter.name}: noch keine Kosten eingelesen")
                    continue
                zurueck = m.saldo >= 0
                with ui.row().classes("items-center gap-6 px-5 py-2 text-white no-wrap").style(f"background:{'#3f7d1a' if zurueck else '#b3261e'}"):
                    with ui.column().classes("gap-0"):
                        ui.label("Rückerstattung:" if zurueck else "Nachforderung:").classes("font-bold")
                        ui.label(m.mieter.name + (" (vorläufig)" if e.ist_entwurf else "")).classes("text-xs")
                        ui.button("Details", icon="chevron_right", on_click=details).props("flat dense size=sm color=white padding=none")
                    ui.label(euro(abs(m.saldo))).classes("text-3xl font-bold whitespace-nowrap")
        leiste()
    s.live.append((fuss, leiste.refresh))


def _seite_einrichten() -> None:
    ui.button.default_props("no-caps")
    ui.colors(primary="#0b7285")
    ui.dark_mode(None)
    ui.add_css(CSS.read_text(encoding="utf-8"))


def startseite() -> None:
    """Beim Öffnen ist kein Jahr geladen."""
    _seite_einrichten()
    with ui.header().classes("nk-kopf").style("padding-bottom:12px!important"):
        ui.label("Nebenkostenabrechnung").classes("nk-marke")
    jahre = werkbank.jahre()

    def oeffnen(jahr, reiter="Übersicht"):
        gehe_zu_seite(f"/?jahr={jahr}&reiter={reiter}")

    with ui.column().classes("nk-inhalt gap-4 pt-2"):
        ui.label("Jahr hinzufügen").classes("nk-titel")
        with ui.row().classes("items-center gap-4 nk-block"):
            vorschlag = max(jahre) + 1 if jahre else date.today().year
            feld = ui.input("Jahr", value=str(vorschlag)).props("dense outlined inputmode=numeric maxlength=4").classes("w-28")
            fest = vorgaben.lies() is not None
            mit = ui.checkbox("Eigene Kostenarten, Verteilerschlüssel und Rechenregeln aus dem nächstgelegenen Jahr übernehmen" if fest else "Haus, Mieter und Verteilerschlüssel aus dem nächstgelegenen Jahr übernehmen", value=bool(jahre))
            mit.set_visibility(bool(jahre))

            def dazu():
                text = (feld.value or "").strip()
                if not (text.isdigit() and 2000 <= int(text) <= 2100):
                    ui.notify("Bitte ein Jahr zwischen 2000 und 2100 eingeben.", type="negative")
                    return
                jahr = int(text)
                if jahr in jahre:
                    ui.notify(f"{jahr} gibt es schon. Du findest es unten in der Liste.", type="warning")
                    return
                quelle = min(jahre, key=lambda y: (abs(y - jahr), y > jahr)) if mit.value and jahre else None
                werkbank.einlegen(leeres_jahr(jahr, werkbank.oeffnen(quelle) if quelle else None, vorgaben.lies()))
                oeffnen(jahr, "Unterlagen einlesen")
            ui.button("Hinzufügen", on_click=dazu)
            ui.label(("Vermieter, Haus und Mieter sind vorausgefüllt. " if fest else "") + "Beträge, Strompreise und Zählerstände bleiben leer, bis du Rechnungen und Excel-Datei einliest.").classes("text-sm w-full")

        ui.label("Jahre").classes("nk-titel")
        if not jahre:
            ui.label("Noch keine Jahre vorhanden.")
        for jahr in reversed(jahre):
            _jahreszeile(jahr, oeffnen)

        ui.label("Datei laden").classes("nk-titel")
        with ui.row().classes("items-center gap-4 nk-block"):
            async def datei(ev):
                try:
                    j = Jahr.model_validate_json((await ev.file.read()).decode("utf-8"))
                except ValueError:
                    ui.notify("Das ist keine gespeicherte Nebenkostenabrechnung.", type="negative")
                    return
                if werkbank.ungespeichert(j.jahr):
                    ui.notify(f"{j.jahr} hat ungespeicherte Änderungen. Bitte zuerst speichern oder verwerfen.", type="warning")
                    return
                werkbank.einlegen(j)
                oeffnen(j.jahr)
            ui.upload(label="Gespeichertes Jahr auswählen (.json)", auto_upload=True, on_upload=datei).props('flat bordered accept=".json"').classes("w-96")
            ui.label("Zum Beispiel von einem anderen PC oder aus einer Sicherung. Das geladene Jahr ersetzt ein vorhandenes erst, wenn du es speicherst.").classes("text-sm max-w-md")


def _jahreszeile(jahr: int, oeffnen) -> None:
    offen = werkbank.ungespeichert(jahr)
    namen = ablage.speicherungen(jahr)
    with ui.row().classes("items-center gap-4 nk-block"):
        ui.label(str(jahr)).classes("nk-titel w-16")
        try:
            j = werkbank.oeffnen(jahr)
            a, b = (sum(x) for x in zip(*fortschritt(j).values()))
            mieter, stand = ", ".join(m.name for m in j.mieter) or "Kein Mieter eingetragen", f"{a} von {b} Angaben vorhanden"
        except Exception as f:  # beschädigte Datei darf die anderen Jahre nicht sperren
            j, mieter, stand = None, "Die Datei lässt sich nicht lesen", type(f).__name__
        aktiv = werkbank.name(jahr)
        stand += "" if namen else ", noch nie gespeichert"
        with ui.column().classes("gap-0 grow"):
            ui.label(mieter)
            ui.label(stand).classes("text-sm")
            if offen:
                ui.label("Ungespeicherte Änderungen" + (f" an „{aktiv or STANDARD}“" if namen else "")).classes("text-sm font-bold").style("color:var(--warn)")

        def nochmal(meldung: str):
            ui.notify(meldung)
            ui.timer(0.8, lambda: gehe_zu_seite("/"), once=True)

        def frage(titel: str, text: str, knopf: str, tun, farbe="primary"):
            with ui.dialog() as d, ui.card():
                ui.label(titel).classes("text-lg font-medium")
                ui.label(text).classes("max-w-md")
                with ui.row():
                    ui.button(knopf, on_click=lambda: (d.close(), tun())).props(f"color={farbe}")
                    ui.button("Abbrechen", on_click=d.close).props("flat")
            return d.open

        def leeren():
            werkbank.einlegen(leeres_jahr(jahr, j, vorgaben.lies()), werkbank.name(jahr))
            oeffnen(jahr, "Unterlagen einlesen")

        def verwerfen():
            werkbank.verwerfen(jahr)
            nochmal(f"Änderungen an {jahr} verworfen.")

        def loeschen():
            try:
                werkbank.loeschen(jahr)
            except OSError:
                ui.notify("Löschen nicht möglich. Ist noch eine Datei oder der Ordner geöffnet?", type="negative")
                return
            nochmal(f"{jahr} ist gelöscht.")

        if j:
            if offen or not namen:
                ui.button("Weiter bearbeiten", on_click=lambda: oeffnen(jahr))
            if offen:
                ui.button("Änderungen verwerfen", on_click=frage(f"Änderungen an {jahr} verwerfen?", "Alles seit dem letzten Speichern geht verloren."
                          if namen else "Dieses Jahr wurde nie gespeichert und verschwindet ganz.", "Verwerfen", verwerfen)).props("flat")
            ui.button("Neu beginnen", on_click=frage(f"{jahr} leeren und neu beginnen?", "Beträge, Strompreise und Zählerstände werden geleert, Haus, Mieter und Belege bleiben. "
                      "Der gespeicherte Stand wird erst ersetzt, wenn du speicherst.", "Neu beginnen", leeren)).props("flat")
        n = ablage.dateien_im_ordner(jahr)
        bleibt = f" Die {n} Dateien in den Belegordnern und in „Ausgabe“ bleiben erhalten." if n > 1 else " Die Datei im Jahresordner bleibt erhalten." if n else ""
        ui.button(icon="delete", on_click=frage(f"{jahr} löschen?", f"Alle Eingaben für {jahr} werden endgültig gelöscht{f', auch alle {len(namen)} Speicherungen' if len(namen) > 1 else ''}. Das lässt sich nicht rückgängig machen.{bleibt}",
                  "Löschen", loeschen, "negative")).props(f'flat round aria-label="{jahr} löschen"').tooltip(f"{jahr} löschen")

        def laden(name):
            try:
                werkbank.laden(jahr, name)
            except (OSError, ValueError):
                ui.notify("Diese Datei lässt sich nicht lesen.", type="negative")
                return
            oeffnen(jahr)

        def eine_loeschen(name):
            try:
                werkbank.loeschen(jahr, name)
            except OSError:
                ui.notify("Löschen nicht möglich. Ist die Datei noch geöffnet?", type="negative")
                return
            nochmal(f"„{name or STANDARD}“ ist gelöscht.")
        with ui.column().classes("w-full gap-1"):
            for name in namen:
                zeit = datetime.fromtimestamp(ablage.datei(jahr, name).stat().st_mtime)
                titel = name or STANDARD
                with ui.row().classes("items-center gap-3 w-full nk-zeile"):
                    ui.icon("description").classes("text-lg")
                    ui.label(titel).classes("font-medium w-64 break-words")
                    ui.label(f"gespeichert am {zeit:%d.%m.%Y um %H:%M}").classes("text-sm grow")
                    ui.button("Laden", on_click=frage(f"„{titel}“ laden?", f"Die ungespeicherten Änderungen an {jahr} gehen dabei verloren.", "Laden", lambda n=name: laden(n))
                              if offen else lambda n=name: laden(n)).props(f'dense padding="4px 16px" aria-label="{jahr} {titel} laden"')
                    if len(namen) > 1:
                        ui.button(icon="delete", on_click=frage(f"„{titel}“ löschen?", "Nur diese Speicherung wird endgültig gelöscht."
                                  + (" Du bearbeitest sie gerade, ungespeicherte Änderungen gehen mit verloren." if offen and name == aktiv else ""),
                                  "Löschen", lambda n=name: eine_loeschen(n), "negative")).props(f'flat round dense aria-label="{jahr} {titel} löschen"').tooltip("Speicherung löschen")


@ui.page("/", title="Nebenkostenabrechnung")
def hauptseite(jahr: int | None = None, reiter: str = "Übersicht", fertig: int | None = None):
    jahre = werkbank.jahre()
    if jahr not in jahre:
        startseite()
        return
    _seite_einrichten()
    # Der Browser fragt nach, bevor ein Tab mit ungespeicherten Änderungen geschlossen wird
    ui.add_head_html("<script>addEventListener('beforeunload', e => { if (window.nkUngespeichert) { e.preventDefault(); e.returnValue = ''; } })</script>")
    s = Seite(jahr)
    alle = [("Übersicht", s.uebersicht, ""), ("Unterlagen einlesen", s.unterlagen, ""), ("Kosten", s.kosten, "kosten"), ("Zähler und Strom", s.zaehler, "zaehler"), ("Mieter", s.mieter, "mieter"),
            ("Belege", s.belege, "belege"), ("Rechenregeln", s.regeln, ""), ("Abrechnung erstellen", s.erstellen, "")]
    with ui.header().classes("nk-kopf gap-0"):
        with ui.row().classes("items-center w-full gap-4"):
            ui.label("Nebenkostenabrechnung").classes("nk-marke")
            ui.select(jahre, value=jahr, label="Jahr", on_change=lambda ev: gehe_zu_seite(f"/?jahr={ev.value}")).props("dense outlined").classes("w-28")

            def gespeichert():
                s.geaendert()
                ui.notify(f"{jahr} ist gespeichert{f' als „{werkbank.name(jahr)}“' if werkbank.name(jahr) else ''}.", type="positive")
                auswahl.set_options(auswahl_namen(), value=werkbank.name(jahr))

            def speichern():
                try:
                    werkbank.speichern(jahr)
                except Konflikt as f:
                    konflikt_text.set_text(f"{f} Trotzdem speichern und die andere Fassung überschreiben?")
                    konflikt.open()
                    return
                except OSError as f:
                    ui.notify(f"Speichern nicht möglich: {f.strerror}", type="negative")
                    return
                gespeichert()
            with ui.dialog() as konflikt, ui.card():
                konflikt_text = ui.label().classes("max-w-md")
                with ui.row():
                    ui.button("Überschreiben", on_click=lambda: (werkbank.speichern(jahr, True), konflikt.close(), gespeichert()))
                    ui.button("Abbrechen", on_click=konflikt.close).props("flat")

            def auswahl_namen():
                da = ablage.speicherungen(jahr)
                return {n: n or STANDARD for n in ([] if werkbank.name(jahr) in da else [werkbank.name(jahr)]) + da}

            def wechseln(ev):
                ziel = ev.value
                if ziel == werkbank.name(jahr):
                    return

                def los():
                    try:
                        werkbank.laden(jahr, ziel)
                    except (OSError, ValueError):
                        ui.notify("Diese Datei lässt sich nicht lesen.", type="negative")
                        auswahl.set_value(werkbank.name(jahr))
                        return
                    ui.run_javascript("window.nkUngespeichert = false")
                    gehe_zu_seite(f"/?jahr={jahr}")
                if not werkbank.ungespeichert(jahr):
                    los()
                    return
                with ui.dialog(value=True).props("persistent") as d, ui.card():
                    ui.label(f"„{ziel or STANDARD}“ laden?").classes("text-lg font-medium")
                    ui.label("Deine ungespeicherten Änderungen gehen dabei verloren.")
                    with ui.row():
                        ui.button("Laden", on_click=lambda: (d.close(), los()))
                        ui.button("Abbrechen", on_click=lambda: (d.close(), auswahl.set_value(werkbank.name(jahr)))).props("flat")
            auswahl = ui.select(auswahl_namen(), value=werkbank.name(jahr), label="Speicherung", on_change=wechseln).props("dense outlined").classes("w-48")

            doppelt = {"name": None}  # Name, dessen Überschreiben schon angekündigt wurde

            def unter():
                try:
                    name = speichername(neuer_name.value or "", ablage.speicherungen(jahr))
                except ValueError as f:
                    neuer_name.props(f'error error-message="{f}"')
                    return
                neuer_name.props(remove="error error-message")
                if name in ablage.speicherungen(jahr) and name != werkbank.name(jahr) and doppelt["name"] != name:
                    doppelt["name"] = name
                    warnung.set_text(f"„{name or STANDARD}“ gibt es schon. Noch einmal auf „Speichern“ klicken, um diese Speicherung zu überschreiben.")
                    return
                try:
                    werkbank.speichern_unter(jahr, name)
                except OSError as f:
                    ui.notify(f"Speichern nicht möglich: {f.strerror}", type="negative")
                    return
                dialog_unter.close()
                gespeichert()

            def unter_oeffnen():
                neuer_name.set_value(werkbank.name(jahr))
                neuer_name.props(remove="error error-message")
                doppelt["name"] = None
                warnung.set_text("")
                dialog_unter.open()
            with ui.dialog() as dialog_unter, ui.card().classes("w-96"):
                ui.label(f"{jahr} speichern unter").classes("text-lg font-medium")
                neuer_name = ui.input("Name", placeholder="z. B. Korrektur nach Rückfrage").props("outlined autofocus maxlength=80").classes("w-full").on("keydown.enter", unter)
                warnung = ui.label().classes("text-sm font-medium").style("color:var(--warn)")
                with ui.row():
                    ui.button("Speichern", on_click=unter)
                    ui.button("Abbrechen", on_click=dialog_unter.close).props("flat")
            knopf = ui.button("Speichern", icon="save", on_click=speichern)
            ui.button("Speichern unter", icon="save_as", on_click=unter_oeffnen).props("outline color=white")
            ui.button("Alle Jahre", icon="folder_open", on_click=lambda: gehe_zu_seite("/")).props("outline color=white")
            zustand = ui.label().classes("text-sm")

            def zeige_zustand():
                offen = werkbank.ungespeichert(jahr)
                knopf.props(remove="outline color text-color").props("color=amber text-color=black" if offen else "outline color=white")
                zustand.set_text("Nicht gespeichert" if offen else "Gespeichert")
                ui.run_javascript(f"window.nkUngespeichert = {json.dumps(offen)}")
            s.folge(zustand, zeige_zustand)
            summe = ui.label().classes("ml-auto")
            s.folge(summe, lambda: summe.set_text(f"Mieteranteil {euro(s.e.summe_mieter)}{' (Entwurf)' if s.e.ist_entwurf else ''}"))
        with ui.tabs().props("align=left no-caps").classes("w-full") as tabs:
            for name, _, schluessel in alle:
                with ui.tab(name):
                    if schluessel:
                        s.zahl_am_reiter(schluessel)
    s.gehe_zu = tabs.set_value
    if fertig is not None:
        ui.notify(f"{fertig} Werte übernommen, die Belege sind abgelegt. Zum Behalten bitte speichern.", type="positive")
    start = reiter if reiter in [n for n, _, _ in alle] else "Übersicht"
    tabs.set_value(start)
    ergebnisleiste(s, tabs, [n for n, _, _ in alle])
    with ui.tab_panels(tabs, value=start, animated=False, keep_alive=True).classes("w-full"):
        for name, inhalt, _ in alle:
            with ui.tab_panel(name).classes("p-0"):
                if inhalt == s.uebersicht:
                    inhalt()
                else:
                    with ui.column().classes("nk-inhalt gap-4 pt-2"):
                        inhalt()


def starte(wurzel: Path | None = None, port: int = 8765, zeigen: bool = True) -> None:
    global ablage, werkbank
    with socket.socket() as so:
        if so.connect_ex(("127.0.0.1", port)) == 0:
            print("Die Software läuft bereits. Der Browser wird geöffnet.")
            if zeigen:
                webbrowser.open(f"http://127.0.0.1:{port}")
            return
    ablage = Ablage(wurzel)
    werkbank = Werkbank(ablage)
    # Nur auf diesem Rechner erreichbar, nicht im Heimnetz
    ui.run(host="127.0.0.1", port=port, title="Nebenkostenabrechnung", language="de", reload=False, show=zeigen)
