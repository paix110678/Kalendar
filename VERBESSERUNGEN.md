# Verbesserungen

Ergebnisse der technischen Bestandsaufnahme vom 1. Dezember 2026.
Die Schritte werden einzeln umgesetzt und mit gezielten Tests geprüft.

## Vokabeltrainer – Entwurf

Die Architektur, Datenbank, API, KI-Schemas und modularen Schritte stehen im
[Vokabeltrainer-Entwurf](VOKABELTRAINER.md).

- [x] Backend-Grundlage für familien- und profilbezogene Lektionen und
  verschlüsselte Wortpaare einschließlich Datenmigration, Backup und
  Kastenregeln erstellen.
- [x] Oberfläche für Kinderprofil, Lehrerwahl, Lektionen und manuelle Wortpaare ergänzen.
- [x] Fünferübungen mit Selbstbewertung, Kastenstand, Verlauf und lokaler Fotovorschau ergänzen.
- [x] Schulbuchseiten lokal per Ollama auslesen und Vorschläge vor der Übernahme prüfen.
- [x] KI-Auswertung, verschlüsselte 24-Stunden-Fotos und bestätigte Übungsschwerpunkte ergänzen.
- [x] Lernniveau je Profil, Sprache und Lehrer für KI-Erklärungen berechnen.
- [x] Nachträgliches Richtigstellen mit protokollierter Bewertung und Neuberechnung ergänzen.
- [x] Eltern-Posteingang mit getrennten Bestätigungen ergänzen.
- [x] Vokabelsammlungen mit Fach/Sprache, Klasse und Titel sowie geprüftem Import aus Foto, Text, TXT, PDF und DOCX ergänzen.
- [x] Niveauabhängige Wortvorschläge mit SQL-RAG und expliziter Prüfung vor dem Speichern ergänzen.

## KI-Agenten in den Einstellungen

- [x] Familienbezogene KI-Agenten mit Namen und Beschreibung als Systemprompt unter Einstellungen → KI verwalten.
- [ ] Agenten ausdrücklich mit geeigneten Funktionen verbinden; bisher ändern sie das Verhalten der Hausaufgabenhilfe nicht.

## Version 1.4.10 – Vokabeltrainer und KI-Agenten

- [x] KI-Agenten verwalten und für die Auswertung von Vokabelübungen auswählen.
- [x] Vokabeltrainer mit Lektionen, Übungen, Schulbuchscan, Lösungsfoto-Auswertung und Übungsschwerpunkten ergänzen.
- [ ] Vokabeltrainer und lokale KI auf dem Raspberry Pi praktisch prüfen.

## Version 1.4.11 – Lernfortschritt und Familien-Posteingang

- [x] Adaptives Lernniveau und nachträgliche Korrekturen mit Neuberechnung ergänzen.
- [x] Familien-Posteingang mit getrennten Bestätigungen und atomaren Nachrichten zu Übungsabschlüssen, Korrekturen und Belohnungen bereitstellen.
- [ ] Vokabeltrainer und lokale KI auf dem Raspberry Pi praktisch prüfen.

## Version 1.4.12 – Vokabelsammlungen und Dokumentimport

- [x] Vokabelsammlungen mit Fach/Sprache, Klasse, Titel und Anlegezeit ergänzen; Metadaten verschlüsselt speichern.
- [x] Vokabeln aus Foto, eingefügtem Text sowie TXT-, PDF- und DOCX-Dateien vorschlagen und vor dem Speichern zeilenweise prüfen und bearbeiten.
- [x] Quelldateien nur zur Verarbeitung verwenden; Backend- und Frontendtests sowie Produktionsbuild lokal prüfen.
- [ ] Vokabelimport und lokale KI auf dem Raspberry Pi praktisch prüfen.

## Version 1.4.13 – Zeugnisse, Posteingang und Agenten

- [x] Zeugnisse in den Einstellungen pro Kind oder Jugendlichen erfassen; Titel aus der ersten OCR-Textzeile vorschlagen und Ziele weiterhin unter Schule anzeigen.
- [x] Speichern und Abbrechen des Zeugnisformulars an die übergeordnete Aktionsleiste anbinden.
- [x] Familien-Posteingang als eigene Kalenderansicht und Header-Symbole vereinheitlichen.
- [x] Fachbereichsvorlagen für KI-Agenten ergänzen.
- [x] Frontend- und Backendtests sowie Produktionsbuild lokal prüfen.

## Version 1.4.14 – SQL-RAG für Vokabelvorschläge

- [x] Neue Vokabelpaare mit einem lokalen Text-only-Prompt anhand von Sprache, Klassenstufe, Niveau und Sammlungstitel vorschlagen.
- [x] Höchstens drei bestätigte Lernschwerpunkte und sechs passende Wortpaare profil- und sprachbezogen aus SQLite abrufen.
- [x] Vorschläge auf Anzahl und Duplikate prüfen; nur nach manueller Bearbeitung und ausdrücklichem Speichern übernehmen.
- [x] Vollständige Backendtests und gezielte Angular-Tests lokal prüfen.
- [ ] Qualität der textbasierten Vorschläge und Laufzeit auf dem Raspberry Pi praktisch prüfen.

## Version 1.4.15 – Vokabel-Fotoimport als Hintergrundjob

