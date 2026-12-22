# Nebenkostenabrechnung

Lokale Software in Python für ein Haus mit einer vermieteten Wohnung. Alle Daten bleiben auf diesem Rechner.

## Starten

`start.bat` doppelklicken. Beim ersten Mal legt das Skript die conda-Umgebung `nebenkosten` an (braucht Internet, dauert einige Minuten). Danach öffnet sich der Browser mit http://127.0.0.1:8765. Das schwarze Fenster offen lassen, solange du arbeitest.

Von Hand: `conda env create -f environment.yml`, dann `conda activate nebenkosten` und `python main.py`.

## Ablauf pro Jahr

Beim Öffnen ist kein Jahr geladen. Auf der Startseite:

- **Vorgaben:** Vermieter, Haus und Mieter neuer Jahre kommen aus `erstdaten/vorgaben.json` (privat). Ändern: im Reiter „Mieter“ mit „Angaben als Vorgabe merken“.
- **Jahr hinzufügen:** legt ein Jahr ohne Rechnungs- und Zählerwerte an. Ohne Vorgaben kommen auf Wunsch Haus, Mieter und Verteilerschlüssel aus dem nächstgelegenen Jahr mit, nie aber Beträge, Strompreise oder Zählerstände.
- **Speichern unter:** legt eine weitere Speicherung mit eigenem Namen an, z. B. „Verschickt“ und „Korrektur“. Danach arbeitest du in der neuen weiter. Alle Speicherungen eines Jahres teilen sich die Belegordner.
- **Laden:** öffnet eine Speicherung, auf der Startseite oder oben im Auswahlfeld „Speicherung“. Der Vorjahresvergleich nutzt die zuletzt geladene, nach einem Neustart die neueste.
- **Neu beginnen:** leert Beträge, Preise und Zählerstände. Der gespeicherte Stand bleibt, bis du speicherst.
- **Mülltonne:** löscht ein Jahr endgültig. Belege und erzeugte Dateien bleiben im Ordner.
- **Datei laden:** öffnet eine `abrechnung.json`, zum Beispiel aus einer Sicherung.

Im Jahr:

1. **Unterlagen einlesen:** Rechnungen und Excel-Datei auswählen, Werte prüfen, übernehmen.
2. **Kosten, Zähler und Strom:** bei Bedarf ergänzen.
3. **Mieter:** Bei Ein- oder Auszug das Datum ändern, nächsten Mieter hinzufügen. Die Zahl der NK-Zahlungen folgt den bewohnten Monaten.
4. **Abrechnung erstellen:** Word, PDF, Excel und HTML landen im Ordner `Ausgabe`. Solange etwas fehlt, heißen sie `…_ENTWURF`.

**Es gibt kein automatisches Speichern.** Eingaben bleiben erhalten, solange das schwarze Fenster offen ist. Dauerhaft wird ein Jahr erst mit „Speichern“ (gelb, solange etwas offen ist). Nur Belegdateien werden sofort in den Ordner kopiert.

## Rechnungen auslesen

Unter „Unterlagen einlesen“ PDF-Rechnungen auswählen. Die Software zeigt jeden Wert neben dem bisherigen, prüft Summen, Zeitraum und Jahr und übernimmt nur, was angehakt ist. Die Belege landen mit Rechnungsnummer und Datum im passenden Ordner, ersetzte Rechnungen in `alt`. Dateien, die du selbst in einen Belegordner kopierst, findet die Software beim Laden der Seite.

Erkannt werden MVV Energie / Stadt Mannheim, Naturwerke, Mecklenburgische (Gebäude) und die Grundsteuer im DKB-Kontoauszug. Weitere Absender: eine Funktion in `erkennung.py`. Scans und Fotos werden noch nicht gelesen.

## Zählerstände aus Excel

Unter „Zähler und Strom“ liest „Zählerstände einlesen“ eine monatlich gepflegte Excel-Datei (nur lesend, Aufbau in `zaehlerimport.py`) und zeigt alle Änderungen vor dem Übernehmen.

- Anfangs- und Endstand: Ablesung bis 3 Tage um den Jahreswechsel.
- Fehlt der Endstand: Prognose aus der letzten Ablesung plus Verbrauch desselben Restzeitraums im Vorjahr. Der Hauszähler folgt den Einzelzählern.
- Mieterwechsel: Stände zum Auszug und zum Tag vor dem Einzug, notfalls zwischen zwei Ablesungen gerechnet. Von Hand eingetragene Werte bleiben.
- Badewanne und Waschbecken EG kommen aus `Wohnungszähler_EG`, `Badewanne_EG` und `Waschbecken_EG` zusammen. Widersprechen sich Blätter oder sinkt ein Stand, wird der Zähler nicht übernommen und gemeldet. Ohne Zwischenstand verteilt die Software ihren Verbrauch nach Personentagen.

## Ordner

```
Abrechnungen/2026/
  abrechnung.json        alle Eingaben (für eine Sicherung den Ordner Abrechnungen kopieren)
  01_Grundsteuer/  03_Versicherungen/  04_Schornsteinfeger/  05_Strom/  MVV/
  alt/                   ersetzte Belege
  Zaehlerstaende/, Sonstiges/   entstehen beim ersten Beleg
  Ausgabe/               erzeugte Dateien
```

Die Ordnernamen stehen in `nebenkosten/modell.py` (`ORDNER`).

## Rechenweg

- **Wohnfläche:** Fläche der Mietwohnung / Gesamtfläche, bei Teiljahren × Nutzungstage/Jahrestage.
- **Personen:** Personentage des Mieters / Personentage im Haus.
- **Wasser:** Verbrauch EG aus den Einzelzählern, dazu ein Anteil am Allgemeinwasser, geteilt durch den Hauszähler.
- **Heizung + Warmwasser:** (Arbeitspreis × kWh am WAGO-Zähler + Grundpreis) × 1,19. Aufteilung in Heizung und Warmwasser nach Wärmemengen, dann nach Wärmemenge (Heizung) und Warmwasserverbrauch je Wohnung.
- **Mieterwechsel:** nach Zwischenablesung (bis 3 Tage Abweichung). Ohne Ablesung Wasser nach Tagen, Heizung nach Gradtagszahlen (VDI 2067).

`python -m pytest` prüft den Rechenweg.

## Persönliche Daten

Diese Dateien enthalten Namen, Adressen, Unterschriften oder Belege und sind per `.gitignore` vom Repository ausgeschlossen: `Abrechnungen/`, `erstdaten/` und `nebenkosten/vorlagen/abrechnung.docx`. In `beispiel/` liegt ein erfundenes Jahr, das du auf der Startseite unter „Datei laden“ öffnen kannst.

## Aufbau

| Datei | Aufgabe |
|---|---|
| `nebenkosten/modell.py` | Datenmodell |
| `nebenkosten/rechner.py` | Rechenkern, ohne Oberfläche |
| `nebenkosten/speicher.py` | Speichern, neues Jahr, Belegablage |
| `nebenkosten/export_word.py`, `export_pdf.py`, `export_excel.py`, `dashboard.py` | Ausgaben. Die PDF entsteht aus der Word-Datei mit Microsoft Word oder LibreOffice |
| `nebenkosten/vorlagen/abrechnung_neutral.docx` | Word-Vorlage mit Platzhaltern wie `{{SUMME}}`, in Word änderbar. Eine eigene Fassung als `abrechnung.docx` hat Vorrang |
| `nebenkosten/oberflaeche.py` | Browser-Oberfläche |
| `nebenkosten/erkennung.py` | Auslesen der PDF-Rechnungen |
