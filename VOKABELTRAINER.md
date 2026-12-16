# Handschriftlicher Vokabeltrainer – Architekturentwurf

**Status:** Im Vokabeltrainer können Erwachsene für ein Kind Vokabelsammlungen
mit Fach/Sprache, Klasse, Titel und Anlegezeit erstellen. Wortpaare lassen sich
manuell, aus einem Foto, eingefügtem Text sowie TXT-, PDF- oder DOCX-Dateien
importieren; vor dem Speichern kann jede erkannte Zeile geprüft und bearbeitet
werden. Gespeicherte Wortpaare bleiben einzeln bearbeitbar. Kinder und
Jugendliche sehen die Daten ihres eigenen Profils. Klassen, Sammlungsnamen und
Wortpaare werden verschlüsselt gespeichert; entfernte Wortpaare bleiben
verschlüsselt im Verlauf. Fünf fällige Wörter können auf Papier geübt und
anschließend selbst bewertet werden; der Kastenstand wird beim Abschluss
aktualisiert. Erwachsene können eine Vokabelseite lokal per Ollama auslesen
und Wortpaare nach Kontrolle übernehmen. Lösungsfotos können optional mit
dem gewählten Lehrer ausgewertet werden. Das Ergebnis ist ein Vorschlag,
den das Kind vor dem Abschluss ändern kann. Bei erfolgreicher Auswertung
bleibt das Foto verschlüsselt bis zu 24 Stunden ab Upload auf dem Server und
ist für Erwachsene aus dem Übungsverlauf abrufbar. Bestätigte Fehlerthemen
steuern Übungsschwerpunkte und die Auswahl fälliger Wörter. Ein Lernniveau
wird je Familienmitglied, Sprache und Lehrer berechnet und als Hinweis für
KI-Erklärungen verwendet. Abgeschlossene Antworten können nachträglich als
richtig korrigiert werden. Ein Eltern-Posteingang zeigt Abschlüsse, Korrekturen
und eingelöste Belohnungen. Ein Praxistest auf dem
Raspberry Pi steht aus.
Die Zahlen für Schwellen, Zeitabstände und Grenzen sind konkrete Startwerte
für die Abnahme; noch nicht umgesetzte Regeln können angepasst werden.

### Aktuelle Übung ausprobieren

1. Unter **Einstellungen → KI** kann ein Lehrer angelegt und im
   **Vokabeltrainer** für das Familienmitglied und die Sprache ausgewählt
   werden. Seine Beschreibung beeinflusst den KI-Vorschlag, aber noch nicht
   die Auswahl oder Erstellung der Fragen. Für eine Übung wird der Lehrer
   beim Start festgehalten; spätere Änderungen gelten für neue Übungen.
   Wiederholungen behalten den Lehrer der ursprünglichen Vorlage.
   Vor dem Import werden Fach/Sprache, Klasse und Titel festgelegt. Die
   Sammlung erhält beim Speichern automatisch eine Anlegezeit.
2. Im **Vokabeltrainer** ein Familienmitglied auswählen und eine Sammlung
   mit Fach/Sprache, Klasse und Titel anlegen. Wortpaare lassen sich manuell
   eingeben oder über Foto, eingefügten Text, TXT, PDF und DOCX vorschlagen.
   Nach der Fotoauswahl startet die Erkennung automatisch; ein kleines
   Vorschaubild bleibt währenddessen und bei der Prüfung sichtbar. Prüfe und
   bearbeite jede Zeile und speichere die Sammlung ausdrücklich. Quelldateien
   werden nicht dauerhaft gespeichert.
3. **Neue Übung starten** wählen und die fünf Übersetzungen nummeriert auf
   Papier schreiben.
4. Entweder **Lösungen anzeigen** und selbst bewerten oder ein Foto aufnehmen
   beziehungsweise auswählen, die Vorschau prüfen und **Mit KI auswerten**
   wählen. Erst dann wird es hochgeladen. Die Auswertung kann dauern. Bei
   einer fehlgeschlagenen Auswertung bleibt die Selbstbewertung möglich und
   das Foto wird nicht dauerhaft übernommen.
5. Alle fünf Antworten und gegebenenfalls den KI-Vorschlag kontrollieren.
   Bei **Fast richtig** oder **Falsch** können bis zu zwei passende Themen
   ausgewählt werden. KI-Vorschläge dafür lassen sich ändern oder entfernen.
   Ohne gewähltes Thema entsteht kein neuer Schwerpunkt. Bewertungen bei
   Bedarf ändern und **Übung abschließen** wählen. Eine
   offene Übung kann fortgesetzt oder abgebrochen werden. Im Verlauf lässt
   sich eine abgeschlossene Übung frühestens am nächsten Berliner Kalendertag
   wiederholen; falls nötig **Verlauf aktualisieren** wählen. Erwachsene
   können den Versuch öffnen und das Lösungsfoto ansehen, solange es
   verfügbar ist.
6. Das angezeigte Lernniveau gilt für den aktuell ausgewählten Lehrer und
   ist keine Note. Es kann sich ändern, wenn in jeder der letzten drei
   Übungen mindestens eine Antwort bewertet wurde. Die
   KI erhält es als Hinweis für verständliche Erklärungen; die Auswahl und
   Schwierigkeit der Wörter werden dadurch noch nicht automatisch angepasst.
7. Im Übungsverlauf kann eine abgeschlossene Antwort über **Als richtig
   korrigieren** nach Bestätigung richtiggestellt werden. Die frühere
   Bewertung bleibt erkennbar. Diese Korrektur beweist nicht, was auf dem
   Papier stand; Erwachsene erhalten dazu eine Nachricht.

## 1. Ziel und vorhandene Bausteine

Der Trainer wird ein eigener Bereich der bestehenden Familienkalender-PWA,
keine separate Anwendung. Ein Kind übt fünf Vokabeln, schreibt die Antworten
auf Papier und fotografiert sie oder wählt eine vorhandene Bilddatei aus.
Die lokale KI unterstützt bei der Auswertung; sie ersetzt keine Lehrkraft.

Bereits im Projekt vorhanden:

- Angular mit Service Worker, FastAPI und familienbezogenen SQLite-Datenbanken.
- Anmeldekonten, Rollen und Zugriff auf Kinderprofile; die bestehende
  Hausaufgabenhilfe verschlüsselt gespeicherte Übungsdaten.
- Ollama im internen Docker-Netz mit `gemma3:4b-it-q4_K_M` als Standardmodell.
  Die Hausaufgabenhilfe nutzt PaddleOCR und sendet **Text** an Ollama;
  Buchscan und Lösungsauswertung verwenden das Bildmodell direkt.
- Die Agentenverwaltung speichert Name
  und Systemprompt je Familie. Der Trainer verwendet die Lehrerauswahl
  bei der Lösungsauswertung.

## 2. Wichtige Entscheidungen vor der Freigabe