- [x] Fotoauswertung nach Auswahl automatisch starten und eine kleine Bildvorschau bis zur Prüfung anzeigen.
- [x] Foto per kurzer `202 Accepted`-Antwort einreihen; Status und Ergebnis anschließend über kurze Anfragen abrufen.
- [x] Gemeinsame KI-Warteschlange und zwei gleichzeitige Fotojobs begrenzen; Vorschläge nur nach Prüfung ausdrücklich speichern.
- [x] Job-Ergebnisse flüchtig im Arbeitsspeicher halten und nach spätestens zehn Minuten verwerfen.
- [x] Backend-Vokabeltests, gezielte Frontendtests und Produktionsbuild lokal prüfen.
- [ ] Hintergrundjob und Fotoimport mit Cloudflare und lokaler KI auf dem Raspberry Pi praktisch prüfen.

## Version 1.4.16 – Zeugnisimport mit Bildvorschau

- [x] Vor der Erkennung eine Bildvorschau anzeigen und das Auswerten erst nach Bestätigung starten.
- [x] Während der Erkennung einen laufenden Status zeigen; erkannte Angaben zunächst zur Prüfung übernehmen und erst nach ausdrücklichem Speichern sichern.
- [x] Bildvorschau-URLs beim Abbrechen, nach erfolgreicher Erkennung und beim Verlassen der Komponente freigeben.
- [x] Gezielte Frontendtests und Produktionsbuild lokal prüfen.

## Version 1.4.19 – Lange KI-Anfragen entkoppeln

- Die Zeugnis-Erkennung läuft als Hintergrundjob mit `202 Accepted` und
  geschützten Statusabfragen statt die Anfrage während der lokalen KI offen zu halten.
- Zeugnisfotos werden vor dem Upload im Browser auf höchstens 1800 Pixel und
  JPEG-Qualität 0,9 verkleinert.
- Hausaufgaben-SSE sendet alle 15 Sekunden einen Keepalive, falls OCR oder die
  erste Ollama-Ausgabe länger dauert.

## Version 1.4.20 – Zeugniszensuren einzeln prüfen

- Erkannte Zensuren werden zunächst als unverbindliche Vorschläge angezeigt;
  die Eingabefelder bleiben leer und lassen sich nur nach ausdrücklicher
  Übernahme oder manueller Eingabe speichern.
- Das Zeugnisfoto bleibt während der Prüfung sichtbar. Leere Felder und
  Striche werden im Erkennungsprompt ausdrücklich als nicht benotet behandelt;
  Zensuren dürfen nicht aus Nachbarzeilen abgeleitet werden.

## Version 1.4.21 – Zeugnis-Prompt gegen erfundene Zensuren schärfen

- Die KI soll Fächer und Zensuren strikt zeilenweise zuordnen und ausschließlich
  klar sichtbare Zeichen aus dem Zensurenfeld derselben Zeile verwenden.
- Raten, Ergänzen und Übertragen aus Nachbarzeilen oder vermuteten Mustern ist
  ausdrücklich untersagt; bei Unsicherheit soll die KI `null` zurückgeben.
- Die Schema-Beschreibung für Zensuren ist ebenfalls auf Deutsch formuliert.

## Version 1.4.22 – Nicht benotete Fächer sichtbar lassen

- Die Erkennung gibt lesbare Fächer auch dann zur Prüfung zurück, wenn keine
  Zensur erkannt wurde; unbekannte Zensuren bleiben leer statt den ganzen Import
  mit einer Fehlermeldung abzubrechen.
- Das Prüfungsformular kennzeichnet Fächer ohne sicher erkannte Zensur und
  verlangt weiterhin eine manuelle Note oder das Entfernen des Fachs vor dem Speichern.

## Version 1.4.23 – Fester deutscher Zeugnis-Erkennungslehrer

- Zeugnisfotos werden durch einen festen, nicht editierbaren Zeugnis-Agenten ausgewertet.
- Der deutsche Systemprompt gibt eine feste Ausgabe mit Schule, Schuljahr, Halbjahr
  und Fachzeilen vor und verbietet das Erfinden oder Übertragen von Zensuren.
- Das JSON-Schema bleibt unveränderlich; Zensuren werden auf sichtbare deutsche
  Notenformen begrenzt und unbekannte Werte werden zu `null` bereinigt.

## Version 1.4.24 – Fester Zeugnis-Agent in den Einstellungen

- Der Zeugnis-Erkennungslehrer wird in Einstellungen → KI als fester,
  lesbarer Agent angezeigt.
- Sein Name und Systemprompt sind unveränderlich; Bearbeiten, Löschen und
  Speichern sind für diesen Eintrag gesperrt.

## Version 1.4.25 – Bearbeitbarer Zeugnis-Systemprompt und Roh-JSON

- Der feste Zeugnis-Agent bleibt unter Einstellungen → KI sichtbar, sein Name
  ist fest, sein Systemprompt jedoch bearbeitbar.
- Das JSON-Ausgabeschema bleibt unveränderlich; die Zeugnis-Erkennung nutzt
  den aktuell gespeicherten Systemprompt.
- Die unveränderte JSON-Ausgabe der lokalen KI wird nach der Erkennung unter
  dem Zeugnisformular angezeigt, damit Zensurzuordnungen nachvollziehbar sind.

## Version 1.4.26 – OCR-Text vor der Zeugnis-KI

- Die Zeugnis-Erkennung wandelt das Foto zuerst lokal mit Tesseract in Text um.
- Der OCR-Text wird nach der Texterkennung sichtbar ausgegeben. Erst nach
  einer ausdrücklichen Bestätigung startet die lokale KI.
- Bei einem KI-Fehler bleibt der OCR-Text sichtbar; nach einer Prompt-Änderung
  lässt sich die KI erneut starten.
- Die KI erhält nur den OCR-Text und keine Bilddaten; die Roh-JSON-Ausgabe
  bleibt zur Prüfung sichtbar.

## Version 1.4.27 – OCR-Ergebnis vor KI-Start

