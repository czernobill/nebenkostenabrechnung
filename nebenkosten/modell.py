"""Datenmodell: alles, was zu einem Abrechnungsjahr gehört (eine JSON-Datei pro Jahr)."""
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, model_validator

Schluessel = Literal["flaeche", "personen", "wasser", "heizung"]

SCHLUESSEL_TEXT = {
    "flaeche": "m² Wohnfläche",
    "personen": "Personen",
    "wasser": "Verbrauch",
    "heizung": "Verbrauch",
}

# Ordner je Abrechnungsjahr. "alt" nimmt ersetzte Belege auf.
ORDNER = ["01_Grundsteuer", "03_Versicherungen", "04_Schornsteinfeger", "05_Strom", "MVV", "alt"]
# Wird erst angelegt, wenn der erste Beleg dafür kommt.
ORDNER_BEI_BEDARF = ["Zaehlerstaende", "Sonstiges"]


class Basis(BaseModel):
    model_config = ConfigDict(validate_assignment=True, extra="forbid")


class Objekt(Basis):
    vermieter: str = ""
    strasse: str = ""
    plz_ort: str = ""
    ort: str = ""
    telefon: str = ""
    email: str = ""
    gruss: str = ""
    gesamtflaeche: float = 0
    wohnflaeche: float = 0
    personen_vermieter: float = 0

    @model_validator(mode="before")
    @classmethod
    def _alte_felder(cls, daten):
        """Ältere Dateien enthalten die frühere Option „allein“."""
        return {k: v for k, v in daten.items() if k != "allein"} if isinstance(daten, dict) else daten


class Mieter(Basis):
    name: str
    anrede: str = ""
    strasse: str = ""
    plz_ort: str = ""
    von: date
    bis: date
    personen: float = 1
    kaltmiete: float | None = None
    vorauszahlung_monat: float = 0
    monate: float = 12
    bestaetigt: bool = True

    @property
    def vorauszahlung(self) -> float:
        return self.vorauszahlung_monat * self.monate


class Kostenart(Basis):
    id: str
    name: str
    betrag: float | None = None  # bei Heizung/Allgemeinstrom berechnet
    schluessel: Schluessel = "flaeche"
    schluessel_folgejahr: Schluessel | None = None
    berechnung: Literal["betrag", "heizung", "allgemeinstrom"] = "betrag"
    umlegen: bool = True
    ordner: str = "Sonstiges"
    rechnungsdatum: date | None = None
    notiz: str = ""
    vorjahr: float | None = None
    bestaetigt: bool = True


class Zaehler(Basis):
    id: str
    name: str
    einheit: str = "m³"
    gruppe: Literal["wasser", "strom", "waerme"] = "wasser"
    anfang: float | None = None  # None: noch nicht eingetragen
    ende: float | None = None
    vorjahr_verbrauch: float | None = None
    prognose: float | None = None  # geschätzter Endstand, bis der echte vorliegt
    prognose_text: str = ""

    @property
    def start(self) -> float:
        return self.anfang or 0.0


class Strom(Basis):
    versorger: str = ""
    arbeitspreis_netto: float = 0
    grundpreis_netto: float = 0
    mwst: float = 0.19
    gesamt_kwh: float = 0
    rechnungsbetrag: float | None = None  # brutto, vor Bonus und Pauschale
    bonus: float = 0  # Neukundenbonus brutto
    netzpauschale: float = 0  # Netzentgelt-Pauschale § 14a EnWG brutto, für die Wärmepumpe
    bestaetigt: bool = True


class Zwischenablesung(Basis):
    datum: date
    staende: dict[str, float] = Field(default_factory=dict)


class Regeln(Basis):
    """Schalter für den Rechenweg."""

    grundpreis_anteilig: bool = False
    allgemeinstrom_aus_wago: bool = False
    allgemeinwasser_voll: bool = False
    leerstand_als_person: bool = True
    gutschriften_abziehen: bool = False
    # Nur zum Nachrechnen der verschickten Abrechnung 2025:
    prozente_runden: bool = False

    @model_validator(mode="before")
    @classmethod
    def _alte_felder(cls, daten):
        """Dateien der ersten Version enthalten einen Schalter, den es nicht mehr gibt."""
        if isinstance(daten, dict):
            daten = {k: v for k, v in daten.items() if k != "wasserstand_als_verbrauch"}
        return daten


class Beleg(Basis):
    datei: str
    ordner: str
    original: str
    hinzugefuegt: date
    aussteller: str = ""
    nummer: str = ""
    rechnungsdatum: date | None = None
    zeitraum: str = ""


class Jahr(Basis):
    jahr: int
    bemerkung: str = ""
    objekt: Objekt
    objekt_folgejahr: dict[str, str | bool] = Field(default_factory=dict)  # Änderungen ab dem nächsten Jahr
    mieter: list[Mieter] = Field(default_factory=list)
    kosten: list[Kostenart] = Field(default_factory=list)
    zaehler: list[Zaehler] = Field(default_factory=list)
    strom: Strom = Field(default_factory=Strom)
    zaehlerdatei: str = ""  # Excel-Datei mit den monatlichen Ablesungen
    allgemeinstrom_satz: float = 0.05
    zwischenablesungen: list[Zwischenablesung] = Field(default_factory=list)
    regeln: Regeln = Field(default_factory=Regeln)
    belege: list[Beleg] = Field(default_factory=list)
    erstellt_am: date | None = None
    _name: str = PrivateAttr(default="")  # Name der Speicherung, leer für die Standarddatei
    _stand: int | None = PrivateAttr(default=None)  # Änderungszeit der geladenen Datei

    @model_validator(mode="before")
    @classmethod
    def _alte_zaehler(cls, daten):
        """Ältere Dateien enthalten den Zähler „Zirkulation“, den es nicht mehr gibt."""
        if isinstance(daten, dict) and "zaehler" in daten:
            daten = {**daten, "zaehler": [z for z in daten["zaehler"] if not (isinstance(z, dict) and z.get("id") == "zirkulation")]}
        return daten

    def z(self, zid: str) -> Zaehler:
        for z in self.zaehler:
            if z.id == zid:
                return z
        raise KeyError(f"Zähler „{zid}“ fehlt in den Daten für {self.jahr}")
