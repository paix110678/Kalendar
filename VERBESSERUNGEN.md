# Verbesserungen

Ergebnisse der technischen Bestandsaufnahme vom 1. Dezember 2026.
Die Schritte werden einzeln umgesetzt und mit gezielten Tests geprüft.

## 1. Notizen absichern und zuverlässig initialisieren

- [x] Zugriff auf Notizen auf das mit dem angemeldeten Konto verknüpfte Familienmitglied beschränken.
- [x] Notiztabellen bei der Initialisierung jeder Familiendatenbank anlegen und vorhandene Notizen erhalten.
- [x] Vertrauliche Notizinhalte aus Server- und Browserprotokollen entfernen und Entschlüsselungsfehler sichtbar machen.
- [x] Einen optionalen Übergang mit neuem und bisherigem Schlüssel implementieren; neue Notizen verwenden den neuen Schlüssel. Alte sowie gemischte Testbackups wurden wiederhergestellt.
- [x] Umverschlüsselung einer separaten SQLite-Kopie mit alten und neuen Testschlüsseln, Fehlerfällen und anschließender Wiederherstellung prüfen; das Original bleibt unverändert.
- [x] Ebenso eine separate JSON-Backupkopie umverschlüsseln und mit isolierten Daten wiederherstellen; alte Backups ohne Notizen und Fehlerfälle berücksichtigen.
- [ ] Den bestehenden Notizschlüssel und seine Sicherung prüfen. Anschließend einen sicheren Schlüsselwechsel mit Umverschlüsselung aller betroffenen Notizen und Wiederherstellungstest durchführen; den bisherigen Schlüssel erst danach aus der Versionsverwaltung entfernen. Die Git-Vergangenheit enthält ihn weiterhin; `.gitignore` schützt bereits verfolgte Dateien nicht.
- [x] Zugriffsgrenzen, Verschlüsselung, Initialisierung und Fehlerfälle testen.

## 2. Fehlerantworten vereinheitlichen

- [x] Validierungsfehler als sichere, serialisierbare 422-Antworten zurückgeben, ohne vertrauliche Eingaben zu protokollieren oder zurückzusenden.
- [x] Fehlerfälle für Anmeldung, Familienmitglieder und fehlerhaftes JSON testen. Anwendungsfehler mit eigener Fehlermeldung bleiben unverändert.

## 3. Kontowechsel absichern

- [x] Für Notizen laufende Anfragen abbrechen und angezeigte Inhalte beim Kontowechsel löschen.
- [x] Zentrale Ladevorgänge im CalendarService beim Abmelden oder Kontowechsel abbrechen und Daten leeren; verspätete Antworten für Mitglieder, Kategorien, Kalendertermine und Pläne testen.
- [x] Kontogebundene API-Anfragen beim erkannten Sitzungswechsel abbrechen; offene Seiten und Screenshots zurücksetzen. Sitzungsprüfungen dürfen eine spätere Anmeldung nicht überschreiben.
- [x] An- und Abmeldung zwischen Tabs derselben Anwendung signalisieren; bei einer anderen Sitzung Anfragen abbrechen und die Anmeldung erneut prüfen. Eine serverseitige Kontoprüfung verhindert, dass die aktuelle Oberfläche Anfragen versehentlich für ein anderes Konto ausführt.
- [x] Einlesen von Backupdateien und mehrstufiges Speichern von Familienmitgliedern gegen verspätete Fortsetzungen nach Kontowechsel oder Verlassen der Seite absichern. Ein nach Wiederherstellung geplanter Neustart wird beim Kontowechsel abgebrochen.
- [ ] Weitere nicht über die API laufende asynchrone Vorgänge prüfen. Ein Abbruch nach Versand kann eine bereits serverseitig ausgeführte Änderung nicht rückgängig machen.

Zusätzlich wurden verspätete Aktionen nach Verlassen der Einstellungen,
lange Berührungen, das Punkte-Dashboard, asynchron zugestellte Planantworten
und die Screenshot-Vorschau abgesichert. Nach Kontowechsel oder Zerstörung
der Kalenderansicht wird eine noch nicht begonnene Aufnahme nicht gestartet
und ein später eintreffendes Ergebnis verworfen. Eine bereits gestartete
Aufnahme lässt sich technisch nicht rückgängig machen. Diese Prüfung ist
keine vollständige Garantie für alle asynchronen Vorgänge.

