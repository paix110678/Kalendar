# Angebotsvorschläge für die Einkaufsliste

Die Einkaufsliste funktioniert zunächst ohne automatische Angebotsdaten.
Als zukünftige Erweiterung sollen Angebote für den ausgewählten Markt mit
Artikeln der Einkaufsliste verglichen werden. Die Postleitzahl des ausgewählten
Wetterstandorts kann bei der Marktsuche helfen; die Filiale muss bei Bedarf
zusätzlich gewählt werden.

## Prüfung am Beispiel EDEKA

Am 30. November 2026 wurde die öffentlich sichtbare Angebotsseite von
[EDEKA Markt 11](https://www.edeka.de/maerkte/409505/angebote/) geprüft.
Sie enthält Angebotsnamen, Preise, Packungsangaben, den Markt und den
Gültigkeitszeitraum als Text sowie einen
[Blätterkatalog](https://www.edeka.de/maerkte/409505/prospekte/).
App-Preise und reguläre Angebotspreise müssen getrennt behandelt werden.

EDEKA verlangt laut seinen
[Website-Nutzungsbedingungen](https://www.edeka.de/services/nutzungsbedingungen/#edeka-website)
für automatisiertes Auslesen und Sammeln eine ausdrückliche Zustimmung und
erklärt einen Vorbehalt für Text und Data Mining. Die allgemeine Freigabe in der
[robots.txt](https://www.edeka.de/robots.txt) ist keine Nutzungslizenz. Ein
direkter technischer Abruf wurde bei der Prüfung abgewiesen. Es wurde kein
automatisierter Auslesetest durchgeführt.

## Vor einer Umsetzung

1. Über das [Kontaktformular](https://www.edeka.de/kontaktformular/) klären,
   ob ein wöchentlicher Abruf, Speicherung und Anzeige von Angebotsdaten
   einschließlich Quellenlink zulässig sind oder ein Datenfeed verfügbar ist.
2. Bedingungen, Reichweite, Kosten und Aktualisierung für weitere Händler und
   deren Filialen separat prüfen.
3. Nur bei geeigneter Erlaubnis einen Test mit Filiale, Produkt, Preis,
   Packungsgröße, Gültigkeit und Karten- bzw. App-Bedingungen durchführen.
4. Unsichere Zuordnungen nicht als verlässliche Treffer anzeigen. Ablauf,
   fehlende Daten, Datenschutz und Löschung mit berücksichtigen.

Eine Zustimmung wurde bisher weder angefragt noch erteilt.