- Der OCR-Text wird nach der Texterkennung sichtbar ausgegeben; die KI startet
  erst nach einer ausdrücklichen Bestätigung.
- Ein KI-Fehler lässt den OCR-Text sichtbar und ermöglicht einen erneuten
  KI-Start mit dem aktuell gespeicherten Prompt.

## Version 1.4.37 – Moondream für Zeugnisse

- Die Zeugnis-Erkennung läuft direkt über das lokale Moondream-Vision-Modell,
  ohne OCR-Zwischentext.
- Das Modell wird mit `keep_alive=0` nach der Antwort entladen; die
  Standard-KI bleibt für andere Aufgaben erhalten.
- Das Angular-Frontend bietet einen manuellen Zuschnitt mit 800 px Breite,
  JPEG und 85 % Qualität.

## Version 1.4.38 – JSON-Ausgabe bei unvollständiger Zeugnis-Erkennung

- Das Roh-JSON der KI wird auch angezeigt, wenn keine Zensuren, Fächer oder
  Titelangaben erkannt werden.
- Die JSON-Ausgabe ist von der Übernahme erkannter Angaben in die Formularfelder
  entkoppelt.

## Version 1.4.41 – Gültiger Gemma-Modelltag

- Die Zeugnis-Erkennung nutzt wieder das konfigurierte Ollama-Modell
  (`gemma3:4b-it-q4_K_M` als Standard); der Tag ist im Ollama-Modellkatalog
  verfügbar.
- Moondream wird nicht mehr separat aufgerufen oder beim Start heruntergeladen.
- Das Modell bleibt nach einem Zeugnis-Scan zwei Minuten geladen; Bild-Crops
  werden auf 600 px verkleinert, in Graustufen umgewandelt und als JPEG mit
  75 % Qualität übertragen.
- Für Ollama wird `gemma3:4b-it-q4_K_M` mit 896 × 896 Bild-Padding,
  `num_thread=4`, `num_ctx=512`, `num_batch=128`, `num_predict=200`,
  `temperature=0.1` und `repeat_penalty=1.15` verwendet.
- Die KI-Ausgabe enthält nur noch Fach-Zensur-Paare mit sicher erkannter Note;
  die Dauer des Durchlaufs wird neben dem JSON angezeigt.

## Version 1.4.42 – Schnelleres Vision-Modell

- Ollama verwendet fest `granite3.2-vision`; die Erkennung ignoriert ein
  altes `OLLAMA_MODEL`-Override.
- Zeugnisbilder werden proportional auf maximal 600 px verkleinert und ohne
  Quadrat-Padding an das Modell gesendet.
- Der Modell-Initializer und das Backend nutzen dieselbe Modellkonfiguration.

## Version 1.4.36 – Strikte OCR-Notenwerte

- `_recognize_grade_crop` übernimmt nur gültige Noten oder Striche und
  verwirft Kauderwelsch.
- Der Noten-Crop ist auf 16 % der Spaltenbreite begrenzt und nutzt ±3 px
  Y-Puffer; Fachzeilen werden als `Fach: Note` ausgegeben.

## Version 1.4.35 – Strikte Notenprüfung im OCR

- Eine vorhandene Note wird nur in derselben Spalte, rechts vom Fach und auf
  gleicher Y-Höhe akzeptiert.
- Die Fachprüfung protokolliert `has_grade` und `split_x` auf Warning-Level.

## Version 1.4.34 – Rahmenzeichen im Recognizer-Crop

- Rahmenartefakte und Gedankenstriche werden vor der Notenprüfung bereinigt.
- Nicht erkannte, aber nicht-leere Rohtexte werden als Debug-Ausgabe
  zurückgegeben und auf Warning-Level protokolliert.

## Version 1.4.33 – Hintergrunddivision im Recognizer-Crop

- Der Recognizer-Crop verwendet Background-Division mit 31×31-Blur statt
  Otsu-Thresholding.
- Anschließend verstärkt sanftes CLAHE 2.0 mit 4×4-Kacheln den Kontrast,
  ohne die Ziffern im dunkelgrauen Notenkasten auszuwaschen.

## Version 1.4.32 – Dynamische OCR-Spalten

- Die Spaltengrenze wird aus den X-Startpunkten der Fachnamen berechnet.
- Führungspunkte werden vor der Textbreiten-Schätzung entfernt.
- Der Noten-Crop reicht vom geschätzten Fachende bis zur dynamischen
  Spaltengrenze; leere oder punktige Ergebnisse werden als `----` ausgegeben.

## Version 1.4.31 – Korrigierter Noten-Fallback

- Der Erkennungs-Fallback berechnet die Spaltengrenze dynamisch aus den
  Fach-X-Startpunkten und schneidet nur den rechten 16-%-Streifen jeder
  Spalte aus, jeweils mit ±3 px Y-Puffer.
- Die Rückgabe von `det=False, rec=True` wird sowohl als flaches
  `[(text, conf)]` als auch als verschachtelte Liste ausgewertet.
- Der Fallback wird unabhängig von Überschriften-Positionen für gemischte
  Fachzeilen mit 3–30 Zeichen ausgelöst; Ziffern, Doppelpunkt und
  mehrwortige Fußzeilen werden ausgeschlossen.
- Eine vorhandene Note wird nur in derselben Spalte, rechts vom Fach und auf
  gleicher Y-Höhe akzeptiert; die Fachprüfung protokolliert `has_grade`.
- Rahmenzeichen und Gedankenstriche werden vor der Notenprüfung bereinigt;
  nicht erkannte, aber nicht-leere Rohtexte werden sichtbar protokolliert.