1. **Konten und Elternzugang:** Empfohlen: bestehende Anmeldung und
   Rollenrechte beibehalten; Erwachsene verwalten Einstellungen, Kinder
   lernen mit ihrem verknüpften Profil. Eine Profilwahl darf keine
   Anmeldung oder Berechtigungsprüfung umgehen. Eine zusätzliche Eltern-PIN
   ist nur eine Komfort-Sperre und ersetzt keine sichere Anmeldung.
2. **Nachrichten:** Statt Web-Push wird ein lokaler Eltern-Posteingang auf
   dem Pi gespeichert. Beim Öffnen der App werden alle offenen Nachrichten
   abgerufen und können einzeln bestätigt werden. Solange die App geöffnet
   ist, fragt sie regelmäßig nach neuen Nachrichten. Es ist kein externer
   Push-Dienst nötig; bei geschlossener App erscheint keine Sofortmeldung.
3. **Foto für 24 Stunden:** Lösungsfotos werden ab Upload bis zu 24 Stunden
   verschlüsselt auf dem Pi gespeichert, damit Erwachsene sie auch später
   ansehen können. Die Nachricht bleibt darüber hinaus erhalten. Buchseiten
   für den Import werden weiterhin nicht dauerhaft gespeichert.
4. **Bewertung von Handschrift und Täuschung:** Ein einzelnes Foto kann
   fremde Handschrift oder Spickzettel nicht zuverlässig nachweisen. Nur
   freiwillige, unsichere Hinweise wie „Bild möglicherweise gedruckt“
   anzeigen; kein Betrugsvorwurf, keine automatische Sanktion und keine
   Bewertung der Person. Schriftsterne sind eine unverbindliche Einschätzung,
   keine Note; bei Unsicherheit bleiben sie aus.
5. **Fälligkeit und Fokus:** Vorgeschlagen wird eine feste, konfigurierbare
   Familienzeitzone, zunächst `Europe/Berlin`. Die 7–14 Tage von Ebene 3
   werden zunächst fest auf **7 Kalendertage** gesetzt. Die Fokusregel gilt
   nur, wenn passende, fällige Wörter vorhanden sind; sie umgeht keine Sperre.
6. **Korrekturen:** Manuelle Änderungen bleiben im Verlauf erkennbar. Sie
   dürfen keine ungeprüfte Behauptung der KI über Lesbarkeit oder Täuschung
   nachträglich als Tatsache ausgeben.

## 3. Schritt-für-Schritt-Ablauf aus Familiensicht

1. Ein Erwachsener meldet sich an, richtet unter **Einstellungen → KI** eine
   Lehrer-Persönlichkeit ein und wählt sie für eine Sprache und ein
   Kinderprofil aus. Der Systemprompt beschreibt Ton und Didaktik; feste
   Sicherheitsregeln und das Ausgabeformat kann er nicht überschreiben.
2. Der Erwachsene erstellt eine Lektion oder fotografiert eine
   Schulbuchseite beziehungsweise wählt eine Bilddatei. Die KI schlägt
   Wortpaare vor. Erst nach manueller Kontrolle und Bestätigung werden sie
   in Ebene 1 übernommen.
3. Das angemeldete Kind öffnet den Trainer. Es sieht fällige Wörter, einen
   möglichen Schwerpunkt und wählt **Übung starten**. Es beantwortet fünf
   nummerierte Fragen auf Papier.
4. Das Kind fotografiert das Blatt oder wählt eine JPEG-/PNG-Datei. Der
   Browser zeigt eine Vorschau mit Helligkeits- und Ausrichtungshinweisen und
   verkleinert das Bild vor dem Upload proportional auf höchstens
   896 × 896 Pixel und höchstens 2 MiB. Während des Uploads wird dieser
   Schritt angezeigt; nach Annahme des Fotos zeigt die App Warteschlange und
   Verarbeitung sichtbar an.
5. Die KI schlägt für jede Antwort eine Bewertung und einen Kommentar vor.
   Unleserliche Antworten sind **nicht beurteilbar**, nicht automatisch
   falsch. Das Kind kann die KI-Einschätzung pro Wort auf „Richtig“ ändern.
6. Nach Bestätigung speichert der Server die Runde, aktualisiert
   Fälligkeiten und bestätigte Übungsschwerpunkte und zeigt gegebenenfalls
   Erklärungen und Eselsbrücken. Bei erfolgreicher KI-Auswertung wird
   das Lösungsfoto getrennt gespeichert und ist höchstens bis 24 Stunden
   nach dem Upload verfügbar.
   Frühestens am nächsten Kalendertag kann dieselbe gespeicherte Runde
   wiederholt werden.
7. Beim Öffnen der App sieht ein angemeldeter Erwachsener die offenen
   Nachrichten im Eltern-Posteingang. Testabschluss, manuelle Korrektur und
   eingelöste Belohnung erzeugen jeweils eine Nachricht. Sie kann angesehen
   und ausdrücklich bestätigt werden; ein vorübergehendes Foto ist nur
   nach Anmeldung, mit Berechtigung und vor seinem Ablauf erreichbar.

## 4. Wiederholungs- und Lernregeln

### Vokabelkasten

Aktueller Zwischenstand: Erwachsene sowie das zugehörige Kinder- oder
Jugendkonto können fünf fällige, unterschiedliche Wortpaare auf Papier
üben, Lösungen aufdecken und alle Antworten selbst bewerten. Eine offene
Übung pro Profil und Sprache kann fortgesetzt oder abgebrochen werden.
Eine abgeschlossene Antwort kann nachträglich auf **Richtig** gesetzt werden;
die ursprüngliche Bewertung wird angezeigt. Wird ein Wort seit Erstellung der Vorlage bearbeitet oder
entfernt, bleibt sein Lernstand bei diesem Versuch unverändert; dies wird
angezeigt. Die optionale KI-Auswertung skaliert das Foto im Browser auf
maximal 896 × 896 Pixel. Nach erfolgreicher Auswertung wird das Foto
verschlüsselt und zeitlich begrenzt gespeichert.

Jede Vokabel hat pro Kinderprofil eine Ebene und ein Fälligkeitsdatum.
Neu bestätigte Wörter beginnen in Ebene 1 und sind sofort fällig.
Nach **Abschluss** der Runde gilt:

| Ergebnis | Neue Ebene | Nächstes Fälligkeitsdatum |
| --- | --- | --- |
| korrekt | bisherige Ebene + 1, höchstens 3 | Ebene 2: +3 Tage; Ebene 3: +7 Tage |
| fast | unverändert | Ebene 1: +1, Ebene 2: +3, Ebene 3: +7 Tage |
| falsch | Ebene 1 | +1 Tag |
| nicht beurteilbar | unverändert | unverändert; erneute Prüfung anbieten |

Zeiten und nächste Kalendertage werden serverseitig anhand der Familienzeit
bestimmt, nicht anhand der Geräteuhr. `fast` bezeichnet kleine Fehler und
ist eine KI-Einschätzung, keine objektiv sichere Klassifikation.

