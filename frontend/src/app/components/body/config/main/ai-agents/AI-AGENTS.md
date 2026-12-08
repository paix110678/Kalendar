# KI-Agenten in den Einstellungen

Admin- und Erwachsenen-Konten verwalten Agenten ihrer Familie. Die Beschreibung wird als
`system_prompt` gespeichert; beide Felder sind nach Entfernen äußerer Leerzeichen Pflichtfelder.
Agenten werden derzeit nicht in KI-Funktionen verwendet.
Name und Beschreibung liegen unverschlüsselt im Familienbackup; die Oberfläche warnt
vor persönlichen und sensiblen Daten. Das Löschen nutzt das globale Toast-Abbruchfenster.

Die fokussierten Tests `ai-agents-api.spec.ts`, `ai-agents.component.spec.ts`,
`ai-agents-delete.spec.ts` und `ai-navigation.spec.ts` decken API-Vertrag, Editor,
Lösch-Toast und Navigation/Berechtigungen ab.
Der Build war laut gemeldetem Ergebnis erfolgreich. Der gemeldete Testfehler zur
asynchronen `NgModel`-Aktualisierung wurde im Test korrigiert; ein erneuter Testlauf
war in der verwendeten Werkzeugumgebung nicht möglich.