- Der Recognizer-Crop nutzt Background-Division mit 31×31-Blur und sanftes
  CLAHE 2.0 mit 4×4-Kacheln, ohne binäres Thresholding. Leere Ergebnisse
  werden nicht blind als `----` ausgegeben.
- Crop-Koordinaten und Recognizer-Ergebnis werden für die Fehlersuche
  protokolliert.

## Version 1.4.30 – Einzelnoten-Fallback in der OCR

- PaddleOCR nutzt höhere Seitenlängen und niedrigere DBNet-Schwellen für
  Einzelziffern und Striche.
- Background-Division und kleine Erosion verstärken dunkle Schrift in
  grauen Notenkästen.
- Fehlt eine Note, wird der letzte Bereich der Spalte (36–50 % bzw. 84–98 %)
  mit `det=False, rec=True` nachgelesen; die Ausgabe trennt linke und rechte
  Spalte strikt nach X.

## Version 1.4.29 – Dokumentenanalyse mit PaddleOCR

- Zeugnisbilder werden auf 1600 px längste Seite normiert, mit LAB/CLAHE,
  Background-Division und kleiner Erosion verbessert und verlustfrei als PNG
  an PaddleOCR übergeben.
- PaddleOCR nutzt `det_limit_side_len=1920` und niedrige DBNet-Schwellen.
  Fehlt neben einem Fach eine Note, wird der Notenkasten per
  Erkennung-ohne-Detektor (`det=False, rec=True`) nachgelesen.
- Textblöcke werden strikt nach Bildmitte in linke und rechte Spalte getrennt;
  jede Spalte wird nach Y sortiert und zeilenweise mit ` | ` ausgegeben.
- Das lokale LLM erhält zeilenreine `Fach | Wert`-Zeilen; Striche und Punkte
  werden nach dem JSON-Parsing sicher zu `null` bereinigt.

## Version 1.4.28 – Optimierte Bildgröße für Tesseract

- Zeugnisbilder werden vor der OCR auf eine längste Seite von 1400–1800 px
  normiert; kleine Bilder werden hochskaliert und große verkleinert.
- Die Übergabe an Tesseract erfolgt als JPEG mit 90 % Qualität.

## Version 1.4.18 – Foto-Uploadstatus und Größenlimit

- Die Vokabelbewertung zeigt Upload, Annahme und Warteschlange als getrennte
  Schritte; ausbleibende Upload- oder Statusantworten enden mit einer Meldung.
- Der Browser prüft das komprimierte Vokabelfoto gegen das Backendlimit von
  2 MiB, bevor es gesendet wird.
- Die API-Dokumentation stellt klar, dass `202` erst nach dem Einlesen des
  vollständigen Fotos zurückkommt.

## Version 1.4.17 – Handschriftbewertung als Hintergrundjob

- [x] Lange Fotoauswertung im Vokabeltraining durch eine kurze `202 Accepted`-Antwort und Statusabfragen ersetzen.
- [x] KI-Status anzeigen, Job-Ergebnisse flüchtig halten und Fotoimport sowie Handschriftbewertung auf zwei gemeinsame Warteschlangenplätze begrenzen.
- [x] Backend- und Frontendtests sowie Produktionsbuild lokal prüfen.

## Version 1.4.9 – Robusteres Pi-Deployment

- [x] Modellbereitstellung erst nach erfolgreichem Kalenderstart beginnen und Docker-Compose-Zeitlimit erhöhen.
- [ ] Deployment, Modell-Download und KI-Antwort auf dem Raspberry Pi erneut prüfen.

## Version 1.4.8 – Ollama-Modellbereitstellung

- [x] Ollama aktualisieren, nachdem der Modellserver das ältere Image beim Pi-Deployment mit HTTP 412 abgelehnt hat.
- [ ] Modell-Download und KI-Antwort auf dem Raspberry Pi erneut prüfen.

## Version 1.4.7 – Ollama-Deployment

- [x] Ollama als internen Compose-Dienst mit persistentem Modell-Volume einrichten; Modell beim Deployment automatisch laden und Fehler melden.
- [ ] Image-Download, Modellbereitstellung und tatsächliche KI-Antwort auf dem Raspberry Pi prüfen.

## Version 1.4.6 – Übungsaufgaben

- [x] Übungsaufgabe durch die lokale KI erstellen und eine fotografierte Lösung anhand der Aufgabe prüfen; bisherige Bildhilfe beibehalten.
- [x] Versandzeitpunkt, Warte- und Verarbeitungsstatus in der Oberfläche anzeigen.
- [x] Übungsaufgaben und einzelne KI-Bewertungen mit Prozentwert, Schwächen, Tipps und Erklärung verschlüsselt speichern; Wiederholen und Löschen ermöglichen.
- [ ] Erkennung handschriftlicher Lösungen und Rückmeldungen der KI auf dem Raspberry Pi praktisch prüfen.

## Version 1.4.5 – Hausaufgabenhilfe

- [x] Eigenen angemeldeten Bereich für Erklären, schrittweises Lösen und Zusammenfassen ergänzen; Fotos im Browser verkleinern und weder Bilder noch Antworten speichern.
- [x] Authentifizierte Multipart-API mit Größen-/Formatprüfung, deutschem PaddleOCR, lokalem Ollama, begrenzter Einzelwarteschlange und SSE ergänzen.
- [x] Fotozugriff auf Erwachsene und das zugehörige Kinderkonto begrenzen; Sitzungsschutz, Anforderungsabbruch und lokale Verarbeitung dokumentieren.
- [x] Backend (186 Tests), Frontend (183 Tests), Screenshot-Tests (12 Tests) und Produktionsbuild lokal prüfen.
- [x] Hausaufgabenhilfe von der Zeugnisverwaltung entkoppeln; Kamera und Bilddateiauswahl separat anbieten und KI-Einstellungen in `ai.env` auslagern.
- [ ] Auf dem Raspberry Pi ARM64-Image, Modell-Cache, Ollama-Bindung/Firewall, Arbeitsspeicher, Antwortlatenz und Reverse-Proxy-Streaming abnehmen.