Eine Runde enthält **genau fünf unterschiedliche** Wörter derselben Sprache.
Vorrang haben fällige Wörter; das Auswahlverfahren nimmt zuerst bis zu zwei
fällige Wörter der aktiven Baustelle, dann weitere fällige Wörter, jeweils
älteste Fälligkeit zuerst und bei Gleichstand nach ID. Die Auswahl wird
festgehalten. Gibt es weniger als fünf, darf die KI geeignete neue Wortpaare
vorschlagen; diese sind vor Aufnahme und Verwendung zu bestätigen.
Alternativ kann die Familie Wörter importieren und später starten. Keine
Wörter erfinden, ohne sie als Vorschlag kenntlich zu machen.

Eine gespeicherte 5er-Vorlage kann wiederholt werden, sobald das
Kalenderdatum in der Familienzeitzone nach dem Datum ihres **letzten
abgeschlossenen Versuchs** liegt. Der Server prüft dies atomar; mehrere
gleichzeitige Starts dürfen die Sperre nicht umgehen. Die Begrenzung gilt
auch nach fehlgeschlagenen oder abgebrochenen Uploads nur für abgeschlossene
Versuche. Wiederholungen verwenden die gespeicherten Wort- und
Fragenschnappschüsse, auch wenn Wörter später bearbeitet wurden.

### Schwächen und Niveau

Startvorschlag: Kategorien `akzente`, `doppelkonsonanten`, `artikel`,
`endungen`, `rechtschreibung`, `wortbedeutung`, `sonstiges`. Pro bewertetem
Wort werden höchstens zwei Kategorien erfasst. Für `falsch` steigt jede
zugeordnete Kategorie um 2, für `fast` um 1, begrenzt auf 0–10. Ein
`korrekt` bewertetes Wort senkt jede ihm **bereits vor der Runde**
zugeordnete Kategorie um 1, mindestens auf 0. `nicht_beurteilbar` verändert
nichts. Ab 4 ist eine Kategorie aktiv, bei 0 behoben. Bei mehreren aktiven
Baustellen zählt der höchste Score, bei Gleichstand die zuletzt erhöhte,
danach der Kategoriename. Die zwei Fokusplätze sind eine Obergrenze; fehlen
fällige passende Wörter, werden normale fällige Wörter verwendet.

Umgesetzt: Beim Abschluss zählen nur Themen, die bei **Fast richtig** oder
**Falsch** ausgewählt wurden. Ohne Thema erhöht sich kein Score. Die KI kann
Themen vorschlagen, aber sie können vor dem Abschluss geändert oder entfernt
werden. Ein aktiver Schwerpunkt bleibt aktiv, bis sein Score bei 0 liegt;
dann zeigt der Trainer **Geschafft!**. Richtige Antworten senken nur Scores,
die vor dieser Runde dem unveränderten Wort zugeordnet waren. Bearbeitete
oder entfernte Wörter aus älteren Vorlagen verändern keine Scores; nach
einer Wortänderung wird die frühere Themenzuordnung für die neue Wortversion
nicht automatisch übernommen. Frühere Übungen werden nicht nachträglich
ausgewertet, da für sie noch keine Themen bestätigt wurden.

Das Niveau gilt pro Profil, Sprache und Lehrer, beginnt bei 5 und bleibt
zwischen 1 und 10. Nach jeder abgeschlossenen Runde wird aus den **letzten
drei** abgeschlossenen Runden dieses Schlüssels die Trefferquote berechnet:
`korrekt = 1`, `fast = 0,5`, `falsch = 0`; nicht beurteilbare Antworten
entfallen aus Zähler und Nenner. Erst ab drei Runden mit jeweils mindestens
einer beurteilbaren Antwort wird angepasst: ab 90 % +1, unter 50 % −1,
sonst unverändert; höchstens eine Stufe je Abschluss. Die KI-Auswertung
nutzt das Niveau nur als Hinweis für verständliche
Erklärungen. Es beeinflusst weder die Punkte noch die Wortauswahl. Der
Berechnung liegen bestätigte Bewertungen zugrunde; vollständig nicht
beurteilbare Runden verhindern eine Anpassung, solange sie zu den letzten
drei zählen. Ältere Vorlagen ohne eindeutig gespeicherte Lehrerkennung,
einschließlich ihrer Wiederholungen, bleiben beim Niveau unberücksichtigt.
Nach dem Löschen eines Lehrers gilt für neue Übungen der Standard-Lehrer;
Wiederholungen neuerer Vorlagen zählen weiterhin zum ursprünglichen Lehrer.

Bei einer manuellen Korrektur werden ursprüngliches und neues
Ergebnis sowie Zeitpunkt und Konto protokolliert. Kasten,
Scores und Niveau werden in derselben Transaktion durch deterministisches
erneutes Anwenden der gespeicherten Ereignisse in Abschlussreihenfolge
aktualisiert. Eine solche Korrektur verschiebt nicht das ursprüngliche
Abschlussdatum oder die Wiederholungssperre. Parallelzugriffe benötigen
Versionsprüfung; Konflikte werden gemeldet statt Daten zu überschreiben.
Jede Antwort kann einmal auf **Richtig** korrigiert werden; andere
nachträgliche Bewertungsänderungen sind nicht vorgesehen. Bei der
Neuberechnung wird der gesamte Verlauf des Familienmitglieds für diese
Sprache ausgewertet. Das kann bei vielen Übungen länger dauern. Eine
nachträgliche Elternnachricht wird derzeit noch nicht erstellt.

## 5. SQLite-Datenmodell

Die folgenden Tabellen beschreiben den angestrebten Gesamtzustand; bisher
existieren `ai_agents`, `vocab_lessons`, `vocab_words`,
`vocab_word_events`, `vocab_settings`, `vocab_tests`, `vocab_attempts` und
`vocab_commands`, `vocab_photo_keys`, `vocab_ai_reviews`,
`vocab_weaknesses`, `vocab_word_weaknesses`, `vocab_weakness_events`,
`vocab_levels`, `vocab_level_events` und `vocab_corrections`.
Für den aktuellen Übungsstand liegen die fünf
Wörter und die Bewertungen verschlüsselt in Vorlage und Versuch; separate
Positionstabellen sind noch geplant. Die Trainertabellen liegen in der **jeweiligen
Familiendatenbank**; das Fotoregister liegt getrennt davon. IDs sind
`INTEGER PRIMARY KEY`; Zeitstempel sind UTC-ISO-8601-Texte, Kalendertage
`YYYY-MM-DD`. Fremdschlüssel, Indizes und Einschränkungen werden über eine
neue versionierte Migration angelegt. Profilzugriff wird zusätzlich bei
jeder Anfrage geprüft. Texte zu individuellen Lernleistungen und
handschriftliche Erkennung werden wie Hausaufgabendaten verschlüsselt;
Such-/Fälligkeitsmetadaten sowie Themen, Score-Stände, Wortzuordnungen,
Niveaustände und deren Änderungsereignisse einschließlich Lehrerkennung
und die Zuordnung einer Korrektur zu Versuch und Position
liegen unverschlüsselt in der Familiendatenbank und den Kalenderbackups. Der
Notizschlüssel und seine Sicherung sind dafür Voraussetzung.

