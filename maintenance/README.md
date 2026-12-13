# Maintenance (Wartung)

Wartungsmodus für [Red-DiscordBot](https://github.com/Cog-Creators/Red-DiscordBot):
Kanäle vorübergehend nur lesbar machen oder ausblenden, einen Hinweis veröffentlichen und
anschließend die vorherigen Kanalrechte wiederherstellen. Bedienung über Hybrid-Befehle
und das gemeinsame WebCore-Dashboard.

## Installation und erste Einrichtung

```
[p]repo add red-cogs https://github.com/Matters86/red-cogs.git
[p]cog install red-cogs webcore maintenance
[p]load webcore maintenance
```

`[p]` steht für dein Bot-Präfix; die Befehle gibt es auch unter `/wartung`.
Für das Dashboard zuerst [WebCore einrichten](../webcore/README.md).
Der Bot braucht die für die betroffenen Kanäle erforderlichen Rechte zum Verwalten von Kanälen
und Berechtigungen sowie Zugriff auf Hinweis- und gegebenenfalls Logkanal. Fehlende Rechte
meldet die Vorschau.
Für Team-Ausnahmen muss die Mitgliederliste vollständig geladen sein; bei Bedarf den
**Server Members Intent** für den Bot aktivieren. Eine unvollständige Liste sperrt den Start,
damit Teammitglieder nicht versehentlich ihren Zugang verlieren.

Beim erstmaligen Laden wird keine Wartung gestartet. Standardmodus ist **Nur lesbar**,
`@everyone`-Erwähnungen sind ausgeschaltet. Vor dem ersten Start im Dashboard einen öffentlich
lesbaren **Hinweiskanal** festlegen, die Teamrollen und Ausnahmen prüfen und eine Vorschau öffnen.
Der Hinweiskanal bleibt erreichbar. Die Einrichtung allein verändert keine Kanalrechte.

## Wirkung und Grenzen

- **Nur lesbar (`readonly`)**: Mitglieder können vorhandene Textkanäle weiter sehen und lesen,
  aber keine Nachrichten, Threads oder Forum-Beiträge hinzufügen. Neue Reaktionsarten sind
  gesperrt; Discord kann Reaktionen mit bereits vorhandenen Emojis weiterhin zulassen.
- **Ausblenden (`hidden`)**: Betroffene Kanäle werden für normale Mitglieder unsichtbar.
- **Teamrollen**: Konfigurierte Teamrollen behalten ihren vorhandenen Zugang. Dadurch erhalten
  sie keinen neuen Zugriff auf bisher private Kanäle. Discord-Administratoren können
  Berechtigungssperren weiterhin umgehen.
- **Umfang**: Ohne Kategorieauswahl gelten alle Kategorien einschließlich nicht zugeordneter
  Kanäle. Gewählte Kategorien begrenzen den Umfang; ausgeschlossene Kanäle oder Kategorien
  bleiben ausgenommen. Neu angelegte betroffene Kanäle werden während der Wartung erfasst.
- **Sprache**: Die Option *Sprachkanäle sperren* verhindert neue Verbindungen. Bereits verbundene
  Mitglieder werden nicht getrennt.
- Es werden keine Kanäle erstellt oder gelöscht. Die Vorschau zeigt geplante Änderungen,
  fehlende Rechte und weitere Warnungen, bevor etwas angewendet wird.

## Ablauf

1. Im Dashboard **Einstellungen** speichern und **Vorschau** prüfen.
2. Sofort starten oder einen zukünftigen Beginn planen. Planung verwendet **Europe/Berlin**;
   ungültige oder mehrdeutige Zeiten bei der Zeitumstellung werden abgelehnt.
3. Optional eine Dauer in Minuten und einen Grund eingeben. **0 Minuten bedeutet unbefristet**.
   Der Grund darf höchstens 1.000 Zeichen enthalten, die Dauer höchstens 525.600 Minuten.
   Eine Planung ist höchstens 366 Tage im Voraus möglich.
4. Status und Fortschritt verfolgen. Eine befristete Wartung endet automatisch; alternativ
   manuell beenden oder verlängern. Bei einem geplanten Start wird der aktuelle Server erneut
   geprüft; eine alte Vorschau wird nicht als Berechtigungsplan wiederverwendet.
5. Beim Ende werden die gesicherten Kanalrechte im Hintergrund wiederhergestellt.
   Einstellungen lassen sich erst wieder ändern, wenn der Vorgang vollständig abgeschlossen ist.

Der Hinweis kann optional einmalig `@everyone` erwähnen. Der Standard ist ohne Ping.
Eine Nachricht zum Ende und ein separater Logkanal sind konfigurierbar.
Eine noch nicht gestartete Planung lässt sich mit **Beenden** abbrechen.

## Befehle

| Befehl | Beschreibung | Rechte |
|---|---|---|
| `[p]wartung status` | Status, Zeitplan, Fortschritt und Fehler anzeigen | Administrator oder Bot-Owner |
| `[p]wartung vorschau` | Geplante Kanaländerungen ohne Anwendung prüfen | Administrator oder Bot-Owner |
| `[p]wartung start [minuten] [grund]` | Wartung sofort starten; ohne Dauer unbefristet | Administrator oder Bot-Owner |
| `[p]wartung ende` | Wartung beenden und Kanalrechte wiederherstellen bzw. Planung abbrechen | Administrator oder Bot-Owner |
| `[p]wartung verlaengern <minuten>` | Laufende Wartung um Minuten verlängern; `0` setzt sie auf unbefristet | Administrator oder Bot-Owner |

Beispiele:

```
[p]wartung vorschau
[p]wartung start 60 Umbau der Community-Bereiche
[p]wartung verlaengern 30
[p]wartung ende
```

## Dashboard

Seite **Wartungsmodus** (`/cogs/maintenance`), Zielserver über den globalen Server-Wechsler.
Hier werden Modus, Hinweiskanal, Teamrollen, einbezogene Kategorien, ausgeschlossene
Kanäle/Kategorien, Logkanal, Ping, Ende-Nachricht und Sprachsperre eingerichtet.
Außerdem stehen Vorschau, sofortiger oder geplanter Start, Ende, Verlängerung und Verlauf bereit.

**Ansehen** und **Bedienen** erlauben Status und Vorschau. Einstellungen und sämtliche
Start-, Planungs-, Ende- und Verlängerungsaktionen benötigen **Bearbeiten**, weil viele
Kanalrechte betroffen sind. Der Bot-Owner hat immer Zugriff. Ein Seitenaufruf oder eine
Vorschau verändert keine Discord-Berechtigungen; ein Start aus dem Dashboard benötigt eine
aktuelle Vorschau.

## Wiederherstellung, Neustart und ServerLayout

Vor der ersten Änderung wird der Ausgangszustand im dauerhaften Journal gespeichert.
Es hält fest, welche Berechtigungen der Cog geändert hat. Bei der Wiederherstellung bleiben
spätere Änderungen anderer Personen erhalten, soweit sie von den Wartungsänderungen
unterscheidbar sind; Konflikte und Discord-Fehler erscheinen im Status und Verlauf.
Fehlgeschlagene Wiederherstellung wird erneut versucht.

Nach einem Bot-Neustart wird ein vorhandener Wartungszustand fortgesetzt bzw.
wiederhergestellt. Eine abgelaufene Dauer löst das Ende aus; eine fällige Planung wird erneut
geprüft. Das ist die Fortsetzung eines gespeicherten Vorgangs, keine neue Wartung durch das Laden.
Den Cog während einer Wartung geladen lassen, damit Zeitplan und Wiederherstellung laufen.

**Wartung und ServerLayout-Laden schließen sich aus.** Während Aktivierung, laufender Wartung
oder Wiederherstellung wird das Laden eines Layouts gesperrt. Während eines Layout-Ladevorgangs
kann keine Wartung starten. Eine zukünftige Planung sperrt das Laden noch nicht; zum geplanten
Beginn wird die Bedingung erneut geprüft.

## Neue Discord-Kanaltypen

Ein Kanaltyp, den die installierte Bot-Bibliothek noch nicht kennt, darf den Abruf
der übrigen Kanäle nicht abbrechen. Der Wartungsmodus liest in diesem Fall die aktuelle
Discord-Antwort gezielt aus; veraltete Kanalrechte aus dem Cache werden nicht verwendet.

Der derzeit als **Server-Hub** beobachtete **Typ 20** wird nur bei fehlender Kategorie
und ausdrücklich leeren Kanalüberschreibungen als Ausnahme behandelt. Die Vorschau zeigt
diesen Bereich als **unverändert und gegebenenfalls weiter erreichbar** an. Seine Widgets
und das Whiteboard werden nicht durch die Kanalsperre eingeschränkt. Für eine vollständige
Wartung den Server-Hub zusätzlich in Discord ausschalten, siehe
[Discords Server-Hub-Anleitung](https://support.discord.com/hc/en-us/articles/44666406599831-How-to-Set-Up-and-Use-Server-Hub).
Die Zuordnung von Typ 20 zum Hub folgt der [aktuellen Diskussion in discord.py](https://github.com/Rapptz/discord.py/pull/10553);
die offizielle Bot-API dokumentiert diesen Typ noch nicht.

Andere nicht unterstützte Kanaltypen innerhalb der gewählten Bereiche blockieren den Start
mit einer verständlichen Meldung. Außerhalb der Auswahl bleiben sie mit einem Hinweis
unverändert. Neue Einschränkungen während einer laufenden Wartung erscheinen im Status.
Scheitert das Lesen eines bereits gesicherten Kanals bei der Wiederherstellung, bleiben
seine Daten im Journal; die übrigen Kanäle werden weiter wiederhergestellt.

## Speicherung und Datenschutz

Portable Einstellungen liegen in Reds Server-Konfiguration. Aktiver Zustand, Planungen,
Wiederherstellungsjournal und Verlauf liegen getrennt im benutzerdefinierten Config-Bereich
`RUNTIME`, jeweils unter der Server-ID. Dadurch enthalten die normalen WebCore-Sicherungen
der Server-Einstellungen keinen laufenden Wartungszustand und kein Wiederherstellungsjournal.
Eine solche Einstellungssicherung ersetzt keine vollständige Sicherung der Bot-Daten.

Gespeichert werden die konfigurierten IDs, Grund, Zeiten, ausführende Person, Hinweise,
Fehler und für die Wiederherstellung erforderliche ursprüngliche Überschreibungen.
Keine Nachrichteninhalte oder Mitgliederlisten werden erfasst. Gründe und veröffentlichte
Hinweise können freiwillig eingegebene persönliche Angaben enthalten. Siehe auch die
Datenbeschreibung in [info.json](info.json).

## Lizenz

[MIT-Lizenz](../LICENSE), Copyright (c) 2026 Matters86.