Die Entwicklung und automatisierten Prüfungen laufen auf Windows/AMD64.
Docker Engine ist hier nicht gestartet; eine reale ARM64-, RAM- oder
Produktivnetzprüfung ist daher noch offen. PaddlePaddle 2.6.2 stellt einen
offiziellen CPython-3.11-Linux-aarch64-CPU-Wheel bereit. Das erste Starten der
PaddleOCR-Modelle benötigt einen Download und speichert diese im persistenten
Backend-Datenvolume. Die Nutzdaten der Anfragen werden nicht an diesen
Downloadserver gesendet.

## Version 1.4.4

- [x] Familienkalender-Verbindungen mit gegenseitig bestätigter Namenssichtbarkeit und getrennten Familien im Mitgliederbaum ergänzen.
- [x] Lesende Kalenderfreigaben je Familienmitglied anfragen, per E-Mail zustellen, erneut versenden und widerrufen; persönliche Sichtbarkeit und Farbe ermöglichen.
- [x] Patchwork-Zugriffe und verspätete Antworten bei Änderungen, Widerrufen, Kontowechseln und ausgeblendeten Kalenderansichten absichern.
- [x] Ein lokales, SMTP-freies Hilfsprogramm für bestätigte Testkonten ergänzen.

Die offene Messung der Datenbanksperren unter realistischer Serverlast bleibt
ausdrücklich ausstehend; die bisher dokumentierten lokalen Proben ersetzen sie
nicht.

Releaseprüfung für Version 1.4.4: 176 Backendtests, 175 Frontendtests und
12 Screenshottests bestanden; der Produktions-Build war erfolgreich.

## Version 1.4.3

- [x] Familienzugehörigkeit in Mitgliedseinstellungen und Mitgliederbaum anzeigen; eingeladene Konten im Baum separat und ohne Bearbeitung führen.
- [x] Persönliche Anfragen für Kalender anderer Familien ergänzen: Kontoinhaber entscheiden selbst, bei Mitgliedern ohne Konto ein Erwachsener der Familie. Freigaben sind lesend und widerrufbar.
- [x] Mitgliederlöschen mit dem einheitlichen, abbrechbaren Toast statt Browserdialog ausführen und verspätete Mitgliederantworten abweisen.
- [x] Bestehende Patchwork-Freigaben beibehalten; eine Einladung verschiebt keine Mitglieder oder Konten zwischen Familien.

Die Releaseprüfung umfasste 163 Backendtests unter Python 3.14, 167
Frontendtests, 12 Browsertests und den Produktions-Build. Bestehende
CSS-Budget- und Python-Abhängigkeitswarnungen bleiben bestehen.

## 1. Notizen absichern und zuverlässig initialisieren

- [x] Zugriff auf Notizen auf das mit dem angemeldeten Konto verknüpfte Familienmitglied beschränken.
- [x] Notiztabellen bei der Initialisierung jeder Familiendatenbank anlegen und vorhandene Notizen erhalten.
- [x] Vertrauliche Notizinhalte aus Server- und Browserprotokollen entfernen und Entschlüsselungsfehler sichtbar machen.
- [x] Einen optionalen Übergang mit neuem und bisherigem Schlüssel implementieren; neue Notizen verwenden den neuen Schlüssel. Alte sowie gemischte Testbackups wurden wiederhergestellt.
- [x] Umverschlüsselung einer separaten SQLite-Kopie mit alten und neuen Testschlüsseln, Fehlerfällen und anschließender Wiederherstellung prüfen; das Original bleibt unverändert.
- [x] Ebenso eine separate JSON-Backupkopie umverschlüsseln und mit isolierten Daten wiederherstellen; alte Backups ohne Notizen und Fehlerfälle berücksichtigen.
- [x] Die Notizschlüssel über GitHub-Actions-Secrets und Docker Compose an den Backend-Container weiterreichen; ohne konfigurierte Secrets bleibt der bisherige Schlüsselpfad aktiv.
- [x] Die lokale `.notes_key`-Datei aus dem Docker-Buildkontext ausschließen.
- [x] Lokale `.db`- und `.sqlite3`-Datenbanken einschließlich SQLite-Sidecars auch in Unterordnern aus dem Backend-Buildkontext ausschließen; dies mit synthetischen Dateien und Docker prüfen.
- [x] Die offengelegte Schlüsseldatei mit Version 1.4.2 aus dem Git-Index entfernen; die lokale Datei bleibt erhalten. Vor dem Aktualisieren anderer Klone deren Schlüssel sichern, da Git dort die bisher verfolgte Datei löschen kann.
- [x] Die bekannte aktive Installation und ihre verfügbaren Sicherungen prüfen: Laut Betreiber ist dies der einzige aktive Kalender; seine zwei Datenbanken und sieben geprüften Backups enthalten keine Notizen. Der aktive Schlüssel unterscheidet sich vom offengelegten Repository-Schlüssel; allein wegen dieses Vorfalls ist daher kein Wechsel des aktiven Schlüssels erforderlich. Sicherungsschlüssel aufbewahren; die Git-Vergangenheit enthält den offengelegten Schlüssel weiterhin.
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
- [x] Weitere nicht über die API laufende asynchrone Vorgänge prüfen; aktive Timer, Animationen, Dateioperationen und Screenshot-Aufnahmen auf Bereinigung und Sitzungsgrenzen prüfen. Fehler der Hintergrund-Updateprüfung werden protokolliert. Die derzeit nicht eingebundene ältere Sidebar-Komponente bleibt außerhalb des aktiven Ablaufs. Ein Abbruch nach Versand kann eine bereits serverseitig ausgeführte Änderung nicht rückgängig machen.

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
- [x] Anzahl und Häufigkeit der Anfragen sowie Datenbanksperren lokal messen und unnötige Zugriffe reduzieren: Eine Freigabeliste liest aktive Mitglieder derselben Quellfamilie nur einmal je Anfrage. Fehler werden nicht zwischengespeichert; Berechtigungsprüfungen und Sperren bleiben bestehen.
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