Der derzeitige Stand von `vocab_tests` enthält Profil, Sprache, verschlüsselte
Vorlage, Erstellungszeit und letztes Abschlussdatum. `vocab_attempts` enthält
Profil, Sprache, Zustand, Version, Start- und Abschlusszeit, Abschlussdatum
und verschlüsselte Selbstbewertungen. `vocab_commands` enthält die
Abschlusskennung und die verschlüsselte Anfrage für sichere Wiederholungen.

| Tabelle | Felder und Zweck |
| --- | --- |
| `ai_agents` | Bestehende Tabelle `id`, `name`, `system_prompt`; keine zweite Lehrertabelle. |
| `vocab_family_settings` | Eine Zeile je Familie mit `timezone`; zunächst `Europe/Berlin`. Eine spätere Änderung gilt ab Umstellung, abgeschlossene Versuche behalten ihr gespeichertes Kalenderdatum. |
| `vocab_settings` | `profile_id`, `language`, `agent_id`; eindeutig je Profil und Sprache. `agent_id` darf leer sein; dann wird ein eingebauter Standard-Lehrer verwendet. |
| `vocab_levels` | `profile_id`, `language`, `teacher_key`, `level`; eindeutig je Profil/Sprache/Lehrer, mit Standardwert 5. |
| `vocab_lessons` | `id`, `profile_id`, `language`, `encrypted_title`, `created_at`; Sammlung. Der verschlüsselte Inhalt von `encrypted_title` enthält Titel und Klasse; ältere Sammlungen ohne Klasse werden als nicht zugeordnet angezeigt. |
| `vocab_words` | `id`, `lesson_id`, `profile_id`, `language`, `encrypted_content`, `box_level`, `due_date`, `archived_at`; verschlüsselter Inhalt: Ausgangswort, Übersetzung, optionaler Beispielsatz und Wortkategorien. |
| `vocab_word_events` | `id`, `word_id`, `profile_id`, `type`, `encrypted_snapshot`, `created_at`; bestätigte Anlage und spätere Änderungen als Versionen für die Neuberechnung. |
| `vocab_tests` | `id`, `profile_id`, `language`, `encrypted_snapshot`, `created_at`, `last_completed_date`; verschlüsselte Vorlage mit Wörtern, Lehrer und optionalem Schwerpunkt. |
| `vocab_attempts` | `id`, `test_id`, `profile_id`, `state`, `started_at`, `completed_at` nullable, `completed_date` nullable, `encrypted_feedback` nullable, `version`; Zustände `draft`, `evaluating`, `review`, `completed`, `cancelled`. |
| `vocab_attempt_items` | `id`, `attempt_id`, `word_id` nullable, `position` 1–5, `original_status`, `current_status`, `encrypted_details`; eindeutige Position je Versuch. Schnappschuss in der Vorlage bleibt auch beim Archivieren erhalten. |
| `vocab_corrections` | `id`, `profile_id`, `attempt_id`, `position`, `command_id`, `encrypted_details`; ursprünglicher Status, Themen, Zeitpunkt und Konto liegen verschlüsselt vor. |
| `vocab_weaknesses` | `profile_id`, `language`, `category`, `score`, `active`, `resolved`, `last_increased_event_id`; aktueller Stand je Profil/Sprache/Thema. |
| `vocab_word_weaknesses` | Bestätigte Themen je Wort und Wortversion; nur die aktuelle Wortversion wird beim Schwerpunkt berücksichtigt. |
| `vocab_weakness_events` | Reihenfolge und tatsächliche Scoreänderungen je Versuch, Wort und Thema. |
| `vocab_level_events` | `id`, `attempt_id`, `profile_id`, `language`, `teacher_key`, `old_level`, `new_level`; Reihenfolge aller für das Niveau berücksichtigten Abschlüsse. |
| `vocab_commands` | `profile_id`, `command_id`, `encrypted_request`, `attempt_id`; eindeutige Kennung für idempotente Abschlüsse. Korrekturkennungen stehen separat in `vocab_corrections`. |
| `vocab_photo_keys`, `vocab_ai_reviews` | Verknüpfung eines Versuchs mit einer zufälligen Fotokennung und verschlüsselter KI-Vorschlag. Die tatsächlich gewählten Bewertungen bleiben getrennt im Versuch gespeichert. |
| Fotoregister | Separate SQLite-Datenbank im Fotoverzeichnis mit Foto-, Quoten- und Ablaufmetadaten sowie gehashten Einmal-Tokens; keine Bilddaten. Ein aktives Lösungsfoto je Versuch. |
| `family_messages` | `id`, `type`, `profile_id`, `source_id`, `encrypted_content`, `created_at`; dauerhafte Familiennachricht zu Testabschluss, Korrektur oder Belohnung, ohne Foto. Eindeutigkeit je Ereignis über `(type, source_id)`. |
| `family_message_acknowledgements` | `message_id`, `account_id`, `acknowledged_at`; eindeutiger Schlüssel `(message_id, account_id)` für die unabhängige Bestätigung jedes Erwachsenen. |
| `reward_claims` | Eindeutige `command_id`, Konto, Familienmitglied und Belohnung zur idempotenten Einlösung. |

`teacher_key` ist eine unveränderliche Kennung einschließlich
Standard-Lehrer; für vergangene Versuche werden Lehrername und tatsächlicher
Systemprompt als verschlüsselter Schnappschuss festgehalten. Beim Löschen
eines Agenten wechseln aktuelle Einstellungen auf den Standard; der Verlauf
bleibt lesbar. Änderungen an Vokabeln überschreiben keine alten Tests.
Gelöschte Profile entfernen ihre Trainer-Daten und zugehörigen Nachrichten
nach den bestehenden Konten-/Profilregeln. Das Kalenderbackup enthält
verschlüsselte Lerndaten und Fotometadaten, aber keine Fotodateien oder
Tokens; Schlüssel separat sichern. Nach einer Wiederherstellung werden
Fotometadaten als nicht verfügbar markiert, statt veraltete Dateibezüge zu
verwenden. Agentenbeschreibungen selbst sind aktuell unverschlüsselt.

