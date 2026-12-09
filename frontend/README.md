# Frontend

This project was generated using [Angular CLI](https://github.com/angular/angular-cli) version 21.2.20.

## Kalender-Grid und Versionsnummer

Das Kalender-Grid wird als lokales npm-Paket aus `vendor/` eingebunden. Aktuell wird Version `0.4.5` verwendet. Die verwendete Version ist in `package.json` und `package-lock.json` festgelegt; beide Dateien und das zugehörige Paketarchiv müssen bei einem Update gemeinsam angepasst werden.

Die Deploy-Pipeline setzt die angezeigte Kalender-Version bei erfolgreichem Deployment auf `1.4.13`. Der Releasewert wird in `.github/workflows/deploy.yml` gepflegt; die Frontend-Version steht zusätzlich in `package.json` und `package-lock.json`.

## Version 1.4.13

- Zeugnisse lassen sich unter **Einstellungen → Mitglieder** aus Fotos erfassen; der Titel wird aus der ersten erkannten Textzeile vorgeschlagen. Der Bereich **Schule** bleibt die Ansicht für Ziele.
- Der Familien-Posteingang öffnet als eigene Ansicht; Profil- und Statussymbole im Kalenderkopf sind vereinheitlicht.
- KI-Agenten erhalten beim Anlegen passende Beschreibungen für Ernährung, Schule, Sport und Finanzen.

## Version 1.4.12

- Vokabelsammlungen können mit Fach/Sprache, Klasse und Titel angelegt werden; die Anlegezeit wird angezeigt.
- Vokabelvorschläge aus Fotos, eingefügtem Text, TXT, PDF und DOCX lassen sich vor dem Speichern prüfen und bearbeiten. Quelldateien werden nicht dauerhaft gespeichert.

## Version 1.4.11

- Erwachsene erhalten im Familien-Posteingang Meldungen zu Vokabelübungen, Korrekturen und eingelösten Belohnungen; jedes Konto bestätigt unabhängig.
- Wiederholte Belohnungseinlösungen sind abgesichert, Nachrichteninhalte verschlüsselt gespeichert und Lösungsfotos nur über den geschützten Abruf verfügbar.
- Lernniveau und nachträgliche Korrekturen ergänzen den Vokabeltrainer. Der Praxistest auf dem Raspberry Pi steht aus.

## Version 1.4.10

- KI-Agenten lassen sich unter **Einstellungen → KI** verwalten und als Lehrer für die KI-Auswertung im Vokabeltrainer auswählen.
- Der Vokabeltrainer bietet Lektionen, Übungen, Schulbuchscan, optionale Lösungsfoto-Auswertung und bestätigte Übungsschwerpunkte.
- Erwachsene sehen im Posteingang Übungsabschlüsse, Korrekturen und eingelöste Belohnungen und bestätigen Nachrichten für ihr eigenes Konto. Ein Praxistest auf dem Raspberry Pi steht aus.

## Version 1.4.9

- Das Deployment startet den Modell-Download erst nach dem Kalender und berücksichtigt längere Docker-Antwortzeiten auf dem Raspberry Pi.

## Version 1.4.8

- Die Ollama-Version wurde aktualisiert, damit das aktuelle Standardmodell heruntergeladen werden kann.

## Version 1.4.7

- Ollama läuft als interner Docker-Dienst; das konfigurierte Modell wird beim Deployment automatisch geladen und dauerhaft gespeichert.
- Der Kalender bleibt während des Modell-Downloads verfügbar; ein fehlgeschlagener Download wird im Deployment gemeldet.

## Version 1.4.6

- Die lokale KI erstellt Übungsaufgaben und prüft fotografierte oder ausgewählte Lösungen.
- Übungsaufgaben und einzelne Bewertungen mit Prozentwert, Schwächen, Tipps und Erklärungen werden verschlüsselt gespeichert und können erneut geübt oder gelöscht werden.
- Der Bearbeitungsstatus und der Zeitpunkt der Übermittlung an die KI sind sichtbar. KI-Bewertungen können Fehler enthalten und sind keine Schulnoten.

## Version 1.4.5

- Die Hausaufgabenhilfe verarbeitet Aufgabenbilder lokal mit PaddleOCR und Ollama, ohne ein Zeugnis vorauszusetzen.
- In Hausaufgabenhilfe, Schule, Rezepten und Sport stehen Kamera und Bilddateiauswahl getrennt zur Verfügung.
- Die KI-Einstellungen stehen in der separaten `ai.env`; Hinweise zum Deployment enthält die [Backend-Dokumentation](../backend/README.md#homework-assistance).

## Version 1.4.4

- Die Familienkalender-Verbindungen zeigen die beteiligten Familien getrennt an. Beide Konten stimmen der gegenseitigen Namenssichtbarkeit ausdrücklich zu; Kalenderzugriff wird weiterhin pro Familienmitglied angefragt und freigegeben.
- Freigabeanfragen werden per E-Mail zugestellt und können nach einem Versandfehler erneut gesendet werden. Sichtbarkeit und Farbe fremder Familienmitglieder lassen sich anschließend persönlich einstellen.
- Kalenderzugriffe prüfen aktuelle Freigaben auch bei parallelen Änderungen und Widerrufen. Veraltete Anfragen und Anzeigen werden bei Kontowechsel, Abmeldung oder ausgeblendeter Kalenderansicht verworfen.
- Ein lokales Hilfsprogramm ermöglicht bestätigte Testkonten mit `.invalid`-Adressen ohne SMTP-Versand.

## Version 1.4.3

- Der Mitgliederbaum zeigt die eigene Familie und eingeladene Konten getrennt an; die aktuelle Familienzuordnung ist in den Mitgliedseinstellungen sichtbar.
- Erwachsene können Konten anderer Familien per E-Mail einladen. Nach gegenseitiger Zustimmung sehen die beiden beteiligten Konten zunächst nur die Namen aller Familienmitglieder.
- Verknüpfte Konten entscheiden über ihren eigenen Kalender. Bei Mitgliedern ohne Konto entscheidet ein Erwachsener der Familie; Freigaben können widerrufen werden. Bestehende Patchwork-Freigaben bleiben unverändert.
- Beim Löschen eines Familienmitglieds ersetzt der einheitliche Toast mit Abbruchmöglichkeit den Browserdialog. Der Mitgliederabruf verwirft veraltete Antworten.

Die neue Einladung verschiebt weder Konten noch Familienmitglieder zwischen Familien.

## Version 1.4.2

- Datenbankinitialisierung und versionierte Migrationen laufen je Kalenderdatenbank in einer gemeinsamen Transaktion. Bestehende Backups werden beim Start geprüft, aber nicht mehr umgeschrieben.
- Die Patchwork-Freigabeliste vermeidet wiederholte Zugriffe auf dieselbe Quellfamilie; die Berechtigungsprüfungen bleiben erhalten.
- Notizschlüssel und lokale Datenbanken werden aus Docker-Buildkontexten ausgeschlossen. Der bisher versionierte Schlüssel bleibt in der Git-Vergangenheit und muss für alte Daten sicher aufbewahrt werden.
- Fehler bei der Hintergrundsuche nach Updates werden protokolliert. Eine kritische Meldung für eine Entwicklungsabhängigkeit wurde behoben.

## Schule, Sport und Einkauf

Erwachsene Familienkonten können in Schule und Sport ein Kind auswählen. Kinder- und Jugendkonten sehen nur ihr verknüpftes Familienmitglied. Zeugnisse, Sportwerte und Ziele werden verschlüsselt gespeichert; Einrichtung und Sicherung des Schlüssels sind in der [Backend-Dokumentation](../backend/README.md#school-reports-and-sport-data) beschrieben.

### Vokabeltrainer

Im Bereich **Vokabeltrainer** wählen Erwachsene ein Kind, legen eine Lektion
mit Sprache an und tragen Wortpaare mit optionalem Beispiel ein. Wortpaare
können bearbeitet oder nach Bestätigung aus der Lektion entfernt werden; sie
bleiben verschlüsselt im Verlauf gespeichert. Kinder und Jugendliche sehen nur
die Lektionen ihres eigenen Profils. Für jede Sprache und jedes Kind kann ein
zuvor unter **Einstellungen → KI** angelegter Lehrer ausgewählt werden.
Diese Auswahl beeinflusst die KI-Auswertung neuer Übungen, aber noch nicht
die Auswahl oder Erstellung der Fragen. Für dieselbe Sprache muss die Schreibweise einschließlich Groß- und
Kleinschreibung in den Lektionen übereinstimmen. Sind fünf unterschiedliche
Wörter fällig, kann das Kind sie auf Papier übersetzen und anschließend
selbst mit den Lösungen vergleichen und bewerten. Eine abgeschlossene Übung
kann frühestens am nächsten Kalendertag wiederholt werden. Optional kann ein
Lösungsfoto nach Kontrolle der Vorschau mit der lokalen KI ausgewertet werden.
Der Vorschlag ist vor dem Abschluss veränderbar. Bei erfolgreicher Auswertung
wird das Foto ab Upload höchstens 24 Stunden verschlüsselt gespeichert und
kann von Erwachsenen im Übungsverlauf angesehen werden. Abgeschlossene
Antworten können dort nachträglich als richtig korrigiert werden; die
ursprüngliche Bewertung bleibt sichtbar. Erwachsene erhalten eine Nachricht im Posteingang.

Der Posteingang wird beim Öffnen und bei sichtbarer App regelmäßig aktualisiert.
Es gibt keinen externen Push-Dienst und keine Offline-Garantie. Lösungsfotos
können vor ihrem Ablauf geöffnet werden; danach wird die fehlende Verfügbarkeit
beim Abruf angezeigt. Eine noch unbestätigte Belohnungseinlösung wird für einen
erneuten Versuch im selben Tab vorgemerkt; andere Tabs sind unabhängig.

Bei **Fast richtig** oder **Falsch** können bis zu zwei Themen für die
Antwort ausgewählt werden. Vorgeschlagene KI-Themen lassen sich ändern oder
entfernen; ohne ausgewähltes Thema entsteht kein neuer Übungsschwerpunkt.
Aktive Schwerpunkte werden angezeigt und bis zu zwei passende fällige Wörter
pro neuer Übung bevorzugt. Das Lernniveau kann angepasst werden, wenn jede
der letzten drei Übungen mindestens eine bewertete Antwort enthält. Es gilt
je Familienmitglied, Sprache und Lehrer und dient als Hinweis für die
KI-Erklärung verwendet. Die Wortauswahl ändert sich durch das Niveau noch
nicht. Die Werte sind keine Noten.

Erwachsene können unter **Vokabelseite fotografieren** eine Schulbuchseite
aufnehmen oder auswählen. Das Foto wird im Browser auf höchstens 896 Pixel
an der längsten Seite verkleinert und zur lokalen KI gesendet. Das Buchfoto
wird nicht dauerhaft gespeichert; nur ausdrücklich bestätigte Wortpaare
werden verschlüsselt übernommen. Die Vorschläge können Fehler enthalten und
müssen vor dem Speichern geprüft werden.

### Hausaufgabenhilfe

Unter **Einstellungen → KI** können Erwachsene familienbezogene KI-Agenten mit
Namen und einer Beschreibung als Systemprompt anlegen, bearbeiten und löschen.
Die Beschreibung wird unverschlüsselt in der Familiendatenbank und in
Kalenderbackups gespeichert; dort keine persönlichen oder sensiblen Angaben
eintragen. Der gewählte Lehrer beeinflusst die KI-Auswertung der Lösungsfotos;
Hausaufgabenhilfe, Ernährung und Sport sind noch nicht mit Agenten verbunden.

Im eigenen Bereich **Hausaufgabenhilfe** können Erwachsene ein Kind auswählen; Kinder- und Jugendkonten sehen nur ihr verknüpftes Familienmitglied. Ein Zeugnis oder Zeugnis-Schlüssel ist nicht erforderlich. Du kannst ein Foto aufnehmen oder eine vorhandene JPEG- oder PNG-Datei auswählen; diese Möglichkeiten gibt es auch für Schule, Rezepte und Sport. Das Aufgabenbild wird im Browser auf höchstens 1600 Pixel an der längsten Seite verkleinert. Für vorhandene Aufgaben stehen **Erklären**, **Schrittweise lösen** und **Zusammenfassen** zur Verfügung; die Antwort erscheint beim Erstellen und kann kopiert werden. Bilder und erkannter Bildtext werden nicht gespeichert. Texterkennung und KI-Verarbeitung laufen lokal auf dem Raspberry Pi; Antworten können Fehler enthalten und sollten geprüft werden. Hinweise zur separaten KI-Konfiguration, zu Ollama und zum Erststart stehen in der [Backend-Dokumentation](../backend/README.md#homework-assistance).

Für eine Übungsaufgabe Fach und optional ein Thema eingeben und **Übungsaufgabe erstellen** wählen. Dabei gehen diese Angaben an die lokale KI. Die fertige Aufgabe wird verschlüsselt gespeichert und kann später erneut geübt oder samt Bewertungen gelöscht werden. Danach die Aufgabe lösen, die Lösung fotografieren oder eine Bilddatei auswählen und **Lösung prüfen** wählen. Erst dann wird das Bild zum Server gesendet; die lokale KI erhält den erkannten Text zusammen mit der Übungsaufgabe. Jeder Versuch speichert eine eigene geschätzte Prozentbewertung, Hinweise auf Schwächen, Tipps und Erklärungen; bei unsicherer Lesbarkeit kann die Bewertung ausbleiben. Handschrift kann falsch oder gar nicht erkannt werden, und auch die KI-Prüfung kann Fehler enthalten. Über **Vorhandene Aufgabe bearbeiten** bleibt die bisherige Bildhilfe verfügbar. Der Status zeigt Verarbeitung und Wartezeit an.

Rezepte und Einkaufsliste sind innerhalb der Familie gemeinsam. Zutaten lassen sich aus Rezepten auf die Einkaufsliste übernehmen. Ein Doppelklick oder Doppeltipp streicht einen Artikel beziehungsweise stellt ihn wieder her; erst **Speichern** entfernt gestrichene Artikel. Die Markierung wird bereits vorher gespeichert. Automatische Angebotsvorschläge sind noch nicht angebunden; die Vorprüfung steht in [ANGEBOTE.md](../ANGEBOTE.md).

## Komponenten und Einstellungen

Die Anmeldung, der Kalenderheader und der Fehlerbericht sind in der `CalendarShell` angeordnet. Die `ConfigComponent` koordiniert Menü, Navigationsbaum, Hauptbereich und Aktionsleiste als vier eigene Komponenten. Der Baum bleibt links, während Hauptbereich und Aktionsleiste rechts dieselbe Breite verwenden. Die Config-Komponente gibt den gemeinsamen Hintergrund vor; ihre vier Teilbereiche verwenden keine abweichenden Flächenhintergründe.

Die Einstellungsstruktur ist unter `components/body/config/` in die vier Bereiche `menu/`, `tree/`, `main/` und `action-footer/` gegliedert. `config.component.ts`, `.html` und `.css` bilden die gemeinsame Konfigurationsfläche und binden diese vier Komponenten ein. Die Inhalte unter `main/` sind nach Bereichen getrennt: Familienmitglieder unter `users/`, Anmeldekonten unter `accounts/` und Anzeigeeinstellungen unter `display-settings/`. Der Navigationsbaum enthält unter „Konten“ vorhandene Konten und offene Einladungen; ohne Auswahl wird dort das Einladungsformular angezeigt. Bei ausgewählten Konten oder Einladungen erscheinen Details beziehungsweise Bearbeitungsaktionen. Der Baum wird im Bereich „Anzeige“ ausgeblendet.

Der Color Picker bietet Standardfarben, gespeicherte eigene Farben und den direkten Aufruf des nativen Farbwählers über „Custom“.

Wetterstandorte werden in den Einstellungen ausschließlich über die Postleitzahl angelegt; Ort und Koordinaten werden ermittelt und nur lesbar angezeigt. Die Auswahl des Wetterstandorts erfolgt pro Konto in den Kontodetails im Kopfbereich.

In den Kontodetails kann jedes Konto die sichtbaren Familienmitglieder für die eigene Kalenderansicht festlegen. Das Auge im Kalenderkopf speichert dieselbe persönliche Auswahl. Die Sichtbarkeit ändert keine Konten oder Zugriffsrechte; Kinder, Jugendliche und Gäste sehen weiterhin nur die für sie zugelassenen Familienmitglieder. Früher ausgeblendete Mitglieder bleiben zunächst ausgeblendet und können persönlich eingeblendet werden. Vorher gesperrte Konten bleiben gesperrt, bis sie unter **Einstellungen → Konten** ausdrücklich wieder freigegeben werden.

### Patchwork-Freigaben

Unter **Kontodetails → Familienkalender** können Erwachsene ein Konto einer anderen Familie per E-Mail einladen. Nach Annahme sehen das einladende und das eingeladene Konto die Namen aller Mitglieder der jeweils anderen Familie; die Kalender bleiben getrennt. Unter **Einstellungen → Mitglieder** erscheinen die Familien getrennt. Beide beteiligten Konten können dort für einzelne fremde Mitglieder eine Freigabe erbitten und sehen, wenn eine Bestätigung aussteht. Das verknüpfte Konto des Mitglieds oder, bei Mitgliedern ohne Konto, ein Erwachsener der Familie erhält eine E-Mail und entscheidet über die lesende Freigabe. Erst danach lassen sich Sichtbarkeit und Farbe für den eigenen Kalender einstellen. Kalendertermine sind nicht automatisch freigegeben. Die Verbindung kann widerrufen werden. Ältere Einladungen behalten ihren bisherigen Sichtbarkeitsumfang; für zusätzliche Namenssichtbarkeit ist eine neue Einladung nötig. Für Einladungen an noch nicht registrierte Personen und für Freigabeanfragen ist E-Mail-Versand erforderlich. Eine gespeicherte Anfrage kann bei einem Versandfehler erneut gesendet werden.

Daneben bleiben die bisherigen Patchwork-Freigaben bestehen:

Erwachsene finden die Freigaben in ihren Kontodetails und unter **Einstellungen → Konten**. Dort wählen sie Familienmitglieder und die E-Mail-Adresse eines Erwachsenen aus und vergeben Lese- oder Bearbeitungsrechte für Kalendertermine. Besteht noch kein Konto, erhält die Person eine E-Mail zur Registrierung einer eigenen Familie. Die Einladung ist sieben Tage gültig und kann widerrufen werden. Nach E-Mail-Bestätigung und Anmeldung erscheint die Freigabe in ihren Kontodetails. Bereits registrierte Erwachsene finden die Anfrage direkt dort. Alle aktiven Erwachsenen der freigebenden Familie müssen zustimmen; danach kann die eingeladene Person die angezeigten Familienmitglieder prüfen und die Freigabe annehmen. Beide Seiten können sie widerrufen. Neue aktive Erwachsene setzen die Freigabe bis zu ihrer Zustimmung aus.

Angenommene Kalender erscheinen gemeinsam mit dem eigenen Kalender. Ihre Anzeige lässt sich pro Freigabe ausblenden, ohne den Zugriff zu ändern. Bearbeitbare fremde Kalendertermine werden in den Patchwork-Freigaben angelegt oder geändert; im Kalender selbst bleiben sie gesperrt. Es werden nur Eventarten angeboten, die bereits in sichtbaren Terminen freigegebener Familienmitglieder verwendet werden. Gibt es noch keine, muss die freigebende Familie zunächst einen solchen Termin anlegen. Änderungen und Widerrufe anderer Konten werden beim nächsten Abruf innerhalb von etwa zehn Sekunden übernommen.

Eine Patchwork-Freigabe betrifft nur den Kalender; Schule, Sport, Einkauf, Rezepte und Einstellungen bleiben getrennt. Kinder und Jugendliche können weiterhin über die separate Familieneinladung ein Konto in ihrer Familie erhalten. Erwachsene und Gäste werden stattdessen über Patchwork eingeladen; ältere, noch nicht angenommene Erwachsenen- oder Gasteinladungen müssen neu als Patchwork-Freigabe erstellt werden. Bei einer Kalender-Wiederherstellung werden ausgehende Freigaben und offene Patchwork-Einladungen sowie gegenseitige Namensverbindungen als eingeladene Familie widerrufen und müssen erneut eingerichtet werden.

Das verschachtelte Komponentenlayout ist in [COMPONENTS.mmd](src/app/components/COMPONENTS.mmd) dargestellt.
Der Frontend-Testlauf ist mit Vitest konfiguriert; die GitHub-Actions-Pipeline führt Frontend-Tests, Frontend-Build und Backend-Tests vor einem Deployment aus. Compose prüft die Backend- und Frontend-Healthchecks; bei fehlgeschlagenem Start oder Healthcheck werden die vorherigen Images wieder aktiviert.

## Screenshot im Fehlerbericht

Für den Screenshot verwendet die `CalendarShell` `html2canvas`. Die eingesetzte Version 1.x kann moderne CSS-Farbfunktionen wie `oklch()`, `oklab()`, `lch()` und `lab()` nicht verarbeiten und bricht die Aufnahme mit „unsupported color function“ ab. Vor dem Rendern werden diese Farben deshalb ausschließlich im geklonten Dokument in RGBA umgewandelt. So bleibt die Darstellung der laufenden Anwendung unverändert. Diese Umwandlung darf erst entfernt werden, wenn die eingesetzte Screenshot-Bibliothek die betreffenden CSS-Farben nachweislich unterstützt.

## Development server

To start a local development server, run:

```bash
ng serve
```

Once the server is running, open your browser and navigate to `http://localhost:4200/`. The application will automatically reload whenever you modify any of the source files.

## Code scaffolding

Angular CLI includes powerful code scaffolding tools. To generate a new component, run:

```bash
ng generate component component-name
```

For a complete list of available schematics (such as `components`, `directives`, or `pipes`), run:

```bash
ng generate --help
```

## Building

To build the project run:

```bash
ng build
```

This will compile your project and store the build artifacts in the `dist/` directory. By default, the production build optimizes your application for performance and speed.

## Running unit tests

To execute unit tests with the [Vitest](https://vitest.dev/) test runner, use the following command:

```bash
ng test
```

For screenshot color and layout tests in a real browser, install Chromium once with `npx playwright install chromium` and run `npm run test:screenshot`. The CI runs these tests before deployment.

## Running end-to-end tests

For end-to-end (e2e) testing, run:

```bash
ng e2e
```

Angular CLI does not come with an end-to-end testing framework by default. You can choose one that suits your needs.

## Anmeldung und öffentlicher Betrieb

Die API verlangt eine Anmeldung. Für die erste Familie wird die erste Registrierung zum Admin; weitere Registrierungen legen eigene, getrennte Familienkalender an. Familienadmins laden Kinder und Jugendliche über **Einstellungen → Konten** ein; für Erwachsene und Gäste verwenden sie die Patchwork-Freigaben.

Vor der Freigabe müssen im Backend mindestens `KALENDAR_PUBLIC_URL` mit der extern erreichbaren HTTPS-Adresse sowie `KALENDAR_SMTP_HOST` und `KALENDAR_SMTP_FROM` konfiguriert werden. Optional sind `KALENDAR_SMTP_PORT` (Standard `587`), `KALENDAR_SMTP_USER` und `KALENDAR_SMTP_PASSWORD`. Port `465` verwendet implizites TLS; andere Ports starten TLS vor dem Versand. Geheimnisse gehören in die Deployment-Umgebung, nicht in den Quellcode.

Für lokale Tests ohne SMTP kann in einem Terminal im Repository mit `python backend\create_local_test_account.py` ein bestätigtes Testkonto mit eigenem Familienkalender angelegt werden. Das Werkzeug fragt Name, Testadresse mit der Endung `.invalid` und Passwort interaktiv ab; es verwendet nur die bestehenden lokalen Standarddatenbanken ohne Pfadüberschreibungen. Es versendet keine E-Mail und ist nicht für den öffentlichen Betrieb bestimmt. Die Registrierung in der Oberfläche benötigt weiterhin SMTP.

Die Sitzungscookies sind standardmäßig nur über HTTPS zulässig (`KALENDAR_COOKIE_SECURE=true`). TLS muss am öffentlichen Reverse-Proxy terminiert werden. Die Backend-Ports sind in der Compose-Konfiguration nur an Loopback gebunden und sollen nicht direkt ins Internet veröffentlicht werden. `KALENDAR_CORS_ORIGINS` enthält kommasepariert die erlaubten Frontend-Ursprünge.

Vor der allerersten Registrierung auf einer Datenbank mit vorhandenen Kalenderdaten muss `KALENDAR_BOOTSTRAP_TOKEN` als zufälliger, mindestens 32 Zeichen langer geheimer Wert gesetzt werden. Bei der Registrierung des ersten Admins ist dieser Wert als Übernahme-Token anzugeben. Damit wird verhindert, dass ein beliebiger Internetnutzer den vorhandenen Familienkalender übernimmt. Der Token wird nach der ersten erfolgreichen Übernahme nicht mehr benötigt und sollte anschließend entfernt werden.

Konten, Familienzuordnungen und Sitzungen liegen in `KALENDAR_AUTH_DB_PATH`; zusätzliche Familienkalender liegen unter `KALENDAR_TENANT_DB_DIR`. Beide Verzeichnisse müssen wie die bestehende Kalenderdatenbank dauerhaft und mit restriktiven Dateiberechtigungen gespeichert werden. Die vorhandene Backup-Funktion exportiert jeweils nur die Kalenderdatenbank, nicht die Konten-/Sitzungsdatenbank; für eine vollständige Wiederherstellung muss deshalb zusätzlich das gesamte persistente `/data`-Volume gesichert werden. Diese Sicherungen enthalten Passwort-Hashes und Sitzungstoken-Digests und müssen verschlüsselt sowie zugriffsbeschränkt aufbewahrt werden. Entwicklungsserver unter HTTP benötigen explizit `KALENDAR_COOKIE_SECURE=false`; diese Einstellung darf nicht für den öffentlichen Betrieb verwendet werden.

Backend-Tests ausführen:

```bash
cd backend
python -m pytest
```

## Additional Resources

For more information on using the Angular CLI, including detailed command references, visit the [Angular CLI Overview and Command Reference](https://angular.dev/tools/cli) page.