Die Tab-Benachrichtigung benötigt `localStorage` und dieselbe Browser-Origin.
Ist der Speicher gesperrt, zeigt die Anwendung eine Warnung; die
serverseitige Kontoprüfung bleibt bei Anfragen der aktuellen Oberfläche
wirksam. Ältere oder externe Clients ohne Kontokennung nutzen weiterhin die
bisherige API und profitieren nicht von dieser zusätzlichen Prüfung.

## 4. Patchwork-Abruf verbessern

- [x] Freigaben unabhängig voneinander laden und Fehler verständlich anzeigen, statt bei einem Fehler alle Kalender auszublenden. Eine nicht erreichbare Familiendatenbank verhindert nicht mehr die gesamte Freigabeliste.
- [ ] Anzahl und Häufigkeit der Anfragen sowie Datenbanksperren messen und bei Bedarf reduzieren.
- [x] Bei einem aktualisierten Freigabestand widerrufene Kalender und geänderte Mitglieder oder Berechtigungen aus der Anzeige entfernen; fehlgeschlagene Abrufe nicht aus dem Cache anzeigen.
- [x] Abrufe in ausgeblendeten Tabs pausieren, laufende Abrufe abbrechen und angezeigte Freigaben leeren; beim Zurückkehren sofort erneut prüfen.
- [ ] Verzögerung bis zur nächsten Aktualisierung und Datenbanksperren unter Last messen; weiterhin jede serverseitige Anfrage auf aktuelle Berechtigungen prüfen.

Messung mit simulierten Frontend-Anfragen: Bei zwei angenommenen, genehmigten
Freigaben erzeugen vier sichtbare Abrufzyklen in 30 Sekunden zwölf Anfragen
(je eine Freigabeliste und zwei Kalender). Bei dauerhaft sichtbarem Tab sind
das im eingeschwungenen Zustand 18 Anfragen pro Minute. Im ausgeblendeten Tab
wurden über simulierte 60 Sekunden keine Abrufe ausgelöst; nach Rückkehr wird
sofort eine Freigabeliste angefordert. Netzlaufzeiten und Datenbanksperren
unter Last sind damit nicht gemessen. Der Server verwendet beim Abruf weiterhin
Transaktionen mit `BEGIN IMMEDIATE`; deren Auswirkungen bleiben zu prüfen.

Isolierte lokale Lastprobe mit künstlichen Testdaten, einem geteilten
Familienmitglied und einem Kalendertermin: Je Abrufzyklus wurden die
Freigabeliste und anschließend der Kalender direkt im Backend aufgerufen,
ohne HTTP oder Netzwerk. Bei zehn Zyklen pro parallelem Client ergaben sich:

| Parallele Clients | Zyklen | Median | ca. 95. Perzentil | Maximum |
| --- | ---: | ---: | ---: | ---: |
| 1 | 10 | 4,0 ms | 4,4 ms | 4,6 ms |
| 4 | 40 | 4,1 ms | 83,4 ms | 99,9 ms |
| 8 | 80 | 4,0 ms | 150,8 ms | 477,9 ms |

Bei vier parallelen Lesern und 30 zusätzlichen Änderungen am
Familienmitglied lagen die 40 Lesezyklen bei Median 3,9 ms, ca. 95. Perzentil
137,3 ms und maximal 280,9 ms; die Schreibvorgänge bei Median 2,3 ms,
ca. 95. Perzentil 12,4 ms und maximal 49,9 ms. Ein künstlich offener
Kalenderabruf verhinderte in derselben Probe eine konkurrierende
Schreibtransaktion sowohl auf der Konto- als auch auf der Familiendatenbank.
Das sind Einzelmessungen auf diesem Rechner, keine Produktionslasttests.
Die Sperren bleiben vorerst erhalten: Eine Änderung muss die
Berechtigungsprüfung während gleichzeitiger Widerrufe weiterhin absichern.

Ein gezielter Nebenläufigkeitstest widerruft eine Freigabe zwischen der
ersten Berechtigungsprüfung und dem Sperren der Datenbanken. Die erneute
Prüfung verweigert anschließend den Kalenderabruf. Ein weiterer Test prüft
zwölf HTTP-Kalenderabrufe mit vier parallelen Clients über den internen
TestClient. Er verwendet kein Netzwerk und ersetzt keine Lastmessung im
Produktivbetrieb.