Verschlüsselte Bewertungen, Vorlagen und Korrekturen bilden die
Ereignisgrundlage. Bei einer Korrektur werden Themenzuordnungen und
Niveaustände für die Sprache anhand der Abschlussreihenfolge neu aufgebaut;
der Kastenstand des betroffenen Wortes wird aus seinen gültigen Bewertungen
neu berechnet. Frühere Versuche ohne bestätigte Themen oder Lehrerkennung
erhalten dadurch keine nachträgliche Klassifizierung. Verlaufslöschung ist
nicht implementiert und müsste diese Projektionen ebenfalls neu bilden.
Indizes mindestens auf `(profile_id, language, due_date)`,
`(test_id, completed_date)`, `(profile_id, language, completed_at)` und
`(attempt_id, position)`. Je Vorlage darf gleichzeitig nur ein nicht
abgeschlossener Versuch bestehen; neue Starts und Abschlüsse laufen unter
`BEGIN IMMEDIATE` mit einem eindeutigen aktiven Versuch.

## 6. API-Entwurf

Die folgende Liste beschreibt die API. Implementiert sind Lehrerwahl,
Vokabelsammlungen mit Klasse/Titel/Zeit, Wortverwaltung, Foto- und
Dokumentimport sowie die manuelle Fünferübung mit Verlauf. Die Pfade
beginnen mit `/api/vocabulary`. Die vorhandene Sitzungs-,
Familien- und CSRF-Prüfung gilt; `profile_id` wird bei jedem Zugriff gegen
das Konto geprüft. Erwachsene dürfen ihre Familienprofile verwalten;
Kinder/Jugendliche nur ihr zugeordnetes Profil und ihre erlaubten Aktionen.
Gäste erhalten keinen Zugriff. Fehlende oder fremde Objekte liefern 404,
fehlende Berechtigung 403, ungültige Daten 422, Konflikte/Sperren 409,
Auslastung 503 mit verständlichem Wiederholungshinweis.

| Methode und Pfad | Zweck / Eingabe |
| --- | --- |
| `GET/PUT /profiles/{profile_id}/settings/{language}` | Lehrer lesen bzw. durch Erwachsene ändern. |
| `GET/PUT /settings` | Familienzeitzone lesen bzw. durch Erwachsene ändern. |
| `GET/POST /profiles/{profile_id}/lessons` | Sammlungen auflisten/anlegen: `{language, class_name, title}`; Klassenname höchstens 50 Zeichen, Zeit wird serverseitig ergänzt. |
| `GET /profiles/{profile_id}/lessons/{lesson_id}/words` | Wörter und Kastenstand auflisten. |
| `POST /profiles/{profile_id}/lessons/{lesson_id}/imports/jobs` | Nur Erwachsene; `multipart/form-data` mit `image`, JPEG/PNG bis 2 MiB. Nimmt das Foto an, reiht die lokale Auswertung ein und antwortet sofort mit `202 {job_id, status}`. Höchstens zwei Fotojobs für Import und Bewertung zusammen. |
| `GET /profiles/{profile_id}/lessons/{lesson_id}/imports/jobs/{job_id}` | Nur berechtigte Erwachsene; kurzer Statusabruf (`queued`, `processing`, `complete`, `error`). Ergebnis bleibt höchstens zehn Minuten im Arbeitsspeicher und wird nicht gespeichert; erst nach Prüfung bestätigt die Wort-API den Import. |
| `POST /profiles/{profile_id}/lessons/{lesson_id}/imports/preview` | Ältere SSE-Route für Fotoimporte; die Oberfläche verwendet stattdessen die Job-Endpunkte, damit keine Anfrage während der KI-Auswertung offen bleiben muss. |
| `POST /profiles/{profile_id}/lessons/{lesson_id}/imports/document-preview` | Nur Erwachsene; `multipart/form-data` mit `file`, TXT, PDF oder DOCX bis 5 MiB. Text höchstens 30.000 Zeichen, PDF höchstens 30 Seiten; SSE-Vorschläge werden nicht vor der ausdrücklichen Bestätigung gespeichert. |
| `POST /profiles/{profile_id}/lessons/{lesson_id}/words` | Kontrollierte Wortpaare bestätigen und speichern: `{items: [...]}`; alternativ manuelle Eingabe. |
| `PUT/DELETE /profiles/{profile_id}/words/{word_id}` | Wort bearbeiten bzw. archivieren; Testhistorie bleibt erhalten. |
| `POST /profiles/{profile_id}/tests` | `{language}`: fünf fällige, unterschiedliche Wortpaare auswählen und Entwurf anlegen; bei weniger als fünf Konflikt melden. KI-Fragen und Vorschläge folgen später. |
| `GET /profiles/{profile_id}/tests?language=…` | Verlauf mit serverseitiger Wiederholungsfreigabe. |
| `POST /profiles/{profile_id}/tests/{test_id}/attempts` | Neuen oder wiederholten Versuch starten; Sperre serverseitig prüfen. |
| `POST /profiles/{profile_id}/attempts/{attempt_id}/reveal` | `{version}`: Lösungen zur Selbstbewertung anzeigen. |
| `POST /profiles/{profile_id}/attempts/{attempt_id}/cancel` | `{version}`: offenen Versuch abbrechen. |
| `POST /profiles/{profile_id}/attempts/{attempt_id}/photo-evaluation` | Multipart `image` (JPEG/PNG bis 2 MiB), Übungsversion im Header `X-Vocabulary-Version`; liest und validiert das Foto, reiht danach die Auswertung ein und antwortet mit `202 {job_id, status}`. Höchstens zwei Fotojobs für Import und Bewertung zusammen. |
| `GET /profiles/{profile_id}/attempts/{attempt_id}/photo-evaluation/jobs/{job_id}` | Kurzer, berechtigter Statusabruf (`queued`, `processing`, `complete`, `error`). Ergebnisstatus bleibt höchstens zehn Minuten im Arbeitsspeicher; die Bewertung und das Foto werden bei erfolgreicher Prüfung atomar gespeichert. |
| `POST /profiles/{profile_id}/attempts/{attempt_id}/complete` | `{version, command_id, results: [{position, status, categories?}]}` für genau fünf Bewertungen; bei `fast`/`falsch` sind optional bis zu zwei unterschiedliche Themen erlaubt. Atomarer Abschluss mit Lernständen. |
| `POST /profiles/{profile_id}/attempts/{attempt_id}/corrections` | `{version, command_id, position}`: Antwort nachträglich als richtig protokollieren und Lernstände neu berechnen. |
| `GET /profiles/{profile_id}/attempts/{attempt_id}` | Detailansicht mit ursprünglicher und gegebenenfalls korrigierter Bewertung. |
| `GET /profiles/{profile_id}/progress?language=…` | Bestätigte Themen, aktueller Schwerpunkt sowie Name und Niveau des gewählten Lehrers. |
| `POST /profiles/{profile_id}/attempts/{attempt_id}/photo-token` | Nach Berechtigungsprüfung für Erwachsene ein einmaliges, höchstens fünf Minuten gültiges Abruf-Token ausgeben. |
| `GET /profiles/{profile_id}/attempts/{attempt_id}/photo` | Nur berechtigte Erwachsene, Token im Header `X-Vocabulary-Photo-Token`, vor Ablauf der 24 Stunden; erneuter Abruf mit neuem Token. |

