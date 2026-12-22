# Nebenkostenabrechnung

Lokale Software in Python, die für ein Haus mit einer vermieteten Wohnung die jährliche Nebenkostenabrechnung erstellt: Rechnungen und Zählerstände einlesen, prüfen, umlegen und als Brief ausgeben. Die Oberfläche läuft im Browser, alle Daten bleiben auf dem eigenen Rechner.

![Übersicht eines Jahres mit Ergebnis, offenen Punkten und Verbrauch](docs/bilder/uebersicht.png)

*Alle Bilder und Zahlen in dieser Anleitung stammen aus dem erfundenen Beispieljahr in `beispiel/2025.json`.*

## Inhalt

- [Was die Software kann](#was-die-software-kann)
- [Für welches Haus sie gedacht ist](#für-welches-haus-sie-gedacht-ist)
- [Installation und Start](#installation-und-start)
- [Mit dem Beispiel ausprobieren](#mit-dem-beispiel-ausprobieren)
- [Eine Abrechnung erstellen](#eine-abrechnung-erstellen)
- [Speichern und laden](#speichern-und-laden)
- [Rechnungen als PDF einlesen](#rechnungen-als-pdf-einlesen)
- [Zählerstände aus Excel einlesen](#zählerstände-aus-excel-einlesen)
- [Mieterwechsel und Leerstand](#mieterwechsel-und-leerstand)
- [Rechenweg](#rechenweg)
- [Rechenregeln umschalten](#rechenregeln-umschalten)
- [Ausgabedateien](#ausgabedateien)
- [Ordner und Dateien](#ordner-und-dateien)
- [Persönliche Daten](#persönliche-daten)
- [An ein anderes Haus anpassen](#an-ein-anderes-haus-anpassen)
- [Entwicklung](#entwicklung)
- [Häufige Fragen und Probleme](#häufige-fragen-und-probleme)
- [Grenzen](#grenzen)

## Was die Software kann

- **Rechnungen auslesen:** PDF-Rechnungen bestimmter Absender werden erkannt, geprüft und nach Bestätigung übernommen. Die Belege landen geordnet im Jahresordner.
- **Zählerstände übernehmen:** aus einer monatlich gepflegten Excel-Datei, mit Prognose für fehlende Endstände.
- **Umlegen:** nach Wohnfläche, Personentagen, Wasserverbrauch oder Heizverbrauch, bei Mieterwechsel tagesgenau.
- **Prüfen:** Fehlende Werte, unplausible Zählerstände und abweichende Rechnungssummen sind auf der betroffenen Seite markiert.
- **Vergleichen:** Jede Kostenart wird dem Vorjahr gegenübergestellt, in Euro und Prozent.
- **Ausgeben:** Brief als Word-Datei und PDF, Rechenweg als Excel-Datei mit Formeln, Dashboard als HTML-Datei.

Der Rechenweg ist vollständig nachvollziehbar: Jeder Zwischenschritt steht mit Formel im Dashboard und in der Excel-Datei.

## Für welches Haus sie gedacht ist

Die Software ist auf einen konkreten Fall zugeschnitten:

- ein Haus mit zwei Wohnungen: Das Erdgeschoss (EG) ist vermietet, Ober- und Dachgeschoss (OG/DG) bewohnt der Vermieter
- eine gemeinsame Wärmepumpe für Heizung und Warmwasser, deren Strom ein eigener Zähler erfasst
- Einzelzähler für Kalt- und Warmwasser und Wärmemengenzähler für EG, OG und Boiler
- ein Stromvertrag pro Kalenderjahr

Was sich ohne Programmieren ändern lässt und was nicht, steht unter [An ein anderes Haus anpassen](#an-ein-anderes-haus-anpassen).

## Installation und Start

**Voraussetzungen**

- Windows
- [Miniconda](https://docs.conda.io/projects/miniconda/), Anaconda oder Miniforge
- Internet für die erste Einrichtung
- für die PDF-Ausgabe: Microsoft Word oder LibreOffice

**Mit Doppelklick**

1. Repository klonen oder als ZIP herunterladen und entpacken.
2. `start.bat` doppelklicken. Beim ersten Mal wird die conda-Umgebung `nebenkosten` eingerichtet, das dauert einige Minuten.
3. Der Browser öffnet http://127.0.0.1:8765.

Das schwarze Fenster muss offen bleiben, solange du arbeitest. Zum Beenden schließt du es.

**Von Hand**

```
conda env create -f environment.yml
conda activate nebenkosten
python main.py
```

Der Server ist nur auf diesem Rechner erreichbar, nicht im Heimnetz. Nach einer Aktualisierung des Programms muss es neu gestartet werden.

## Mit dem Beispiel ausprobieren

1. Auf der Startseite unter „Datei laden“ die Datei `beispiel/2025.json` auswählen.
2. Durch die Seiten klicken. Das Beispieljahr ist vollständig und ergibt 659,32 € Rückerstattung.
3. Zum Wegwerfen auf der Startseite „Änderungen verwerfen“ wählen. Solange du nicht speicherst, wird kein Jahr angelegt.

## Eine Abrechnung erstellen

Unten auf jeder Seite führen „Zurück“ und „Weiter“ durch den Ablauf. Rechts daneben steht das aktuelle Ergebnis je Mieter. Die Zahlen an den Reitern zeigen, wie viele Stellen dort noch offen sind.

### 1. Jahr hinzufügen

![Startseite mit Jahren und Speicherungen](docs/bilder/startseite.png)

Beim Öffnen ist kein Jahr geladen. Ein neues Jahr enthält keine Beträge, Strompreise und Zählerstände. Vorausgefüllt werden nur Angaben, die in keiner Rechnung stehen:

- Gibt es gemerkte Vorgaben (siehe Schritt 4), kommen Vermieter, Haus und Mieter daraus.
- Sonst kommen sie auf Wunsch aus dem nächstgelegenen vorhandenen Jahr, zusammen mit den Verteilerschlüsseln.

### 2. Unterlagen einlesen

Rechnungen als PDF auswählen und die Excel-Datei mit den Zählerständen einlesen. Jeder erkannte Wert steht neben dem bisherigen. Übernommen wird nur, was du bestätigst.

### 3. Kosten, Zähler und Strom ergänzen

![Kosten mit Mieteranteil je Position](docs/bilder/kosten.png)

Auf „Kosten“ steht neben jedem Betrag sofort der Mieteranteil. Verteilerschlüssel und „umlegen“ sind je Kostenart einstellbar, eigene Kostenarten lassen sich hinzufügen. „Zähler und Strom“ enthält Zählerstände und Stromrechnung.

### 4. Mieter prüfen

Name, Anschrift, Mietzeitraum, Personenzahl und Vorauszahlung. Die Anzahl der Vorauszahlungen folgt den bewohnten Monaten (angefangene Monate zählen) und lässt sich überschreiben. Darunter stehen Zwischenablesungen sowie Haus und Vermieter.

Mit „Angaben als Vorgabe merken“ starten alle neuen Jahre mit diesen Daten, siehe [Vorgaben](#vorgaben-für-neue-jahre).

### 5. Abrechnung erstellen

„Dateien erstellen“ schreibt alle [Ausgabedateien](#ausgabedateien) in den Ordner `Ausgabe`. Solange Pflichtangaben fehlen, tragen sie den Zusatz `_ENTWURF`.

## Speichern und laden

**Es gibt kein automatisches Speichern.** Eingaben bleiben erhalten, solange das schwarze Fenster offen ist, auch beim Wechsel zwischen Jahren. Dauerhaft wird ein Jahr erst mit „Speichern“. Der Knopf ist gelb, solange etwas offen ist. Einzige Ausnahme: Belegdateien werden beim Einlesen sofort in den Jahresordner kopiert.

| Aktion | Wirkung |
|---|---|
| **Speichern** | schreibt in die geöffnete Speicherung |
| **Speichern unter** | legt eine weitere Speicherung mit eigenem Namen an, etwa „Verschickt“ und „Korrektur“. Danach arbeitest du in der neuen weiter |
| **Laden** | öffnet eine Speicherung, auf der Startseite oder oben im Feld „Speicherung“ |
| **Änderungen verwerfen** | zurück zum letzten gespeicherten Stand |
| **Neu beginnen** | leert Beträge, Preise und Zählerstände. Der gespeicherte Stand bleibt, bis du speicherst |
| **Mülltonne** | löscht eine Speicherung oder ein ganzes Jahr endgültig. Belege und erzeugte Dateien bleiben im Ordner |
| **Datei laden** | öffnet eine gespeicherte `.json`-Datei, zum Beispiel aus einer Sicherung |

Alle Speicherungen eines Jahres teilen sich die Belegordner und den Ordner `Ausgabe`.

**Vorjahresvergleich:** Verglichen wird mit der Speicherung des Vorjahres, die zuletzt geladen oder gespeichert wurde. Nach einem Neustart ist es die neueste.

**Sicherung:** den Ordner `Abrechnungen` kopieren, für die Vorgaben zusätzlich `erstdaten`.

## Rechnungen als PDF einlesen

| Absender | Übernommene Werte | Prüfungen |
|---|---|---|
| MVV Energie / Stadt Mannheim | Trinkwasser, Schmutzwasser, Niederschlagswasser, Abfallentsorgung („Stadtraumservice“) | Summe aller Leistungen, Wasserverbrauch gegen den Hauszähler |
| Naturwerke (Strom) | Arbeitspreis, Grundpreis, Verbrauch, Bruttokosten, Neukundenbonus, Netzentgelt-Pauschale nach § 14a EnWG | Preise × Verbrauch, Kosten abzüglich Gutschriften |
| Mecklenburgische (Gebäudeversicherung) | Jahresbeitrag, zugeordnet nach dem Jahr der Fälligkeit | Beitrag auf beiden Seiten gleich |
| DKB-Kontoauszug (Umsatzliste) | Grundsteuer, Summe der Raten je Steuerjahr | vier Vierteljahresraten vorhanden |

- Gehört eine Rechnung zu einem anderen Jahr, wird nichts übernommen.
- Bei mehreren Rechnungen zum selben Wert gilt die neueste. So ersetzt eine Rechnungskorrektur die ursprüngliche Rechnung, die in den Ordner `alt` kommt.
- Dateien, die du selbst in einen Belegordner kopierst, findet die Software beim nächsten Laden der Seite.
- Scans und Fotos enthalten keinen Text und werden nicht gelesen. Diese Werte trägst du von Hand ein.

Das Auslesen geschieht lokal mit festen Regeln je Absender. Es wird nichts ins Internet geschickt.

## Zählerstände aus Excel einlesen

Die Excel-Datei wird nur gelesen, nie verändert. Je Zähler gibt es ein Tabellenblatt mit dem **Datum in Spalte A** und dem **Zählerstand in Spalte B**, ab Zeile 2:

| Blatt | Zähler | Einheit |
|---|---|---|
| `KW_Wasser_Hauptz.` | Hauszähler Kaltwasser | m³ |
| `KW_EG`, `KW_OG` | Kaltwasser EG, Kaltwasser OG/DG | m³ |
| `KW_WC_Keller`, `KW_WC_OG` | WC-Zähler Keller, WC-Zähler OG | m³ |
| `Waschbecken_EG`, `Badewanne_EG` | Waschbecken EG (kalt), Badewanne EG (warm) | m³ |
| `WW_ges_Keller`, `WW_EG_Keller` | Warmwasser gesamt, Warmwasser EG | m³ |
| `StromWAGO` | Strom der Heizungsanlage | kWh |
| `ShellyWP` | Strom der Wärmepumpe | kWh |
| `WMZ_EG`, `WMZ_OG`, `WMZ_boiler` | Wärmemenge EG, OG, Boiler | MWh |

Zusätzlich wird ein älteres Sammelblatt `Wohnungszähler_EG` gelesen (Badewanne in A/B, Waschbecken in F/G) und mit den Einzelblättern zusammengeführt.

So entstehen die Werte:

- **Anfangs- und Endstand:** die Ablesung bis zu 3 Tage um den Jahreswechsel, sonst zwischen zwei benachbarten Ablesungen gerechnet.
- **Fehlender Endstand:** Prognose aus der letzten Ablesung und dem Verbrauch desselben Restzeitraums im Vorjahr. Das Ergebnis bleibt ein Entwurf, bis der echte Stand da ist.
- **Mieterwechsel:** Stände zum Auszugstag und zum Tag vor dem Einzug. Von Hand eingetragene Zwischenstände bleiben stehen.
- **Widersprüche:** Nennen zwei Blätter verschiedene Stände für denselben Tag oder sinkt ein Zählerstand, wird dieser Zähler nicht übernommen und die Stelle gemeldet.

## Mieterwechsel und Leerstand

1. Beim ausziehenden Mieter das Mietende eintragen.
2. „Mieter hinzufügen“ und den Einzug eintragen.
3. Zwischenablesungen einlesen oder von Hand ergänzen: eine zum Auszug und, falls die Wohnung leer stand, eine zum Tag vor dem Einzug.

| Kostenart | Aufteilung zwischen den Mietern |
|---|---|
| Wohnfläche | nach Tagen |
| Personen | nach Personentagen |
| Wasser, Warmwasser, Heizung | nach Zwischenablesung (bis 3 Tage Abweichung) |
| ohne Zwischenablesung | Wasser und Warmwasser nach Tagen, Heizung nach Gradtagszahlen (VDI 2067) |

Sind nur Badewanne und Waschbecken nicht abgelesen, wird ihr Verbrauch nach Personentagen verteilt. Kosten während eines Leerstands trägt der Vermieter.

## Rechenweg

Der Mieteranteil jeder Kostenart ist `Kosten des Hauses × Anteil`, auf den Cent gerundet. Die Summe der gerundeten Posten wird von den Vorauszahlungen abgezogen.

| Schlüssel | Anteil des Mieters | Beispieljahr |
|---|---|---|
| Wohnfläche | Mietwohnung / Gesamtfläche × Miettage / Jahrestage | 60 / 180 = 33,3 % |
| Personen | Personentage des Mieters / Personentage im Haus | 365 / 1.095 = 33,3 % |
| Wasser | Wasseranteil EG | 44,4 % |
| Heizung | Anteil EG an Heizung und Warmwasser | 37,8 % |

### Wasser

```
Verbrauch EG     = Kaltwasser EG + Waschbecken EG + WC Keller − WC OG + Warmwasser EG + Badewanne EG
Verbrauch OG/DG  = Kaltwasser OG/DG + Warmwasser gesamt − Warmwasser EG − Badewanne EG + WC OG − Waschbecken EG
Allgemeinwasser  = Hauszähler − Verbrauch EG − Verbrauch OG/DG
Wasseranteil EG  = (Verbrauch EG + Allgemeinwasser × Verbrauch EG / Hauszähler) / Hauszähler
```

Die Vorzeichen folgen der Leitungsführung: Der WC-Zähler im Keller zählt das WC im OG mit, deshalb wird es beim EG abgezogen.

Im Beispiel: 64 m³ im EG, 80 m³ im OG/DG, 6 m³ allgemein. `(64 + 6 × 64/150) / 150 = 44,37 %`

### Heizung und Warmwasser

```
Kosten gesamt    = (Arbeitspreis × kWh der Heizungsanlage + Grundpreis) × 1,19
Kosten Warmwasser = Kosten gesamt × Wärme Boiler / (Wärme EG + Wärme OG + Wärme Boiler)
Kosten Heizung   = Kosten gesamt − Kosten Warmwasser

Anteil EG        = Kosten Heizung    × Wärme EG / (Wärme EG + Wärme OG)
                 + Kosten Warmwasser × Warmwasser EG / Warmwasser gesamt
```

| Schritt im Beispiel | Rechnung | Ergebnis |
|---|---|---|
| Kosten gesamt | (0,26 € × 4.000 kWh + 150 €) × 1,19 | 1.416,10 € |
| davon Warmwasser | × 3,5 / 17,5 MWh | 283,22 € |
| davon Heizung | Rest | 1.132,88 € |
| Heizung EG | × 5 / 14 MWh | 404,60 € |
| Warmwasser EG | × 24 / 52 m³ | 130,72 € |
| **Mieteranteil** | | **535,32 €** |

### Allgemeinstrom

Eine Pauschale je m² und Monat, umgelegt nach Wohnfläche. Voreingestellt sind 0,05 €, änderbar auf der Seite „Kosten“. Im Beispiel: `0,05 € × 180 m² × 12 = 108 €`, davon 60/180 = 36 €.

## Rechenregeln umschalten

Der Reiter „Rechenregeln“ zeigt zu jedem Schalter, wie sich die Mietersumme ändern würde.

| Schalter | Aus | An |
|---|---|---|
| Strom-Grundpreis nur anteilig | ganzer Grundpreis zählt zur Heizung | nur der kWh-Anteil der Heizungsanlage |
| Allgemeinstrom aus dem WAGO-Zähler herausrechnen | WAGO-Zähler gilt komplett als Heizung | nur die Wärmepumpe (Shelly) zählt zur Heizung |
| Strom-Gutschriften abziehen | Bonus und Pauschale bleiben außen vor | § 14a-Pauschale mindert die Heizkosten ganz, der Bonus anteilig |
| Allgemeinwasser vollständig verteilen | ein kleiner Rest bleibt beim Vermieter | der Rest wird voll nach Verbrauch verteilt |
| Leerstand als eine Person zählen | Leerstand zählt nicht bei den Personentagen | Vermieter trägt einen Personenanteil für die leere Zeit (Voreinstellung) |
| Prozentwerte zwischendurch runden | ohne Zwischenrundung | nur zum Nachrechnen einer älteren Abrechnung, sichtbar nur für 2025 |

## Ausgabedateien

| Datei | Inhalt |
|---|---|
| `2025_Nebenkostenabrechnung_<Name>.docx` | Anschreiben und Abrechnung, je Mieter eine Datei |
| `2025_Nebenkostenabrechnung_<Name>.pdf` | dieselbe Abrechnung als PDF, erzeugt mit Word oder LibreOffice |
| `2025_Rechenweg.xlsx` | alle Eingaben und Rechenschritte als Excel-Formeln |
| `2025_Dashboard.html` | Übersicht mit Diagrammen und Rechenweg, ohne die Software zu öffnen |

![Erzeugter Brief mit Anschreiben und Abrechnung](docs/bilder/brief.png)

**Eigene Word-Vorlage:** Mitgeliefert ist `nebenkosten/vorlagen/abrechnung_neutral.docx`. Sie lässt sich in Word bearbeiten, solange die Platzhalter wie `{{SUMME}}` oder `{{M_NAME}}` erhalten bleiben. Eine Kopie unter dem Namen `abrechnung.docx` im selben Ordner hat Vorrang und kommt nicht ins Repository. Dort passt zum Beispiel eine Unterschrift als Bild hinein.

## Ordner und Dateien

```
Abrechnungen/
  2025/
    abrechnung.json          Speicherung „Standard“
    Gespeicherte Staende/    Speicherungen mit eigenem Namen
    01_Grundsteuer/          Belege
    03_Versicherungen/
    04_Schornsteinfeger/
    05_Strom/
    MVV/
    alt/                     ersetzte Belege
    Ausgabe/                 erzeugte Dateien
erstdaten/
  vorgaben.json              Vorgaben für neue Jahre
```

`Zaehlerstaende/` und `Sonstiges/` entstehen erst, wenn der erste Beleg dafür kommt. Die Ordnernamen stehen in `nebenkosten/modell.py`.

### Vorgaben für neue Jahre

`erstdaten/vorgaben.json` entsteht mit „Angaben als Vorgabe merken“ und lässt sich auch von Hand bearbeiten. Werte sind nach Jahr gestaffelt: Ein Eintrag gilt ab diesem Jahr, bis ein späterer ihn überschreibt. Für Jahre vor dem ersten Eintrag gilt der früheste.

```json
{
  "objekt": {
    "2025": {"vermieter": "Max Mustermann", "strasse": "Musterstraße 1", "plz_ort": "12345 Musterstadt",
             "gesamtflaeche": 180, "wohnflaeche": 60, "personen_vermieter": 2},
    "2026": {"personen_vermieter": 3}
  },
  "mieter": [
    {"name": "Paula Beispiel", "von": null, "bis": "2026-03-31",
     "werte": {"2025": {"anrede": "Liebe Paula", "personen": 1, "vorauszahlung_monat": 180}}},
    {"name": "Tom Muster", "von": "2026-05-01", "bis": null,
     "werte": {"2026": {"anrede": "Lieber Tom", "personen": 1, "vorauszahlung_monat": 190}}}
  ],
  "schluessel": {"2025": {"schmutzwasser": "wasser"}, "2026": {"schmutzwasser": "flaeche"}}
}
```

`von: null` heißt „wohnt schon länger dort“, `bis: null` heißt „unbefristet“. Optional sind `schluessel` (Verteilerschlüssel je Kostenart), `regeln` (Schalter) und `zaehlerdatei` (Pfad zur Excel-Datei).

## Persönliche Daten

Abrechnungen enthalten Namen, Anschriften, Unterschriften und Kontodaten. Diese Pfade sind per `.gitignore` vom Repository ausgeschlossen:

| Pfad | Inhalt |
|---|---|
| `Abrechnungen/` | Eingaben, Belege, erzeugte Dateien |
| `erstdaten/` | Vorgaben mit Namen und Adressen |
| `nebenkosten/vorlagen/abrechnung.docx` | eigene Word-Vorlage, etwa mit Unterschrift |
| `*.xlsx` | Excel-Dateien mit Zählerständen |

Vor einem Commit lohnt sich trotzdem ein Blick auf `git status`. Belege nie außerhalb dieser Ordner ablegen.

## An ein anderes Haus anpassen

**In der Oberfläche:** Flächen, Personen, Mieter, Vermieter, Kostenarten, Verteilerschlüssel, Allgemeinstrom-Pauschale und Rechenregeln.

**Im Code:**

| Änderung | Stelle |
|---|---|
| Rechnung eines weiteren Absenders auslesen | `erkennung.py`: Funktion `_name(text) -> Dokument \| None` schreiben und in `LESER` eintragen |
| andere Blattnamen oder Spalten in der Excel-Datei | `zaehlerimport.py`: `BLAETTER` |
| andere Wasserzähler oder Leitungsführung | `rechner.py`: `WASSER_EG`, `WASSER_OG`, `WARMWASSER_EG`, `WARMWASSER_OG` |
| Zähler und Kostenarten eines leeren Jahres | `vorlagen/struktur.json` |
| Belegordner | `modell.py`: `ORDNER` |

Ein neuer Stromanbieter erfordert keine Programmierung: Die Werte lassen sich unter „Zähler und Strom“ von Hand eintragen.

Nicht vorgesehen sind mehrere vermietete Wohnungen, andere Heizungsarten und ein Wechsel des Stromvertrags mitten im Jahr.

## Entwicklung

| Datei | Aufgabe |
|---|---|
| `main.py` | Startpunkt |
| `nebenkosten/modell.py` | Datenmodell (pydantic), eine JSON-Datei je Speicherung |
| `nebenkosten/rechner.py` | Rechenkern und Prüfungen, ohne Oberfläche und Dateizugriff |
| `nebenkosten/speicher.py` | Speicherungen, neue Jahre, Belegablage |
| `nebenkosten/vorgaben.py` | Vorgaben für neue Jahre |
| `nebenkosten/erkennung.py` | PDF-Rechnungen auslesen |
| `nebenkosten/zaehlerimport.py` | Zählerstände aus Excel, Prognosen |
| `nebenkosten/export_word.py`, `export_pdf.py`, `export_excel.py`, `dashboard.py` | Ausgabedateien |
| `nebenkosten/ausgabe.py` | erzeugt alle Ausgaben eines Jahres |
| `nebenkosten/oberflaeche.py` | Oberfläche (NiceGUI) |
| `nebenkosten/format.py` | deutsche Zahlen, Beträge, Daten |

**Tests**

```
conda activate nebenkosten
python -m pytest
```

Geprüft werden unter anderem Rechenkern, Mieterwechsel, Import, Speichern und Ausgaben. Ein Test vergleicht das Ergebnis mit einer echten Abrechnung und wird ohne die privaten Daten übersprungen.

**Rechenkern ohne Oberfläche**

```python
from pathlib import Path
from nebenkosten.modell import Jahr
from nebenkosten.rechner import berechne

jahr = Jahr.model_validate_json(Path("beispiel/2025.json").read_text(encoding="utf-8"))
ergebnis = berechne(jahr)
print(ergebnis.mieter[0].summe, ergebnis.mieter[0].saldo)   # 1500.68 659.32
for s in ergebnis.schritte:
    print(s.bereich, s.name, s.formel, s.wert)
```

## Häufige Fragen und Probleme

**Nach einer Aktualisierung sieht alles aus wie vorher.** Das Programm läuft noch in der alten Fassung. Das schwarze Fenster schließen und `start.bat` neu starten.

**„conda wurde nicht gefunden“.** Die Anaconda-Eingabeaufforderung öffnen, in den Programmordner wechseln und dort `start.bat` aufrufen.

**Es entsteht keine PDF.** Dafür muss Microsoft Word oder LibreOffice installiert sein. Die Word-Datei wird trotzdem erzeugt.

**„… ist noch in einem anderen Programm geöffnet“.** Die alte Ausgabedatei in Word, Excel oder dem PDF-Betrachter schließen und noch einmal erstellen.

**Beim Speichern heißt es, das Jahr wurde an anderer Stelle geändert.** Die Datei auf der Festplatte ist neuer als die geladene. „Überschreiben“ ersetzt sie durch deine Fassung. Um beide zu behalten, abbrechen und „Speichern unter“ wählen.

**Eine Rechnung wird nicht erkannt.** Entweder ist der Absender unbekannt, der Aufbau hat sich geändert oder die Datei ist ein Scan. Den Betrag auf „Kosten“ von Hand eintragen und den Beleg unter „Belege“ ablegen.

**Das Ergebnis ist ein Entwurf.** Die Übersicht listet unter „Das ist noch zu tun“ alle fehlenden Angaben mit einem Link zur passenden Seite.

## Grenzen

Ein privates Werkzeug für einen konkreten Fall, keine geprüfte Abrechnungssoftware und keine Rechtsberatung. Ob Kostenarten umlagefähig sind und welche Schlüssel gelten, ergibt sich aus Mietvertrag und Gesetz. Bitte jede Abrechnung vor dem Verschicken selbst prüfen.