Mit simulierter Uhr: Erfolgt ein Widerruf eine Sekunde nach einem Abruf,
wird der Kalender beim nächsten erfolgreichen Listenabruf neun Sekunden
später entfernt. Netzlaufzeit, Fehler und Serverlast können die Anzeige
weiter verzögern; ausgeblendete Tabs prüfen beim Zurückkehren erneut.

## 5. Datenbankmigrationen strukturieren

- [x] Bestehende Initialisierung und Migrationspfade in der Backend-Dokumentation erfassen.
- [x] Einen älteren Backupstand mit fehlenden Profilspalten, verschlüsselten Notizen und Wiederherstellungsbackup testen; wiederholte Migration und den Erhalt fehlerhafter Backup-Dateien prüfen.
- [x] Unveränderte Fächer und Kalendertermine bei der Initialisierung nicht erneut schreiben, damit der Änderungszähler und unveränderte Backups stabil bleiben.
- [x] Fehler beim Ersetzen der Datenbank, beim Commit und bei der Rücksicherung mit isolierten Datenbanken testen. Scheitert die Rücksicherung, bleibt die alte Datenbank als temporäre Wiederherstellungskopie erhalten und ihr Pfad wird kritisch protokolliert.
- [x] Bei Backupmigration keine vorhandenen `.json.migrating`-Dateien überschreiben oder löschen; bei fehlgeschlagenem Ersetzen bleibt das Original erhalten und ein erneuter Versuch ist möglich.
- [x] Konstruierte ältere und aktuelle Backups mit unterschiedlichen `user_version`-Werten sowie `application_id` auf wiederholte Initialisierung und Wiederherstellung prüfen.
- [x] Ausgewählte historische Stundenplan-Tabellen nach den Projektständen `e0119c2` und `e590b93` mit Testdaten für Zuordnungen, Kalendertermine und tagesspezifische Zeiten initialisieren und als Backup wiederherstellen.
- [ ] Versionierte, wiederholbare Migrationen schrittweise einführen, ohne vorhandene Familiendaten oder Backups zu verändern.
- [ ] Aktualisierung älterer Datenbanken und Wiederherstellung mit Tests abdecken.

Vor der Umstellung beachten: Die bestehende Initialisierung enthält mehrere
Commits und ist nicht insgesamt atomar. Backups speichern `user_version`, und
die heutige Backup-Migration kann bestehende Backup-Dateien ersetzen. Eine
Versionsnummer darf deshalb nicht ohne kompatiblen Übergang und getestete
Wiederherstellung eingeführt werden.
Die bisherige Prüfung deckt einen konstruierten älteren Schemazustand mit
mehreren Versionswerten, ausgewählte historische Tabellen und Fehler beim
Ersetzen ab, nicht sämtliche historischen Datenbankversionen oder alle
möglichen Ausfälle. Die Initialisierungscodes der Stände `e0119c2`,
`e590b93`, `332d12d` und `a913fb7` setzen weder `user_version` noch
`application_id`. Daraus lassen sich jedoch keine Werte für alle tatsächlich
vorhandenen oder importierten Datenbanken ableiten.

Für den sicheren Abschluss: historische Schema- und `user_version`-Stände
erfassen, einen kompatiblen Versionsübergang samt atomaren Einzelschritten
entwickeln und mit Kopien echter historischer Sicherungen testen. Erst nach
nachgewiesener Wiederherstellung darf ein Übergang produktive Dateien ändern.

Für den Schlüsselwechsel: alle betroffenen Familiendatenbanken und
Backupstände sowie den tatsächlich verwendeten Schlüssel ermitteln, sichere
Kopien erstellen, einen rücksetzbaren Umverschlüsselungsprozess testen und
alte Backups samt Schlüsselaufbewahrung berücksichtigen. Der produktive
Wechsel und das Entfernen des versionierten Schlüssels bleiben bis dahin offen.
Der versionierte Schlüssel ist als offengelegt zu behandeln; das Entfernen
aus dem aktuellen Stand allein bereinigt nicht die Git-Vergangenheit.
Die neue Übergangskonfiguration entschlüsselt wahlweise mit einem bisherigen
Schlüssel, verschlüsselt neu jedoch nur mit dem aktuellen. Sie verändert
bestehende Notizen und Backups nicht automatisch und ist nicht produktiv
aktiviert. Bei mehr als einem historischen Schlüssel sind zusätzliche
Wiederherstellungsschritte nötig; Näheres steht in der Backend-Dokumentation.
Das neue Kopienwerkzeug verändert weder laufende Datenbanken noch vorhandene
JSON-Backups oder Schlüssel. Sein Ergebnis ist ein Zeitpunktstand und darf nicht ohne
koordinierten Schreibstopp und verifizierte Wiederherstellung produktiv
übernommen werden.