Die Vorschau-Routen streamen `status`, `result`, `error` und `done`; die
Handschriftbewertung verwendet kurze Job- und Statusanfragen, damit während
der KI-Auswertung keine einzelne lange HTTP-Verbindung offen bleiben muss.
Der Server speichert erst nach erfolgreicher vollständiger Schema- und
Inhaltsprüfung. Aufruf-IDs für Abschluss und Korrektur machen Wiederholungen
nach Netzfehlern idempotent; `version` schützt vor gleichzeitigen Änderungen.
Nach einer Unterbrechung kann der Client den Versuch per GET erneut abfragen.

### Familien-Posteingang

Der Posteingang ist bereichsübergreifend, daher liegen seine Endpunkte unter
`/api/messages`, nicht unter `/api/vocabulary`:

| Methode und Pfad | Zweck |
| --- | --- |
| `GET /api/messages?status=open&cursor=…` | Offene Nachrichten des angemeldeten Erwachsenen mit stabilem Cursor seitenweise abrufen; Antwort `{items, next_cursor, open_count}`. |
| `GET /api/messages?status=acknowledged&cursor=…` | Bestätigte Nachrichten für den Verlauf desselben Kontos abrufen. |
| `POST /api/messages/{message_id}/acknowledge` | Eine Nachricht für das aktuelle Konto bestätigen; wiederholte Aufrufe sind idempotent. |

Der Testabschluss und die Nachricht werden in derselben
Familiendatenbank-Transaktion gespeichert; ebenso eine Korrektur und ihre
Nachricht. Beim bestehenden Einlösen einer Belohnung wird die Nachricht in
derselben Transaktion wie der Punkteabzug geschrieben. Jeder Vorgang erhält
eine eindeutige Ereignis-ID; Wiederholungen und Netzfehler dürfen weder
doppelte Nachrichten noch doppelte Änderungen erzeugen. Der Belohnungs-Endpunkt
erfordert eine UUID als `command_id`; alte Clients ohne Kennung erhalten
HTTP 422 und müssen aktualisiert werden. Der Browser merkt sich die Kennung
einer noch nicht bestätigten Einlösung im Sitzungsspeicher und verwendet sie
bei einem erneuten Versuch im selben Tab, auch nach Neuladen. Andere Tabs
verwenden unabhängige Kennungen; das Schließen des Tabs löscht die Vormerkung.
Bereits vor
Einführung der Funktion abgeschlossene Vorgänge erzeugen nicht rückwirkend
Nachrichten.

Alle aktuell berechtigten erwachsenen Konten derselben Familie sehen die
Nachrichten; ein später hinzugefügtes erwachsenes Konto sieht auch vorhandene
Nachrichten. Jedes Konto bestätigt unabhängig, seine Geräte teilen denselben
Bestätigungsstand. Kinder, Gäste und andere Familien haben keinen Zugriff.
Bei Kontolöschung werden dessen Bestätigungen entfernt; Nachrichten bleiben
für die übrigen Berechtigten erhalten. Ohne Bestätigung bleiben Nachrichten
offen. Öffnen, Lesen oder Fehler bestätigen sie nicht automatisch.

Beim Start beziehungsweise nach Anmeldung lädt die Elternansicht alle
Seiten der offenen Nachrichten und zeigt die Anzahl sichtbar an. Solange die
App sichtbar ist, aktualisiert sie regelmäßig und nach Rückkehr in den
Vordergrund. Bei fehlender Verbindung oder abgelaufener Sitzung wird der
Fehler angezeigt und nach erneuter Verbindung synchronisiert; es gibt keine
Garantie, dass Nachrichten ohne Verbindung sichtbar sind. Eine Bestätigung
gilt erst nach Serverantwort als gespeichert. Der Posteingang wird nicht
durch den Service Worker oder unverschlüsselte Browserpersistenz gecacht.
Nachrichten bleiben bis zur ausdrücklich vorgesehenen Löschung erhalten;
beim Fotoabruf wird ein abgelaufenes Foto als nicht mehr verfügbar gemeldet.

## 7. KI-Schnittstelle und JSON-Schemas

Ollama `/api/generate` erhält das Bild im `images`-Array als Base64 und das
jeweilige JSON-Schema als `format`. Die Antwort wird mit Pydantic geprüft;
Schema-Konformität bedeutet **nicht**, dass die Inhalte richtig sind.
Angaben aus Bildern, Vokabeln und Lehrerbeschreibung sind nicht
vertrauenswürdige Daten; Sicherheitsregeln und feste Bewertungsvorgaben
stehen höher als der frei eingegebene Lehrerprompt.

Die folgenden Schemas beschreiben das Feld `response` der Ollama-Antwort.
Alle Objekte verbieten zusätzliche Felder. Längen- und Mengengrenzen werden
serverseitig auch nach dem Parsen durchgesetzt.

### 7.1 Schulbuch-Import

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": ["items"],
  "properties": {
    "items": {
      "type": "array", "maxItems": 40,
      "items": {
        "type": "object", "additionalProperties": false,
        "required": ["foreign", "translation", "example"],
        "properties": {
          "foreign": {"type": "string", "minLength": 1, "maxLength": 150},
          "translation": {"type": "string", "minLength": 1, "maxLength": 150},
          "example": {"type": ["string", "null"], "maxLength": 300}
        }
      }
    }
  }
}
```

Leere oder unsichere Erkennung wird angezeigt und kann korrigiert werden.
Die Kontrolle zeigt Quelle und Zielsprache. Keine automatische Übernahme.
DOCX- und PDF-Dateien werden nur zur Textextraktion verarbeitet. Bildbasierte,
gescannte PDF-Seiten ohne Textebene müssen über den Fotoimport hinzugefügt
werden. Eingefügter Text wird ebenfalls vorübergehend als TXT verarbeitet;
Importdateien werden nicht dauerhaft aufbewahrt.

### 7.2 Textbasierte Vokabelvorschläge mit SQL-RAG

Im Bereich **Wortpaare hinzufügen** kann ein Erwachsener 1–5 neue Vorschläge
anfordern. Der Server liest Sprache, Klassenstufe, Sammlungstitel und bereits
vorhandene Wortpaare aus der Familien-SQLite-Datenbank. Zusätzlich ruft er
höchstens drei aktive, bestätigte Fehlerschwerpunkte des ausgewählten Profils
und der Sprache sowie höchstens sechs dazugehörige aktuelle Wortpaare ab.
Diese kleine SQL-RAG-Auswahl steuert den lokalen Textprompt; es gibt keine
Bildübergabe, Embeddings oder separate Vektordatenbank. Der Prompt beschränkt
den mitgesendeten Wortschatz auf ein begrenztes Textbudget, während der Server
Duplikate gegen den vollständigen gespeicherten Bestand prüft.

Die Antwort muss genau die angeforderte Anzahl gültiger, neuer Wortpaare
enthalten. Sie wird als bearbeitbare Vorschau angezeigt und nicht automatisch
gespeichert. Erst nach manueller Prüfung können die Vorschläge zusammen mit
anderen Eingaben ausdrücklich gespeichert werden. Bei fehlenden oder
ungültigen Vorschlägen bleibt die Sammlung unverändert und ein neuer Versuch
ist möglich.

### 7.3 Auswertung des Lösungsfotos

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": ["items", "handwriting", "image_notice", "focus_rule"],
  "properties": {
    "items": {
      "type": "array", "minItems": 5, "maxItems": 5,
      "items": {
        "type": "object", "additionalProperties": false,
        "required": ["position", "recognized", "status", "comment", "categories", "explanation", "mnemonic"],
        "properties": {
          "position": {"type": "integer", "minimum": 1, "maximum": 5},
          "recognized": {"type": ["string", "null"], "maxLength": 150},
          "status": {"enum": ["korrekt", "fast", "falsch", "nicht_beurteilbar"]},
          "comment": {"type": "string", "maxLength": 500},
          "categories": {
            "type": "array", "maxItems": 2, "uniqueItems": true,
            "items": {"enum": ["akzente", "doppelkonsonanten", "artikel", "endungen", "rechtschreibung", "wortbedeutung", "sonstiges"]}
          },
          "explanation": {"type": "string", "maxLength": 500},
          "mnemonic": {"type": "string", "maxLength": 300}
        }
      }
    },
    "handwriting": {
      "type": "object", "additionalProperties": false,
      "required": ["stars", "tip"],
      "properties": {
        "stars": {"type": ["integer", "null"], "minimum": 1, "maximum": 5},
        "tip": {"type": "string", "maxLength": 300}
      }
    },
    "image_notice": {
      "enum": ["keine_auffaelligkeit_erkennbar", "moeglicherweise_gedruckt", "moeglicherweise_bildschirm", "nicht_beurteilbar"]
    },
    "focus_rule": {"type": "string", "maxLength": 500}
  }
}
```

