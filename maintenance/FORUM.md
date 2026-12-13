# Wartung – Server vorübergehend nur lesbar machen oder ausblenden

**Maintenance** stellt Discord-Server auf Wartung und stellt danach die vorherigen Kanalrechte
wieder her. Im WebCore-Dashboard lassen sich Wirkung, Zeitplan, Hinweis und Ausnahmen vorab prüfen.

**Funktionen**

- **Nur lesbar** oder **Ausblenden** für gewählte Kategorien oder den gesamten Server.
- Ausnahmen für Kanäle und Kategorien, vorhandener Zugriff für eingerichtete Teamrollen.
  Bisher private Kanäle bleiben privat; Administratorrechte gelten weiterhin.
- Öffentlich lesbarer Hinweiskanal mit Grund, optional einmaligem `@everyone`-Ping und Ende-Nachricht.
- Sofortiger oder geplanter Start, Dauer oder unbefristete Wartung, Verlängern und manuelles Ende.
- Dauerhaftes Wiederherstellungsjournal, Fortsetzung nach Neustart, Fehleranzeige und Verlauf.
- Threads und Foren werden berücksichtigt; neue betroffene Kanäle werden während der Wartung erfasst.
- Sprachsperre für neue Verbindungen; bereits verbundene Mitglieder werden nicht getrennt.
- Keine Kanäle werden erstellt oder gelöscht.

**Discord-Bereich Typ 20:** Der derzeit als Server-Hub beobachtete Bereich bleibt bei
leeren Kanalüberschreibungen ohne Kategorie unverändert und kann weiter erreichbar sein.
Die Vorschau weist darauf hin. Für eine vollständige Wartung den Server-Hub zusätzlich
in Discord ausschalten; seine Widgets und das Whiteboard werden nicht durch Kanalsperren
eingeschränkt. Andere nicht unterstützte Kanaltypen innerhalb der Auswahl blockieren den
Start mit einer verständlichen Meldung. Die übrigen Kanäle werden weiterhin frisch von
Discord geladen; Wiederherstellungsdaten gehen bei unbekannten Kanaltypen nicht verloren.

**Installation**

```
[p]repo add red-cogs https://github.com/Matters86/red-cogs.git
[p]cog install red-cogs webcore maintenance
[p]load webcore maintenance
```

Beim erstmaligen Laden startet keine Wartung. Standard ist **Nur lesbar**, ohne Ping.
Im Dashboard zuerst einen öffentlich lesbaren Hinweiskanal und die passenden Teamrollen
einrichten, Bot-Rechte prüfen und eine Vorschau öffnen.
Team-Ausnahmen benötigen eine vollständig geladene Mitgliederliste, gegebenenfalls mit
aktiviertem **Server Members Intent**.

**Befehle**

`[p]` steht für dein Bot-Präfix. Auch als Slash-Befehle unter `/wartung` verfügbar.

| Befehl | Beschreibung | Rechte |
|---|---|---|
| `[p]wartung status` | Status, Zeitplan, Fortschritt und Fehler anzeigen | Administrator oder Bot-Owner |
| `[p]wartung vorschau` | Geplante Kanaländerungen ohne Anwendung prüfen | Administrator oder Bot-Owner |
| `[p]wartung start [minuten] [grund]` | Wartung sofort starten; ohne Dauer unbefristet | Administrator oder Bot-Owner |
| `[p]wartung ende` | Wartung beenden und Kanalrechte wiederherstellen bzw. Planung abbrechen | Administrator oder Bot-Owner |
| `[p]wartung verlaengern <minuten>` | Laufende Wartung um Minuten verlängern; `0` setzt sie auf unbefristet | Administrator oder Bot-Owner |

**Dashboard**

Unter **Wartungsmodus** den Server über den globalen Server-Wechsler wählen. Modus, Hinweis- und
Logkanal, Teamrollen, Kategorien, Ausnahmen, Sprachsperre und Nachrichten konfigurieren.
Dann Vorschau prüfen und sofort starten oder einen Termin in **Europe/Berlin** planen.
0 Minuten bedeutet unbefristet. Mehrdeutige oder ungültige Uhrzeiten bei der Zeitumstellung
werden abgelehnt. Startplanung ist bis zu 366 Tage im Voraus möglich.

Status und Vorschau sind mit **Ansehen** oder **Bedienen** sichtbar. Einstellungen, Start,
Planung, Ende und Verlängerung erfordern **Bearbeiten**, da viele Kanalrechte geändert werden.
Einstellungen lassen sich nur außerhalb eines laufenden Vorgangs speichern.

**Wiederherstellung und Zusammenspiel**

Vor Änderungen werden die ursprünglichen Überschreibungen dauerhaft gesichert. Beim Ende
werden die Wartungsänderungen zurückgenommen; spätere fremde Änderungen bleiben erhalten,
soweit unterscheidbar. Konflikte und fehlende Rechte erscheinen im Status, fehlerhafte
Wiederherstellung wird erneut versucht. Nach einem Neustart wird ein gespeicherter Vorgang
fortgesetzt; den Cog während Wartung und Wiederherstellung geladen lassen.

ServerLayout-Laden und laufende Wartung einschließlich Aktivierung/Wiederherstellung sind
gegenseitig gesperrt. Eine zukünftige Wartungsplanung sperrt das Laden noch nicht und prüft
zum Beginn erneut, ob ein Layout-Ladevorgang läuft.

**Daten und Lizenz**

Gespeichert werden Einstellungen, IDs, Grund, Zeiten, ausführende Person, Verlauf und die zur
Wiederherstellung erforderlichen Berechtigungsüberschreibungen. Keine Nachrichteninhalte oder
Mitgliederlisten. Laufender Zustand und Journal liegen getrennt von portablen Einstellungen;
eine WebCore-Sicherung der Server-Einstellungen sichert keinen laufenden Wartungsvorgang.

MIT-Lizenz, Copyright (c) 2026 Matters86. Ausführliche Doku:
https://github.com/Matters86/red-cogs/tree/main/maintenance