Zusätzliche lokale HTTP-Lastprobe mit Uvicorn auf `127.0.0.1`, echten
HTTP-Anfragen und einer künstlichen Freigabe mit einem Kalendertermin:
Jeder Client führte 20 Zyklen ohne Pause aus; ein Zyklus umfasst den Abruf
der Freigabeliste und anschließend des freigegebenen Kalenders. Eine echte
Testsitzung wurde verwendet; der reguläre Server-Lebenszyklus und externe
Dienste waren ausgeschaltet. Das 95. Perzentil ist der nächsthöhere
Rangwert.

| Parallele Clients | Zyklen | Median | 95. Perzentil | Maximum |
| --- | ---: | ---: | ---: | ---: |
| 1 | 20 | 10,7 ms | 12,4 ms | 18,1 ms |
| 4 | 80 | 46,3 ms | 161,2 ms | 340,6 ms |
| 8 | 160 | 57,3 ms | 481,9 ms | 1305,4 ms |
| 4 mit 30 Änderungen | 80 | 27,3 ms | 257,3 ms | 807,2 ms |

Die 30 gleichzeitigen Änderungen am künstlichen Familienmitglied benötigten
im Median 4,4 ms, im 95. Perzentil 62,7 ms und maximal 72,7 ms. Alle
Anfragen und Änderungen waren erfolgreich. Dies ist eine Einzelmessung auf
einem Rechner mit wenigen Testdaten und maximaler Abrufrate, keine Messung
der realen Nutzung oder des Produktivservers. Die Spitzen zeigen weiteren
Untersuchungsbedarf, belegen aber für sich allein keine bestimmte Ursache.

Der Betreiber führte zusätzlich eine kurze Probe auf dem Produktivserver mit
dem laufenden Backend-Code und getrennten temporären Datenbanken aus. Zwei
parallele Clients führten jeweils zehn Zyklen mit 200 ms Pause durch; ein
Zyklus rief die Freigabeliste und den geteilten Kalender direkt im Backend
ab. Die 20 Zyklen dauerten im Median 18,1 ms und höchstens 37,6 ms. Die
Probe verwendete ausschließlich künstliche Daten, kein HTTP und keine
produktiven Datenbanksperren. Sie misst daher weder den Netzwerkweg noch
die Auswirkungen auf echte Freigaben oder die noch nicht bereitgestellten
Änderungen.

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
- [x] Backups beim Start nur in temporären Datenbanken prüfen, statt ihre Dateien umzuschreiben; vorhandene `.json.migrating`-Dateien bleiben ebenfalls erhalten. Bei Prüffehlern bleibt das Original verfügbar und ein erneuter Versuch ist möglich.
- [x] Den Umbau alter Wetterstandorte mit einem Savepoint absichern: vorhandene Zwischentabellen und die bisherige ID-Folge bleiben erhalten; bei Fehlern wird nur dieser Schritt zurückgerollt.
- [x] Konstruierte ältere und aktuelle Backups mit unterschiedlichen `user_version`-Werten sowie `application_id` auf wiederholte Initialisierung und Wiederherstellung prüfen.
- [x] Ausgewählte historische Stundenplan-Tabellen nach den Projektständen `e0119c2` und `e590b93` mit Testdaten für Zuordnungen, Kalendertermine und tagesspezifische Zeiten initialisieren und als Backup wiederherstellen.
- [x] Versionierte, wiederholbare Migrationen schrittweise einführen, ohne vorhandene Familiendaten oder Backups zu verändern: Der erste Schritt ergänzt einen Notizindex und protokolliert seinen Stand atomar in der Familiendatenbank.
- [x] Die bisherige Initialisierung und die versionierten Schritte je Kalenderdatenbank in einer Transaktion ausführen; Fehler beim Umbau, bei der versionierten Migration und beim Commit sowie parallele Initialisierungen testen.
- [x] Aktualisierung älterer Datenbanken und Wiederherstellung mit Tests abdecken; vollständige Initialisierer aus vier historischen Commits wurden isoliert ausgeführt und ihre JSON-Backups wiederhergestellt.

Die Kalenderinitialisierung verwendet je Datenbank eine gemeinsame
Transaktion für die bisherigen und die versionierten Schritte. Gleichzeitige
Initialisierungen werden über `BEGIN IMMEDIATE` serialisiert; Schreibzugriffe
können währenddessen warten. Konto- und Familiendatenbanken werden nicht
gemeinsam transaktional initialisiert. Neue Migrationsschritte verwenden eine
eigene Migrationstabelle; sie deuten den in Backups gespeicherten
`user_version` nicht als Schemaversion.
Die frühere automatische Backup-Migration konnte bestehende Backup-Dateien
ersetzen; jetzt werden sie beim Start nur anhand temporärer Datenbanken geprüft.
Die bisherige Prüfung deckt einen konstruierten älteren Schemazustand mit
mehreren Versionswerten, ausgewählte historische Tabellen und Fehler beim
Ersetzen ab, nicht sämtliche historischen Datenbankversionen oder alle
möglichen Ausfälle. Die Initialisierungscodes der Stände `e0119c2`,
`e590b93`, `332d12d` und `a913fb7` setzen weder `user_version` noch
`application_id` als Schema-Version. Der Backupcode übernimmt vorhandene
Werte und setzt sie beim Wiederherstellen wieder; ein Wert ungleich null
ordnet daher nicht zuverlässig ein Schema zu. Daraus lassen sich keine Werte
für alle tatsächlich vorhandenen oder importierten Datenbanken ableiten.