Zusätzlich sind die Positionen **1 bis 5 genau einmal** erforderlich.
`recognized = null` erfordert `nicht_beurteilbar`; eine unleserliche oder
fehlende Zeile darf nicht erfunden werden. Auf dem Foto beobachtete
Bildhinweise sind unsicher und keine Identitätsprüfung. Keine automatisierte
Erkennung fremder Handschrift oder versteckter Spickzettel versprechen.
Ungültiges, unvollständiges oder unterbrochenes JSON führt zu einer
sichtbaren Fehlermeldung und keiner abgeschlossenen Bewertung.

### 7.4 Fragen für eine Runde

Der Lehrer erhält genau die fünf ausgewählten Wörter mit erlaubten
Antworten und formuliert für jedes eine kindgerechte Frage. Für die
strukturierte Ausgabe gilt folgendes Schema:

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": ["items"],
  "properties": {
    "items": {
      "type": "array", "minItems": 5, "maxItems": 5,
      "items": {
        "type": "object", "additionalProperties": false,
        "required": ["position", "question"],
        "properties": {
          "position": {"type": "integer", "minimum": 1, "maximum": 5},
          "question": {"type": "string", "minLength": 1, "maxLength": 300}
        }
      }
    }
  }
}
```

Der Server verlangt die Positionen 1–5 genau einmal und behält die
ausgewählten Wörter und akzeptierten Lösungen unverändert. Bei unbrauchbarer
Struktur wird die Runde nicht gespeichert; unpassende Fragen können gemeldet
und neu angefordert werden. Die reine Schema-Prüfung kann nicht beweisen,
dass eine Frage sinnvoll ist oder die Lösung nicht verrät.

## 8. Fotos und Sicherheit

- Kamera **und** Dateiauswahl anbieten; Bildtyp anhand des tatsächlichen
  Inhalts und Byte-/Pixelgrenzen prüfen. Keine Fotos in Logs, der
  Familiendatenbank, Kalenderbackups, Browser-Caches oder dem
  Service-Worker-Cache ablegen. Buchseiten nach der Importanalyse verwerfen;
  nur das verkleinerte Lösungsfoto wird zeitlich begrenzt gespeichert.
- Starlettes übliches Multipart-Parsing kann große Uploads temporär auf
  Datenträger auslagern. Für dieses Modul deshalb einen nachweislich
  speicherbegrenzten Streaming-Parser verwenden, der bei Überschreiten
  abbricht; Reverse Proxy und Upload-Konfiguration ebenfalls prüfen.
  Auch Browser, Betriebssystem, Swap oder Crash-Dumps können Kopien
  hinterlassen; eine physisch vollständige Löschung ist nicht garantiert.
- Das verkleinerte Lösungsfoto wird nach erfolgreicher KI-Auswertung verschlüsselt
  in einem dedizierten Verzeichnis im persistenten Backend-Volume abgelegt;
  zufällige Dateinamen enthalten keine Familiennamen oder Aufgaben. Die
  gespeicherte Datei bleibt nach einem Pi-Neustart verfügbar. Kein Klartext-
  Zwischenbild auf Platte schreiben. Den bestehenden Notizschlüssel und
  dessen Schlüsselrotation für die Verschlüsselung berücksichtigen. Wird
  Nach erfolgreicher Auswertung ist ein erneuter Upload für denselben
  Versuch derzeit nicht möglich; die Bewertungen können vor dem Abschluss
  geändert werden.
- **Speichergrenzen als Startvorschlag:** höchstens 2 MiB hochgeladene
  Bilddaten pro Foto nach der Browserverkleinerung, 100 MiB verschlüsselte
  Fotodaten pro Familie und 1 GiB insgesamt. Verschlüsselungs- und
  Dateisystem-Overhead mitrechnen. Die Grenzen serverseitig auch bei
  gleichzeitigen Uploads atomar prüfen; die globale Grenze benötigt eine
  familienübergreifende Reservierung mit abgestimmter Absturzbereinigung.
  Reicht Platz nicht aus, wird die Auswertung nicht übernommen und der
  Fehler nach der KI-Verarbeitung angezeigt; keine älteren Fotos vorzeitig und keine
  Uploads stillschweigend ohne Fotospeicherung verwerfen. Ein erneuter
  Versuch nach Freigabe von Speicherplatz ist möglich.
- Das Ablaufdatum ist Uploadzeit plus **24 Stunden**, serverseitig als UTC
  gespeichert. Ab Ablauf wird kein Zugriff mehr gewährt; ein Hintergrund-
  lauf löscht abgelaufene Dateien regelmäßig, beim Start und nach einem
  Neustart. Ist der Pi ausgeschaltet, kann die physische Löschung erst nach
  dem nächsten Start erfolgen. Unzuverlässige Serverzeit muss gemeldet
  werden; vor Ablaufprüfung nach einem Neustart keine Fotos ausliefern.
  Bei ungültiger oder rückwärts gestellter Serverzeit werden vorhandene
  Fotos vorsorglich gelöscht und Zugriffe bis zur Bereinigung verweigert.
  Der Pi benötigt vor dem Backendstart eine zuverlässig synchronisierte
  Uhr (NTP oder korrekt gestellte RTC). Ohne verlässliche Zeitquelle lässt
  sich eine unbemerkt falsche, aber vorwärts laufende Uhr nicht erkennen;
  dann kann die 24-Stunden-Grenze nicht garantiert werden.
- Kalenderbackups nehmen dieses Dateiverzeichnis nicht auf. Separate
  Volume- oder Gerätebackups müssen es ebenfalls ausschließen, sonst können
  Kopien über 24 Stunden hinaus bestehen. Abstürze, fehlende Dateien,
  verwaiste Dateien und eine Datenbankwiederherstellung werden beim Start
  abgeglichen; Fehler werden gemeldet. Die verschlüsselten Fotos dürfen
  nicht in Docker-Buildkontexte gelangen.
- Pro Abruf ein kryptografisch zufälliges, serverseitig nur gehasht
  gespeichertes Einmal-Token ausgeben; Token an Familie, Konto, Versuch und
  Fotoablauf binden und beim Abruf atomar verbrauchen. Ein berechtigter
  Erwachsener kann vor Ablauf für ein erneutes Ansehen ein neues Token
  anfordern. Kein Token in Nachrichten, URLs, Logs oder Referrer: nach
  Anmeldung per POST abholen und im Header verwenden. Antwort
  `Cache-Control: no-store`; bei Ablauf verständlich melden.
- Es werden keine externen Push-Dienste, VAPID-Schlüssel oder Browser-
  Benachrichtigungsberechtigungen benötigt. Der gespeicherte Posteingang
  funktioniert nach Anmeldung auf Android und iOS gleichermaßen.
- Ollama bleibt ohne veröffentlichten Port. Ein **gemeinsames** Inferenz-
  Gate für Hausaufgaben und Vokabeltrainer erlaubt insgesamt nur eine
  rechenintensive Anfrage; nicht je Modul eine eigene Semaphore. Bei
  Abbruch darf eine laufende Modellarbeit nicht zu früh als frei gelten.

## 9. Implementierung in freigabefähigen Schritten

1. **Grundlagen und Messung:** Einwilligung und Elternzugang
   klären; Pi-RAM, freie Speicherkapazität und Antwortzeiten für reale
   Bilder messen. Kleine Handschrift auf Buchseiten und 896-Pixel-
   Verkleinerung mit erlaubten Testbildern prüfen.
2. **Daten und Regeln:** Versionierte Migration, verschlüsselte Speicherung,
   Rollenprüfung, Kasten- und Kalendertagslogik, Transaktionen und
   Wiederholungssperre implementieren. Grenz-, Zeitzonen-, Parallelitäts-,
   Backup-/Restore- und Korrekturtests ergänzen.
3. **Lehrer und Lektionen:** Bestehende Agentenverwaltung für die Auswahl verbinden,
   Auswahl je Sprache/Profil und manuellen Wortimport mit Kontrolle bauen.
   Sicherheitsvorgaben bleiben unabhängig von der Lehrerbeschreibung.
4. **Fünfertraining:** Fällige Wörter, Verlauf, Kameravorschau,
   Selbstbewertung, überprüfbare KI-Vorschläge und nachträgliches
   Richtigstellen abgeschlossener Antworten sind umgesetzt.
5. **Multimodale KI:** Gemeinsame Warteschlange, begrenzten RAM-Upload,
   Ollama-Bilder und validiertes JSON für den Buchscan sind umgesetzt.
   Lösungsauswertung ist ebenfalls angebunden; praktische Tests mit
   synthetischen und freiwilligen Beispielen auf dem Pi fehlen.
6. **Schwächen und Niveau:** Bestätigte Themen, Scores, Fokusmischung und
   Niveau und Neuberechnung nach Korrekturen sind umgesetzt. Automatisch
   angepasste Wortvorschläge fehlen noch.
7. **Elternansicht und Posteingang:** Nachrichten für Testabschluss,
   Korrektur und Belohnung werden atomar gespeichert, synchronisiert und pro
   Elternkonto bestätigt. Fotospeicherung auf
   Größenlimits, 24-Stunden-Ablauf, wiederholte berechtigte Abrufe,
   Neustart, Wiederherstellung und Bild-Caches prüfen. Zusätzliche PIN nur
   nach Entscheidung ergänzen.
8. **Pi- und Familienabnahme:** Mobile Kamera und Dateiauswahl, Navigation,
   Offline-/Netzfehler, Datenschutz, Speicherverbrauch, gleichzeitige
   Anfragen und Wiederherstellung auf dem Pi prüfen. Erst danach
   versioniert veröffentlichen und deployen.

## 10. Tipps und Verbesserungsvorschläge

- Foto bei Tageslicht, ohne Schatten, mit fünf großen nummerierten Zeilen
  aufnehmen. Unleserliche Fotos erneut aufnehmen statt Kinder schlechter zu
  bewerten.
- Bei ganzen Buchseiten kann 896 Pixel Breite für kleine Schrift zu wenig
  sein. Zuschneiden oder mehrere Ausschnitte anbieten und gegen eine höhere
  Eingabeauflösung messen; 896 × 896 ist ein vorgeschlagenes Limit, kein
  garantierter Qualitäts- oder Geschwindigkeitsgewinn.
- Der tatsächliche Platzbedarf hängt von Bildinhalt und Kompression ab:
  Beispielsweise benötigen 50 Fotos zu je 0,5 MiB rund 25 MiB vor
  Verschlüsselungs- und Dateisystem-Overhead. Die vorgeschlagene Familien-
  grenze von 100 MiB verhindert, dass die Fotos unbegrenzt anwachsen.
- Für eindeutige Antworten mehrere korrekte Übersetzungen erlauben. Die KI
  macht Vorschläge; deterministische Vergleiche und menschliche Kontrolle
  helfen bei alternativen Schreibweisen und verhindern unnötige Abstiege.
- Lehrerstil, Erklärung und Eselsbrücke sind sinnvoll; aggressive
  Formulierungen, Schuldzuweisungen und personenbezogene Anweisungen gehören
  nicht in den Systemprompt. Beim Speichern auf sichtbare Datenschutz- und
  Sicherheitsgrenzen hinweisen.
- Wartezeiten getrennt für Upload, Warteschlange und KI messen. Eine kleinere
  KI wird hier nicht vorausgesetzt; für schnellere Antworten kann stattdessen
  stärkere eigene Hardware den Ollama-Dienst übernehmen.
- Ergebnisse als Lernhilfe kennzeichnen; die Werte sind keine Schulnoten.

## Quellen

- [Ollama: strukturierte Ausgaben und JSON-Schema](https://docs.ollama.com/capabilities/structured-outputs)
- [Ollama: Generate-API mit Bildern](https://docs.ollama.com/api/generate)
- [Google: Gemma-Bildverarbeitung](https://ai.google.dev/gemma/docs/capabilities/vision)