## 6. Stundenplan-Oberfläche vereinfachen

- [x] Die doppelten Stundenzeilen für einheitliche und tagesspezifische Zeiten in einer Vorlage zusammenfassen.
- [x] Validierung, Tastaturbedienung und Darstellung für beide Varianten testen; Zeitfelder haben eindeutige Accessibility-Beschriftungen.

## 7. Abschlussprüfung

- [ ] Backend- und Frontendtests sowie Browserprüfungen und Produktions-Build ausführen.
- [ ] Dokumentation und offene Einschränkungen aktualisieren.

Die Abschlussprüfung bezieht sich auf alle Verbesserungen und bleibt bis zu
deren Umsetzung offen.

Zwischenprüfung am 1. Dezember 2026: 95 Backendtests, 125 Frontendtests und
11 Browsertests bestanden; der Produktions-Build war erfolgreich. Bestehende
CSS-Budget- und Python-Abhängigkeitswarnungen bleiben offen. Nach der
anschließenden Prüfung aktiver Freigabemitglieder bestanden die gezielten
Backend- und Frontendtests sowie der Build erneut.

Weitere Zwischenprüfung am 1. Dezember 2026: 132 Frontendtests und 11
Browsertests bestanden; der Produktions-Build war erfolgreich. Änderungen
an der serverseitigen Verarbeitung waren bei diesem Schritt nicht nötig.

Zwischenprüfung der Tab-Synchronisierung: 96 Backendtests, 139 Frontendtests
und 12 Browsertests bestanden; der Produktions-Build war erfolgreich.
CSS-Budget- und Python-Abhängigkeitswarnungen bestehen weiterhin.

Zwischenprüfung der asynchronen Fortsetzungen: 145 Frontendtests und 12
Browsertests bestanden; der Produktions-Build war mit CSS-Budgetwarnungen
erfolgreich.

Zwischenprüfung des Patchwork-Abrufs: 147 Frontendtests und 12 Browsertests
bestanden; der Produktions-Build war mit CSS-Budgetwarnungen erfolgreich.

Zwischenprüfung der Backup-Migration: 99 Backendtests bestanden;
Python-Abhängigkeitswarnungen bestehen weiterhin.

Aktuelle Zwischenprüfung: 104 Backendtests, 156 Frontendtests und 12
Browsertests bestanden; der Produktions-Build war erfolgreich. Bestehende
CSS-Budget- und Python-Abhängigkeitswarnungen bleiben bestehen. Die
Abschlussprüfung aller Verbesserungen bleibt wegen der oben genannten
offenen Voraussetzungen ausstehend.

Nach dem Schlüsselübergang: 106 Backendtests bestanden. Die neue
Konfiguration wurde ausschließlich mit isolierten Testdaten geprüft; der
produktive Schlüsselwechsel bleibt offen.

Nach dem Kopienwerkzeug: 115 Backendtests bestanden, darunter Tests für
gemischte Schlüssel, fehlerhafte Notizen, vorhandene Zieldateien und die
Wiederherstellung einer umverschlüsselten Testkopie. Produktivdaten und
vorhandene Backups wurden nicht verändert.

Nach der Erweiterung für JSON-Backups: 123 Backendtests bestanden. Die
Wiederherstellung wurde mit einer umverschlüsselten Testkopie geprüft;
Originale und produktive Schlüssel bleiben unverändert.

Nach der Absicherung der Backupmigration: 129 Backendtests bestanden. Die
Tests verwenden konstruierte Datenbankstände; versionierte Migrationen und
die Prüfung echter historischer Sicherungen bleiben offen.

Nach den zusätzlichen historischen Stundenplantests: 131 Backendtests
bestanden. Die nachgebauten Tabellenausschnitte ersetzen keine Prüfung
vollständiger historischer Produktivdatenbanken oder Backups.

Releaseprüfung für Version 1.4.1: 131 Backendtests, 156 Frontendtests und
12 Browsertests bestanden. Der Produktions-Build mit Version 1.4.1 war
erfolgreich; bestehende CSS-Budget- und Python-Abhängigkeitswarnungen bleiben.
Die oben aufgeführten noch offenen Verbesserungen sind nicht abgeschlossen.