Der erste versionierte Schritt ergänzt den Notizindex und trägt seine Version
in derselben Transaktion ein. Unbekannte oder inkonsistente Migrationsstände
werden vor der bisherigen Initialisierung abgelehnt. Neue Backups enthalten
den Migrationsstand; alte Backups ohne Tabelle werden beim Wiederherstellen
initialisiert, ohne ihre Quelldatei zu verändern. Die älteren Prüfungen und
Umbauten bleiben im bestehenden Initialisierer und sind nicht einzeln
versioniert. Die Proben decken nicht alle historischen Schemata oder
Ausfallzustände ab.

Isolierte Prüfung der vollständigen historischen Initialisierer aus
`e0119c2`, `e590b93`, `332d12d` und `a913fb7`: Jeweils die damalige
`database.py` erzeugte eine temporäre Datenbank; die aktuelle Initialisierung
wurde zweimal ausgeführt und ein JSON-Backup in eine getrennte temporäre
Datenbank wiederhergestellt. Alle vier Fälle bestanden Integritäts- und
Fremdschlüsselprüfungen. Die Profile waren synthetisch; echte historische
Sicherungen wurden nicht verwendet.

Zusätzliche lokale Wiederherstellungsprobe mit sieben heruntergeladenen
Kalender-Backups vom November und Dezember 2026: Jedes Backup wurde über den
Backend-Wiederherstellungsdienst in eine separate temporäre Datenbank
eingespielt. Mit einem künstlichen Konto wurden Profilverknüpfung und
Rücksicherung des künstlichen Ausgangszustands geprüft. Die wiederhergestellten
Datenbanken bestanden Integritäts- und Fremdschlüsselprüfungen; die IDs der
Familienmitglieder und Kalenderblöcke blieben erhalten. Die Originaldateien
blieben unverändert. Es wurden weder echte Kontodaten noch der produktive
Wiederherstellungsweg über die Oberfläche geprüft; die Probe belegt nicht,
dass sämtliche Inhalte oder alle historischen Schemastände abgedeckt sind.

Ein weiterer Vergleich nach Wiederherstellung derselben sieben Backups prüfte
alle ursprünglichen Tabellenzeilen in den jeweils weiterhin vorhandenen
Backup-Spalten. Diese Zeilen stimmten überein; Integritäts- und
Fremdschlüsselprüfungen bestanden erneut. Bei drei älteren Backups entfernt
die bestehende Wetterstandort-Migration jedoch die früheren Spalten `name`,
`weather_service` und `api_key`. Deren Werte wurden nicht als erhalten
gewertet; die Original-Backups blieben unverändert. Die Prüfung umfasst
keine echten Kontoverknüpfungen und keinen Vergleich aller Schemaobjekte.
Dieser bestehende Datenverlust bei der Initialisierung ist bei der Einführung
versionierter Migrationen ausdrücklich zu berücksichtigen.
Der Umbau der Wetterstandorte wurde inzwischen für sich atomar gemacht und
mit Fehlern beim Kopieren, Umbenennen und Wiederherstellen der ID-Folge sowie
innerhalb und außerhalb einer bestehenden Transaktion getestet. Die sieben
lokalen Backups wurden danach erneut isoliert wiederhergestellt und
initialisiert; die gemeinsamen Inhalte, die Standort-ID-Folge und die
Originaldateien wurden geprüft. Die drei alten Spalten werden weiterhin wie
bisher entfernt. Die seitdem eingeführte gemeinsame Transaktion schützt auch
diesen Umbau bei späteren Initialisierungsfehlern.

Die Startprüfung schreibt vorhandene Backups nicht mehr um. Auch ältere
Backups bleiben beim Herunterladen unverändert; die Anpassung erfolgt erst
an der temporären Datenbank bei der Wiederherstellung. Prüffehler werden
weiterhin angezeigt. Bereits früher umgeschriebene Backups werden dadurch
nicht rückwirkend wiederhergestellt. Sieben lokale Backupkopien wurden
zweimal geprüft und anschließend isoliert wiederhergestellt; die Kopien und
Originaldateien blieben unverändert. Die bereits beschriebenen drei alten
Wetterstandort-Spalten werden bei der Wiederherstellung weiterhin entfernt.

Für einen später gegebenenfalls nötigen Schlüsselwechsel müssen alle
betroffenen Familiendatenbanken und Backupstände sowie der eingesetzte
Schlüssel erneut geprüft werden. Der aktive Produktionsschlüssel wurde nicht
geändert. Version 1.4.2 entfernt die Schlüsseldatei aus dem Git-Index.
Der bisher versionierte Schlüssel ist als offengelegt zu behandeln; das Entfernen
aus dem Git-Index allein bereinigt nicht die Git-Vergangenheit. Er ist
nicht automatisch der Schlüssel der Docker-Bereitstellung: Das Backend-Image
kopiert diese Datei nicht; ohne gesetztes `NOTES_ENCRYPTION_KEY` verwendet
der Container `.notes_key` im persistenten `/data`-Volume. Dies wurde für den
bekannten Deployment-Host geprüft.
Vor einer Bereitstellung muss geprüft werden, dass ein gegebenenfalls bereits
gesetztes GitHub-Secret `NOTES_ENCRYPTION_KEY` zum verwendeten Schlüssel passt:
Ein gesetztes Secret hat Vorrang vor der Schlüsseldatei im Volume. Schlüssel
dabei nicht offenlegen.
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

- [x] Backend- und Frontendtests sowie Browserprüfungen und Produktions-Build ausführen.
- [x] Dokumentation und offene Einschränkungen aktualisieren.

Abschlussstand: 160 Backendtests, 157 Frontendtests und 12 Browsertests
bestanden; der Produktions-Build war erfolgreich. Bestehende CSS-Budget- und
Python-Abhängigkeitswarnungen bleiben bestehen. Die Compose-Konfiguration ist
gültig. Backend- und Frontend-Images wurden auf Linux x86-64 gebaut und
isoliert gestartet beziehungsweise geprüft. Im Python-3.11-Testcontainer
bestanden alle 160 Backendtests. Nach der Aktualisierung von `cross-spawn` auf
7.1.2 meldet `npm audit` keine kritischen, aber zehn mittelschwere Einträge in
Entwicklungsabhängigkeiten; `npm audit --omit=dev` meldet keine Treffer. Die
verbleibenden Meldungen betreffen Abhängigkeitsketten mit `glob` und
`minimatch`; die von npm vorgeschlagene Rückstufung der Angular-CLI auf eine
ältere Hauptversion wurde nicht durchgeführt. Der Frontend-Docker-Build,
157 Frontendtests und 12 Browsertests bestanden nach der Aktualisierung.
Die bestehenden CSS-Budgetwarnungen bleiben bestehen. Eine Messung unter
realer Serverlast wurde nicht durchgeführt.
Vor der Bereitstellung ist der oben beschriebene Umgang mit vorhandenen
Notizschlüsseln zu beachten.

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

Frühere Zwischenprüfung: 104 Backendtests, 156 Frontendtests und 12
Browsertests bestanden; der Produktions-Build war erfolgreich. Bestehende
CSS-Budget- und Python-Abhängigkeitswarnungen bleiben bestehen. Die
damalige Abschlussprüfung blieb wegen noch offener Voraussetzungen ausstehend.

Nach dem Schlüsselübergang: 106 Backendtests bestanden. Die neue
Konfiguration wurde ausschließlich mit isolierten Testdaten geprüft; der
produktive Schlüssel wurde dabei nicht geändert.

Nach dem Kopienwerkzeug: 115 Backendtests bestanden, darunter Tests für
gemischte Schlüssel, fehlerhafte Notizen, vorhandene Zieldateien und die
Wiederherstellung einer umverschlüsselten Testkopie. Produktivdaten und
vorhandene Backups wurden nicht verändert.

Nach der Erweiterung für JSON-Backups: 123 Backendtests bestanden. Die
Wiederherstellung wurde mit einer umverschlüsselten Testkopie geprüft;
Originale und produktive Schlüssel bleiben unverändert.

Nach der Absicherung der Backupmigration: 129 Backendtests bestanden. Die
Tests verwendeten konstruierte Datenbankstände; die späteren Prüfungen und
der erste versionierte Migrationsschritt sind oben beschrieben.

Nach den zusätzlichen historischen Stundenplantests: 131 Backendtests
bestanden. Die nachgebauten Tabellenausschnitte ersetzen keine Prüfung
vollständiger historischer Produktivdatenbanken oder Backups.

Releaseprüfung für Version 1.4.1: 131 Backendtests, 156 Frontendtests und
12 Browsertests bestanden. Der Produktions-Build mit Version 1.4.1 war
erfolgreich; bestehende CSS-Budget- und Python-Abhängigkeitswarnungen bleiben.
Zu diesem Zeitpunkt waren weitere Verbesserungen noch offen.

Zwischenprüfung der Schlüsselübergabe: 25 Notiz- und Umverschlüsselungstests
bestanden; `docker-compose config` war erfolgreich. Für einen späteren
Schlüsselwechsel gelten weiterhin die oben beschriebenen Voraussetzungen.

Zwischenprüfung asynchroner Abläufe: 4 gezielte Update-Prompt-Tests bestanden.
Fehler bei der Hintergrundsuche nach App-Updates werden nun in der Konsole
sichtbar protokolliert.

Abschlussprüfungen nach weiterer Fortsetzung am 1. Dezember 2026: 131
Backendtests, 157 Frontendtests und 12 Browsertests bestanden; der
Produktions-Build war erfolgreich. Bestehende CSS-Budget- und Python-
Abhängigkeitswarnungen blieben bestehen. Seitdem wurden die oben beschriebenen
historischen Initialisierer und lokalen Backupkopien zusätzlich geprüft; eine
Messung unter realer Serverlast steht weiterhin aus.

Nach der Absicherung der Wetterstandort-Migration bestanden 142 Backendtests.
Bestehende Python-Abhängigkeitswarnungen bleiben offen.

Nach der Änderung der Backup-Startprüfung bestanden 144 Backendtests.

Nach der transaktionalen Kalenderinitialisierung bestanden 160 Backendtests.
Fehler bei der bisherigen Migration, bei der versionierten Migration und beim
Commit ließen die isolierte Ausgangsdatenbank unverändert; ein anschließender
erneuter Versuch gelang. Zwei parallele Initialisierungen derselben alten
Datenbank bestanden. Die vier historischen Initialisierer wurden mit
synthetischen Daten erneut geprüft und ihre Backups isoliert wiederhergestellt.
