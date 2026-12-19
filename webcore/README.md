# WebCore

Zentrales Web-Dashboard für Red-DiscordBot. Läuft **im Bot-Prozess** (aiohttp), bringt einen
Discord-OAuth2-Login mit und stellt anderen Cogs eine einfache API bereit, um eigene
Dashboard-Seiten zu registrieren. Neue Cogs erscheinen automatisch in der Navigation.

- **Rollen-Rechte:** Der Bot-Owner legt pro Server fest, welche Discord-Rolle welche Seite
  **ansehen** oder **bearbeiten** darf. Team-Mitglieder melden sich mit Discord an und sehen
  nur ihre freigegebenen Bereiche.
- **Globaler Server-Wechsler** in der Kopfzeile (die Auswahl bleibt beim Seitenwechsel erhalten).
- **Audit-Log:** jede Änderung über das Dashboard mit Nutzer, Server, Seite und Ergebnis – auf Wunsch
  zusätzlich als Embed in einem Discord-Kanal.
- **Mein Bereich (Mitglieder-Bereich):** pro Server zuschaltbar – normale Mitglieder melden sich an und
  sehen ausschließlich ihre persönlichen Seiten (z. B. eigene Tickets, eigenes Profil).
- **Öffentliche API** (`/api/public/…`) für Launcher/Websites – ohne Login, mit CORS, Cache und Rate-Limit.
- Einheitliche, übersichtliche Seiten (Reiter, Kennzahlen, Hilfetexte, Speicherleiste) über das
  gemeinsame UI-Kit; mobil bedienbar.
- **Bot-Status & Fehlerprotokoll** (nur Owner): Laufzeit, Latenz, RAM/CPU, Versionen, geladene Cogs mit
  ihren Seiten – und alle Warnungen/Fehler der Cogs mit Traceback, Secrets maskiert.
- **Sichern & Wiederherstellen** (nur Owner): Server-Einstellungen aller Module – und WebCores eigene
  Dashboard-Einstellungen des Servers (Rollen-Rechte, Mein Bereich, Log-Kanal) – als JSON sichern und mit
  Vorschau, Bestätigung und „Rückgängig“ wieder einspielen.
- Login-Seite, Nutzer-Menü mit Avatar und Rolle, Toast-Meldungen.
- **Meine Aufgaben:** eigene zugewiesene Tickets und Projektaufgaben, persönliche Projekttermine, Event-Anmeldungen und geplante
  Nachrichten sowie anstehende Antwortfristen auf einer Seite. Fehlgeschlagene Veröffentlichungen
  und ausstehende Wiederherstellungen erscheinen mit einem direkten Link zur passenden Funktion.
  Sichtbar sind ausschließlich Quellen, für die der Nutzer auf dem gewählten Server Rechte hat.
- **Einrichtungsassistent:** Server und Module wählen, Rollen/Kanäle einstellen, konkrete Änderungen
  prüfen und anschließend übernehmen. Der Entwurf bleibt 30 Minuten verfügbar. Erst der eigene
  Test-Schritt kann eine Welcome-Testnachricht senden; das Speichern veröffentlicht nichts.

## Alltag und geführte Einrichtung

**Meine Aufgaben** in der Navigation bietet Filter für Tickets, Termine, fällige Aufgaben und
Probleme. Antwortfristen werden nur angezeigt, wenn sie im Ticket-Cog eingeschaltet sind; während
„Warten auf Nutzer“ steht die Antwortuhr still. Die Anzeige verwendet die lokale Browserzeit.

**Einrichtung** führt durch Tickets, Welcome, Autorole, Poll, Raidhelper, Organigram, Sticky,
Giveaways und Scheduler, soweit diese Cogs geladen und für den Nutzer bearbeitbar sind. Andere
Module lassen sich über ihre Einstellungsseiten öffnen. Bestehende Einstellungen erscheinen als
Vorbelegung; die Prüfung zeigt die tatsächlichen Änderungen vor dem Übernehmen. Bei zwischenzeitlich
geänderten Einstellungen oder Rechten muss die Prüfung erneuert werden. Scheitert das Übernehmen,
werden bereits vorgenommene Änderungen soweit möglich zurückgenommen; fremde neuere Änderungen
werden dabei bewahrt. Der Assistent richtet Grundwerte ein, die Detailseiten bleiben für weitere
Optionen verfügbar.

## Serververwaltung

Unter **Verwaltung → Serververwaltung** sehen ausschließlich Bot-Owner, auf welchen Discord-Servern
der Bot Mitglied ist. Wähle einen oder mehrere Server aus und klicke auf **Auswahl prüfen**. Die
Vorschau zeigt die Server mit Namen und ID. Erst **Server verlassen** führt den Austritt aus.
Geplante oder laufende Wartungen und laufende ServerLayout-Importe sperren die betroffenen
Server. Das Ergebnis erscheint pro Server auf der Seite und im **Audit-Log**. Um einem
verlassenen Server erneut beizutreten, braucht der Bot eine neue Einladung.

## Installation

```
[p]repo add red-cogs https://github.com/Matters86/red-cogs.git
[p]cog install red-cogs webcore
[p]load webcore
```

## Einrichtung

1. **Discord-Developer-Portal** → deine Application → Tab *OAuth2*.
   Unter *Redirects* deine Callback-URL eintragen, exakt so wie unten, z. B.
   `https://dashboard.deinedomain.de/callback` (oder `http://DEINE-IP:42100/callback` zum Testen).
   Für den Zugriff aus dem Internet siehe „Im Internet erreichbar machen“.
2. Client-ID und Client-Secret kopieren und im Bot setzen:
   ```
   [p]webcore oauth <client_id> <client_secret> <redirect_uri>
   ```
   (Die Nachricht mit dem Secret wird automatisch gelöscht.)
3. Optional Port/Host anpassen, danach neu laden:
   ```
   [p]webcore port 42100
   [p]reload webcore
   ```
4. Dashboard im Browser öffnen: die in Schritt 1 genutzte Basis-URL.

## Befehle

| Befehl | Beschreibung |
|---|---|
| `[p]webcore oauth <id> <secret> <redirect>` | OAuth2-Daten setzen |
| `[p]webcore port <port>` | Webserver-Port setzen (Standard 42100) |
| `[p]webcore host <host>` | Bind-Host setzen (Standard 0.0.0.0) |
| `[p]webcore access <owner|admin|allowlist>` | Zugriffsmodus setzen |
| `[p]webcore allow <user>` | User freigeben (volle Sicht) |
| `[p]webcore deny <user>` | Freigabe entfernen |
| `[p]webcore roleperm <rolle> <seite\|alle> <none\|view\|operate\|edit>` | Dashboard-Recht einer Rolle setzen (im Server ausführen); deutsch auch `ansehen`, `bedienen`, `bearbeiten` |
| `[p]webcore roletemplate <rolle> <vorlage>` | Rollen-Vorlage anwenden: `Nur ansehen`, `Bedienen`, `Bearbeiten`, `Support`, `Moderator`, `Eventleitung`, `Admin` (im Server ausführen) |
| `[p]webcore roles` | Dashboard-Rechte (Stufe je Seite) der Rollen dieses Servers anzeigen |
| `[p]webcore portal <on\|off>` | „Mein Bereich“ für Mitglieder dieses Servers ein-/ausschalten (im Server ausführen) |
| `[p]webcore auditchannel [#kanal]` | Audit-Log dieses Servers zusätzlich in einen Kanal posten; ohne Kanal = aus (im Server ausführen) |
| `[p]webcore settings` | Aktuelle Einstellungen anzeigen (ohne Secret) |

Alle `webcore`-Befehle sind dem Bot-Owner vorbehalten.

## Rollen-Rechte (Team-Zugang)

Im Dashboard unter **Verwaltung → Zugriff & Rollen** (nur Bot-Owner):

1. Oben rechts den Server wählen.
2. Unter „Rolle hinzufügen“ eine Discord-Rolle und eine **Vorlage** wählen (siehe unten).
3. In der Matrix pro Seite festlegen: **—** (kein Zugriff), **Ansehen**, **Bedienen** oder
   **Bearbeiten** – speichern. Pro Rolle lässt sich über das Menü „Vorlage …“ (Zauberstab, mit
   Bestätigung) jederzeit eine Vorlage erneut anwenden.

| Stufe | Wirkung |
|---|---|
| — | Seite erscheint nicht in der Navigation, Aufruf wird abgelehnt (403). |
| Ansehen | Seite öffnet sich schreibgeschützt (Hinweis „Nur Ansicht“, alle Formulare gesperrt). |
| Bedienen | Tagesgeschäft der Seite (z. B. Ticket schließen, verwarnen, entbannen, Event-Aktionen), aber **keine Einstellungen**. Hinweis „Bedienen“, Navigation mit Badge „Bedienen“, alle anderen Formulare gesperrt. Seiten ohne Tagesgeschäft (in der Matrix „ohne Bedienen“) behandeln „Bedienen“ wie „Ansehen“. |
| Bearbeiten | Alle Einstellungen und Aktionen dieser Seite – nur für **diesen Server**. |

**Vorlagen** (setzen nur die aktuell geladenen Seiten; Einträge für entladene Cogs bleiben):

| Vorlage | Stufen |
|---|---|
| Nur ansehen / Bedienen / Bearbeiten | alle Seiten auf diese Stufe |
| Support | tickets = Bedienen · warnings, commands, serverstats = Ansehen · Rest — |
| Moderator | tickets, warnings, guard, poll, sticky, fivemadmin = Bedienen · commands, serverstats, levels = Ansehen · Rest — |
| Eventleitung | raidhelper, giveaways, scheduler, poll = Bedienen · serverstats = Ansehen · Rest — |
| Admin | alle Seiten Bearbeiten |

Gespeichert werden die Stufen als `"view"`, `"operate"`, `"edit"` – ältere Einträge (`view`/`edit`)
gelten unverändert weiter.

- Hat ein Mitglied mehrere Rollen, gilt je Seite die höchste Stufe. Rechte gelten immer nur für
  den Server, auf dem die Rolle eingetragen ist.
- Die Rechte werden bei **jeder Anfrage live** aus den Discord-Rollen berechnet: Rolle entzogen
  = Zugriff sofort weg.
- **Schutz vor Selbst-Hochstufung:** Team-Mitglieder können Rollen nur dann automatisch
  vergeben lassen (Autorole-Beitrittsrollen/-Panels, Ticket-Inhaberrolle), wenn die Rolle
  **unter ihrer eigenen höchsten Rolle** liegt und **keine Moderations-/Verwaltungsrechte** hat.
- Botweite Einstellungen (z. B. Spec-Icons im Raidplaner, versteckte Befehle) und die Seiten
  „Zugriff & Rollen“, „Audit-Log“, „Bot-Status“, „Fehlerprotokoll“ und „Sichern & Wiederherstellen“
  bleiben dem Owner vorbehalten.
- Wichtig: „Bearbeiten“ gibt **alle** Einstellungen einer Seite frei (bei Tickets z. B. auch die
  Admin-Rollen des Ticketsystems). Vergib es nur an Rollen, denen du das zutraust – für das
  Tagesgeschäft reicht meist „Bedienen“.
- Abgelehnte Versuche (z. B. „Bedienen“ will Einstellungen speichern) erscheinen im Audit-Log mit
  der Stufe des Nutzers; im Dashboard kommt der Hinweis „Dafür brauchst du das Recht Bearbeiten“.

## Audit-Log

**Verwaltung → Audit-Log** zeigt jede speichernde Aktion im Dashboard: Zeit, Nutzer, Server,
Seite, Aktion und Ergebnis – auch abgelehnte Versuche ohne Bearbeitungsrecht. Aufbewahrt werden
die letzten 300 Einträge; Suche und Server-Filter sind eingebaut. Auf dem Handy erscheint jeder
Eintrag als Karte.

### Audit-Log nach Discord

Oben auf der Audit-Seite (Server oben rechts wählen) legt der Bot-Owner je Server einen
**Log-Kanal** fest – oder im Server mit `[p]webcore auditchannel #kanal` (ohne Kanal = aus).
Danach erscheint jeder Eintrag dieses Servers zusätzlich als Embed im Kanal: Zeit, Nutzer (als
Erwähnung, **ohne Ping**), Seite, Aktion und Ergebnis – grün für OK, rot für **abgelehnte Zugriffe**.
Das Posten läuft im Hintergrund; ist der Kanal weg oder fehlen dem Bot Rechte, wird das nur im
Bot-Log vermerkt, das Dashboard arbeitet normal weiter. Einträge ohne Server (z. B. botweite
Einstellungen) werden nicht gepostet.

## Bot-Status

**Verwaltung → Bot-Status** (nur Bot-Owner und Allowlist, alle anderen bekommen 403):

- Kennzahlen: Laufzeit, Discord-Latenz, Anzahl Server und Mitglieder, geladene Cogs, Fehler/Warnungen.
- **Prozess:** Arbeitsspeicher, CPU-Last, Threads, Prozess-ID – über `psutil` (kommt mit Red). Fehlt es,
  zeigt WebCore über das Python-Modul `resource` den Spitzenwert des Speichers und die CPU-Zeit.
- **Versionen:** Python, Red-DiscordBot, discord.py, aiohttp, Betriebssystem, Shards.
- **Geladene Cogs:** Tabelle (mit Suche, auf dem Handy als Karten) mit Herkunft (Red-Core oder Paket),
  Anzahl Befehle und was der Cog bei WebCore registriert hat: Dashboard-Seiten (`/cogs/…`),
  Mitglieder-Seiten (`/me/…`) und öffentliche APIs (`/api/public/…`).
- Die letzten fünf Meldungen aus dem Fehlerprotokoll mit Link dorthin.

## Fehlerprotokoll

**Verwaltung → Fehlerprotokoll** (nur Owner/Allowlist): Beim Laden hängt WebCore einen `logging.Handler`
an den Logger `red`. Damit landen alle **Warnungen, Fehler und kritischen Meldungen** der Cogs
(`red.<cog>`, `red.red-cogs.<cog>`, Red selbst) im Protokoll – mit Zeit, Stufe, Quelle (Cog) und Logger,
Meldung und **aufklappbarem Traceback**.

- Nur im **Arbeitsspeicher**, höchstens **500 Einträge** (älteste fallen raus). Nach einem Neustart des Bots
  ist es leer; bei `[p]reload webcore` werden die Einträge übernommen.
- Filter nach **Stufe** (ab Warnung / ab Fehler / nur kritisch) und **Quelle**, **Suche** in Meldung und
  Traceback. **Leeren** löscht alle Einträge (mit Rückfrage, landet im Audit-Log).
- **Secrets werden maskiert** (`••••••`), bevor etwas gespeichert oder angezeigt wird: das Bot-Token, das
  OAuth-Client-Secret von WebCore, API-Keys aus `[p]set api`, Secret-Einstellungen der Cogs sowie typische
  Muster wie `token=…`, `client_secret=…`, `password: …`, `Authorization: …` und `Bearer …`.
- Alles wird HTML-escaped angezeigt. Beim Entladen wird der Handler wieder entfernt; es hängt nie mehr
  als einer am Logger (auch nicht nach mehrfachem Neuladen).

## Sichern & Wiederherstellen

**Verwaltung → Sichern & Wiederherstellen** (nur Owner/Allowlist). Server oben rechts wählen.

**Sichern:** „JSON herunterladen“ speichert die **Server-Einstellungen aller geladenen Module mit
Dashboard-Seite** (generisch über deren Red-`Config`) als Datei:

```json
{"format": "red-cogs-backup", "version": 1, "created": "2026-09-26T12:00:00+00:00",
 "guild_id": 1000, "guild_name": "Matters Community",
 "cogs": {"Tickets": {"identifier": "846215097433", "guild": {"language": "de", "…": "…"}}},
 "webcore": {"role_perms": {"1101": {"tickets": "edit", "poll": "view"}},
             "member_portal": true, "audit_channel": 1004}}
```

**Dashboard-Einstellungen (`webcore`):** Beim Export durch den **Bot-Owner** kommen WebCores eigene
Einstellungen **nur dieses Servers** dazu: Rollen-Rechte-Matrix (Rolle → Seite → `view`/`edit`),
Mitglieder-Bereich an/aus und Audit-Log-Kanal. Keine anderen Server, keine Secrets, keine Allowlist-
oder Owner-Daten. Allowlist-Nutzer exportieren/importieren diesen Abschnitt nicht (wie „Zugriff & Rollen“).
Der Abschnitt ist optional – ältere Dateien ohne ihn lassen sich weiter einspielen (Format-Version bleibt 1).

Optional „Botweite Einstellungen mitsichern“ (Feld `global` je Cog). **Secrets sind nie enthalten:**
Schlüssel mit *secret*, *token*, *password*/*passwort*, *api_key* oder *key* im Namen werden – auch
verschachtelt – weggelassen.

**Wiederherstellen:**

1. Datei hochladen (JSON, höchstens **2 MB**) → **Vorschau**: je Cog, welche Einstellungen überschrieben
   werden, welche gleich bleiben, welche **ignoriert** werden (unbekannte Schlüssel, falscher Typ,
   geschützte Secrets) und welche Cogs nicht geladen sind. Es wird noch nichts geändert.
2. **Import ausführen** (mit Rückfrage). Übernommen werden nur Schlüssel, die im Default-Schema des
   Cogs existieren und grob den richtigen Typ haben (Text/Zahl/Ja-Nein/Liste/Objekt). Vorhandene Secrets
   bleiben unverändert. Botweite Einstellungen nur, wenn in der Vorschau angehakt.
3. **Anderer Server:** Eine Sicherung darf auch auf einem anderen Server eingespielt werden (z. B. zweiten
   Server gleich einrichten). Die Vorschau warnt dann: **Kanal- und Rollen-IDs passen nicht** – danach in
   den Modulen prüfen.
4. **Dashboard-Einstellungen:** Enthält die Datei den Abschnitt `webcore`, zeigt die Vorschau einen eigenen
   Block „Dashboard-Einstellungen“: je Rolle, welche Seiten sie **bekommt**, **verliert** oder mit anderer
   Stufe erhält, dazu Mein Bereich an/aus und den Log-Kanal (alt → neu). Übernommen wird er nur mit dem
   eigenen Häkchen **„Dashboard-Einstellungen übernehmen“** (Standard **aus**, weil Rechte-Vergabe
   sicherheitsrelevant ist) und nur vom **Bot-Owner**.
   * *Gleicher Server:* die Rechte-Matrix wird auf den Stand der Sicherung gesetzt (Rollen, die dort
     fehlen, verlieren ihre Rechte). *Anderer Server:* nur Rollen aus der Sicherung, die es dort gibt,
     werden gesetzt; alle anderen Rollen behalten ihre Rechte.
   * Übersprungen und gemeldet werden: Rollen, die es auf dem Ziel-Server nicht gibt (auch `@everyone`),
     Log-Kanäle, die dort kein Textkanal sind, ungültige Stufen (erlaubt nur `none`/`view`/`edit`; der
     bisherige Wert bleibt), unbekannte Seiten (erlaubt: registrierte Seiten und Seiten, für die schon
     Rechte gespeichert sind) und Werte mit falschem Typ.
   * Neue Rechte gelten **sofort** (die Rechte werden pro Request aus der Config berechnet; der Cache des
     laufenden Requests wird nach Import/Rückgängig verworfen).
5. **Rückgängig:** Vor jedem Import hält WebCore den Ist-Zustand der betroffenen Einstellungen vor – inkl.
   Rollen-Rechten, Mein Bereich und Log-Kanal (die letzten 5 Importe je Server, nur im Arbeitsspeicher –
   bis zum Neustart bzw. Neuladen von WebCore). Enthält ein Import Dashboard-Rechte, kann ihn nur der
   Bot-Owner rückgängig machen.

Export, Import und Rückgängig landen im **Audit-Log** (Import mit Dashboard-Einstellungen als
„import (inkl. Dashboard-Rechte)“). Cogs mit anderem `identifier` als in der Datei
(gleicher Name, anderer Cog) werden übersprungen.

## Mein Bereich (Mitglieder-Bereich)

Normale Server-Mitglieder ohne Team-Rechte können sich – wenn du es erlaubst – im Dashboard anmelden
und sehen dort **ausschließlich „Mein Bereich“**: eine Übersicht mit Kacheln und die
Mitglieder-Seiten, die Module anbieten (z. B. eigene Tickets). Team-Seiten, Übersicht mit
Bot-Kennzahlen, „Zugriff & Rollen“ und Audit-Log bleiben für sie gesperrt (403 bzw. Umleitung nach `/me`).

**Einschalten (Bot-Owner):** *Verwaltung → Zugriff & Rollen* → Server oben rechts wählen → Karte
„Mitglieder-Bereich“ → Schalter an → Speichern. Oder im Server: `[p]webcore portal on`.
Standard: auf allen Servern **aus**. Jede Änderung landet im Audit-Log.

- Zugang haben Mitglieder der Server, auf denen der Bereich an ist. Die Mitgliedschaft wird bei
  **jeder Anfrage live** geprüft – wer den Server verlässt, verliert den Zugang sofort.
- Wer auf mehreren freigeschalteten Servern ist, wechselt oben rechts; fremde Server lassen sich
  auch über `?guild=` nicht öffnen (der Versuch wird abgelehnt und protokolliert).
- **Team und Owner** sehen in der Navigation zusätzlich den Abschnitt „Mein Bereich“, sobald er auf
  einem ihrer Server aktiv ist, und können ihn auf ihren Team-Servern auch bei ausgeschaltetem
  Schalter als **Vorschau** öffnen (Button „Vorschau öffnen“ in der Karte).
- Schutz vor Missbrauch: höchstens **30 Speicher-Aktionen pro Minute** und Nutzer (danach Meldung
  „Zu viele Anfragen“, HTTP 429). Aktionen von Mitgliedern landen **nicht** im Audit-Log (sonst
  würde es geflutet) – abgelehnte Zugriffe (fremder Server, ungültiges Token, Rate-Limit) schon.
- Discord-Login mit Scope `identify` genügt; das Members-Intent wird empfohlen (sonst prüft WebCore
  die Mitgliedschaft per API-Abfrage mit 5 Minuten Cache).

## Sicherheit

- **Rollen-Rechte** (siehe oben) gelten in jedem Modus zusätzlich.
- **Zugriffsmodi** (per `[p]webcore access` umschaltbar):
  - `owner` (Standard): nur Bot-Owner und Co-Owner.
  - `admin`: zusätzlich Discord-Admins – aber **eingeschränkte Sicht**: sie sehen nur die
    Server, in denen sie Administrator sind, und keine Bot-Infrastruktur (RAM/CPU, Versionen,
    serverübergreifende Zahlen). Erfordert das **Members-Intent**, damit Mitglieder erkannt werden.
  - `allowlist`: zusätzlich die per `[p]webcore allow` freigegebenen User – mit **voller Sicht**.
- Owner und Allowlist-User haben volle Sicht (alle Server + Infrastruktur).
- Login-Sitzungen laufen nach 7 Tagen ab. Jede Anfrage prüft die Rechte neu.
- Jede Antwort trägt Sicherheits-Header (kein Einbetten in fremde Seiten, `nosniff`,
  `Referrer-Policy`, `no-store` für Seiten). HSTS setzt der Reverse-Proxy.
- Ist die `redirect_uri` eine `https://`-Adresse, wird das Sitzungscookie nur noch über HTTPS
  gesendet (`Secure`).
- `GET /healthz` antwortet ohne Login mit `ok` – für Docker-Healthchecks oder Uptime-Monitore.
- Den Port **nie direkt** ins Internet freigeben, sondern immer über einen Reverse-Proxy mit HTTPS
  (siehe nächster Abschnitt).

## Im Internet erreichbar machen (Synology NAS mit Docker)

Ziel: `https://<dein-ddns-name>:<port>` → Synology-Reverse-Proxy (HTTPS, Zertifikat) →
Bot-Container Port 42100 (HTTP, nur im Heimnetz).

```
Internet ──HTTPS :4445──► Router ──► NAS: DSM-Reverse-Proxy ──HTTP──► localhost:42100 (Red + WebCore)
```

Beispielwerte unten: DDNS-Name `matters86launcher.synology.me`, freier Port `4445`
(4443 ist schon für den Launcher belegt).

1. **Container-Port freigeben** – *Container Manager → Container → (Red-Bot) → Bearbeiten →
   Port-Einstellungen*: lokaler Port `42100` → Container-Port `42100` (TCP). Bei `docker compose`:
   `ports: ["42100:42100"]`. Läuft der Container im Netzwerkmodus `host`, entfällt das.
   WebCore muss im Container auf `0.0.0.0` lauschen (Standard, prüfen mit `[p]webcore settings`).
2. **Im Heimnetz testen:** `http://<NAS-IP>:42100/healthz` muss `ok` zeigen.
3. **Reverse-Proxy anlegen** – *Systemsteuerung → Anmeldeportal → Erweitert → Reverse Proxy →
   Erstellen*:
   - Quelle: Protokoll `HTTPS`, Hostname `matters86launcher.synology.me`, Port `4445`
     (optional „HSTS aktivieren“ – gilt dann für alle HTTPS-Dienste dieses Hostnamens).
   - Ziel: Protokoll `HTTP`, Hostname `localhost`, Port `42100`.
4. **Zertifikat zuweisen** – *Systemsteuerung → Sicherheit → Zertifikat → Einstellungen*: beim
   neuen Reverse-Proxy-Eintrag das Zertifikat für `matters86launcher.synology.me` auswählen
   (dasselbe wie für den Launcher).
5. **Router-Portweiterleitung:** extern TCP `4445` → NAS-IP Port `4445` (genau wie 4443 für den
   Launcher). Port `42100` **nicht** weiterleiten. Ist die DSM-Firewall aktiv, `4445` erlauben.
6. **Discord-Developer-Portal** → Application → *OAuth2 → Redirects*:
   `https://matters86launcher.synology.me:4445/callback` hinzufügen.
7. **Bot umstellen** (Nachricht mit dem Secret wird automatisch gelöscht):
   ```
   [p]webcore oauth <client_id> <client_secret> https://matters86launcher.synology.me:4445/callback
   [p]reload webcore
   ```
8. **Von außen testen** (Handy im Mobilfunknetz, nicht im WLAN):
   `https://matters86launcher.synology.me:4445` → Login mit Discord.
9. **Zugriff vergeben:** Grundmodus `owner` lassen und dem Team über *Verwaltung → Zugriff & Rollen*
   gezielt Seiten freigeben.

Hinweise:
- Nach Schritt 7 funktioniert der Login nur noch über die HTTPS-Adresse (Cookie `Secure`). Für
  lokale Tests ohne HTTPS vorübergehend wieder eine `http://…/callback`-Adresse setzen.
- Statt eines eigenen Ports geht auch eine Subdomain wie `dashboard.matters86launcher.synology.me`
  auf Port 443, wenn das Zertifikat die Subdomain (Wildcard) abdeckt und 443 weitergeleitet ist.
- Fehlerbild „Ungültige redirect_uri“ bei Discord: Adresse in Portal und Bot müssen **exakt**
  gleich sein (inkl. Port und `/callback`).

## Für Cog-Entwickler: eigene Seite registrieren

```python
class MeinCog(commands.Cog):
    async def cog_load(self):
        webcore = self.bot.get_cog("WebCore")
        if webcore is not None:                 # falls WebCore schon läuft
            self._register_dashboard(webcore)

    async def cog_unload(self):
        webcore = self.bot.get_cog("WebCore")
        if webcore is not None:
            webcore.unregister_owner(self)

    @commands.Cog.listener()
    async def on_webcore_ready(self, webcore):  # falls WebCore später lädt
        self._register_dashboard(webcore)

    def _register_dashboard(self, webcore):
        webcore.register_page(
            owner=self,
            slug="meincog",
            name="Mein Cog",
            icon="bi-stars",
            handler=self.dashboard_page,
        )

    async def dashboard_page(self, request):
        return {"title": "Mein Cog", "content": "<div class='card-x'>Hallo Welt</div>"}
```

Der `handler` bekommt das aiohttp-`request` und gibt ein Dict mit `title` und `content`
(HTML-String) zurück. Der Inhalt wird in das gemeinsame Layout eingebettet – nutzbare
CSS-Klassen u. a.: `card-x`, `table`, `stat`, `stat-label`, `mono`, `btn-accent`.

## UI-Kit für Cog-Seiten (`webcore/ui.py`)

Alle Dashboard-Seiten nutzen dieselben Bausteine – dadurch sehen sie gleich aus und bekommen
Reiter, Speicherleiste, Chip-Auswahl, Bestätigungsdialoge, Tabellensuche und die Handy-Ansicht
automatisch. Zugriff im Handler: `ui = request.app["webcore"].ui`.

| Baustein | Zweck |
|---|---|
| `ui.hero(icon, "", text)` | Kopfzeile der Seite: Icon + ein Satz, was die Seite macht |
| `ui.stats([(label, wert, icon, hinweis, ton)])` | Kennzahlen-Kacheln (`ton`: ok/warn/bad/info) |
| `ui.tab(key, titel, icon, inhalt, count=n)` | Reiter; mehrere hintereinander ergeben die Reiterleiste |
| `ui.month_grid(weeks, label="Monat")` | Monatsübersicht mit sieben Tagen je Woche; am Handy als Liste der belegten Tage. Tagesfelder: `day`, sicheres `body`-HTML, optional `muted` und `today`. |
| `ui.kanban(columns, label="Aufgabenboard")` | Responsive Statusspalten; jede Spalte enthält `title`, `count` und sicheres `body`-HTML. |
| `ui.card(titel, inhalt, desc=…, icon=…, actions=…)` | Karte mit Überschrift und Kurzbeschreibung |
| `ui.callout(text, tone=…)`, `ui.empty(icon, titel, text)` | Hinweisbox, leerer Zustand |
| `ui.form(action, inhalt, csrf=…, hidden={…}, savebar=True)` | Formular inkl. CSRF; `savebar` zeigt bei Änderungen „Speichern/Verwerfen“; `confirm="…"` fragt vor dem Absenden; `enctype=` für Uploads; `operate=True` markiert Tagesgeschäft (bleibt bei „Bedienen“ benutzbar) |
| `ui.grid(ui.field(label, control, help=…), cols=2)` | Formularraster mit Hilfetexten |
| `ui.switch`, `ui.switches(...)`, `ui.text_input`, `ui.number(…, unit="Sek.")`, `ui.textarea`, `ui.color_input` | Eingabefelder |
| `ui.select(name, [(wert, label[, farbe])], selected, multiple=True)` | Auswahl; `multiple` wird zur durchsuchbaren Chip-Auswahl |
| `ui.button(label, icon=…, kind="danger", confirm="Wirklich?")` | Buttons, optional mit Bestätigungsdialog |
| `ui.table(köpfe, [ui.row(...)], search=True)` | Tabelle mit Suche; auf dem Handy automatisch als Karten |

Regeln: Titel im Hero leer lassen (die Kopfzeile zeigt den Seitennamen), ein Einstellungsformular
darf mehrere Reiter umschließen (ein Speichern sendet alles), Werte in eigenem Markup mit
`html.escape` absichern. Ein kurzes Vorbild ist `example/example.py`, ein großes `tickets/dashboard.py`.

## Einstellungen über das Dashboard ändern (Formulare, POST + CSRF)

Seiten dürfen nicht nur anzeigen, sondern auch schreiben. Jede Cog-Seite ist sowohl per
**GET** als auch per **POST** unter `/cogs/<slug>` erreichbar – derselbe `handler` bekommt
beide Anfragen, unterschieden über `request.method`.

WebCore legt pro Sitzung ein **CSRF-Token** an und stellt es dem Handler unter
`request["webcore_csrf"]` bereit. Jedes Formular muss dieses Token als verstecktes Feld
`csrf_token` mitsenden – WebCore prüft es bei jedem POST zentral und lehnt fehlende/falsche
Token mit HTTP 400 ab. Nach erfolgreichem Schreiben sollte der Handler per
`return {"redirect": "/cogs/<slug>"}` umleiten (Post/Redirect/Get), damit ein Neuladen die
Aktion nicht erneut auslöst.

```python
async def dashboard_page(self, request):
    csrf = request.get("webcore_csrf", "")

    if request.method == "POST":
        form = await request.post()          # CSRF wurde bereits von WebCore geprüft
        await self.config.guild_from_id(int(form["guild_id"])).note.set(form.get("note", ""))
        return {"redirect": "/cogs/meincog?ok=1"}

    content = (
        "<form method='post' action='/cogs/meincog' class='card-x'>"
        f"<input type='hidden' name='csrf_token' value='{csrf}'>"
        "<input name='note' class='form-control'>"
        "<button class='btn-accent' type='submit'>Speichern</button>"
        "</form>"
    )
    return {"title": "Mein Cog", "content": content}
```

Nutzereingaben aus Formularen immer mit `html.escape(...)` ausgeben und Zahlen/Werte
serverseitig validieren (z. B. Channel-IDs gegen die echten Guild-Objekte prüfen).

### Sicht pro User einschränken (`visible_guilds`)

Wenn der Zugriffsmodus `admin` aktiv ist, dürfen auch Server-Admins ins Dashboard – sie
sollen aber **nur ihre eigenen Server** sehen. Damit deine Seite das respektiert, hol dir die
erlaubten Server über WebCore statt über `self.bot.guilds`:

```python
async def dashboard_page(self, request):
    webcore = self.bot.get_cog("WebCore")
    guilds = await webcore.visible_guilds(request)   # Owner/Allowlist -> alle, Admin -> nur eigene
    # Server-Dropdown / Daten nur aus `guilds` aufbauen
    ...
```

`visible_guilds(request)` liefert für Owner/Allowlist-User alle Server, sonst nur die Server, auf
denen der User für **diese Seite** mindestens *Ansehen* hat – bei **POST** mindestens
*Bearbeiten*, bzw. mindestens *Bedienen*, wenn WebCore den POST als Tagesgeschäft eingestuft hat
(`request["wc_operate"]`, siehe unten). Wer die Ziel-Guild eines Formulars gegen diese Liste prüft
(so machen es alle Cogs im Repo), bekommt die Rollen-Rechte damit automatisch. Zusätzlich lehnt
WebCore POSTs zentral ab, wenn das Feld `guild`/`guild_id` auf einen Server ohne passendes Recht zeigt.

### Weitere Helfer für Cogs

| Aufruf | Zweck |
|---|---|
| `await webcore.page_level(request, guild)` | Stufe des Users auf dieser Seite: `webcore.NONE` 0, `webcore.VIEW` 1, `webcore.OPERATE` 2, `webcore.EDIT` 3 – nie mit festen Zahlen vergleichen, besser `can_operate`/`can_edit` |
| `await webcore.can_operate(request, guild)` | Stufe ≥ Bedienen (Tagesgeschäft) – Owner/Allowlist/Server-Admin immer |
| `await webcore.can_edit(request, guild)` | Stufe Bearbeiten (Einstellungen) |
| `request.get("webcore_readonly")` / `request.get("webcore_operate")` | GET: Nur-Ansicht bzw. Bedienen-Modus der gewählten Seite/des Servers (für Oberfläche, z. B. Einstellungs-Reiter ausblenden) |
| `await webcore.has_full_scope(request)` | Owner/Allowlist? – für botweite Einstellungen |
| `await webcore.can_grant_role(request, guild, role)` | Darf der User diese Rolle automatisch vergeben lassen? (Schutz vor Selbst-Hochstufung) |

**Server-Auswahl:** WebCore hängt beim Öffnen einer Cog-Seite immer `?guild=<id>` an (zuletzt
gewählter Server). Eine Cog-Seite liest einfach `request.query.get("guild")` und braucht kein
eigenes Server-Dropdown mehr – solange `request.get("wc_switcher")` gesetzt ist, zeigt WebCore
den Wechsler in der Kopfzeile.

**Meldungen:** `?ok=<Text>` bzw. `?err=<Text>` in der Weiterleitung nach einem POST zeigt WebCore
als Toast an (Hinweisbalken mit einer Klasse `…-flash` werden dann ausgeblendet).

## Für Cog-Entwickler: Tagesgeschäft (`operate_forms`)

Damit die Stufe **Bedienen** auf deiner Seite etwas darf, markierst du beim Registrieren die
Formulare, die zum Tagesgeschäft gehören:

```python
webcore.register_page(owner=self, slug="raidhelper", name="Raidplaner", handler=self.dashboard_page,
                      icon="bi-calendar-event", operate_forms={"event_action", "repost"})
# oder mit eigener Entscheidung (data = MultiDict des POST):
webcore.register_page(..., operate_forms=lambda data: data.get("form") == "ticket" and data.get("op") in {"close", "claim"})
```

- Gemeint sind die Werte des POST-Feldes `form` (falls vorhanden, sonst `action`). Bei mehreren
  Werten müssen **alle** in der Menge stehen. Dein Handler muss nach **demselben Feld** verzweigen.
- WebCore liest die POST-Daten vorab (`await request.post()` ist gecacht – auch Uploads/multipart
  bleiben im Handler lesbar) und prüft zentral: *Bearbeiten* darf alles, *Bedienen* nur
  Tagesgeschäft (sonst Toast „Dafür brauchst du das Recht Bearbeiten“ + Audit), *Ansehen* nichts.
- Oberfläche: Bei *Bedienen* sperrt `webcore.js` alle POST-Formulare außer denen, deren
  `form`/`action`-Wert in der Liste steht (bei `action`-Buttons pro Button) oder die
  `data-wc-operate` tragen – `ui.form(..., operate=True)` setzt das. Bei einem Callable ist die
  Liste leer, dann markiere die Formulare selbst. Das ist nur Komfort: entscheidend ist die
  Server-Prüfung.
- Zusätzliche eigene Prüfungen im Handler weiter mit `can_edit`/`can_operate`, nie mit Zahlen.

**Regeln – Tagesgeschäft ist:** Aktionen an **einzelnen Einträgen/Inhalten**, z. B. Ticket
schließen/übernehmen, Event posten/neu posten/absagen, Umfrage beenden, Mitglied verwarnen,
Verwarnung zurücknehmen, FiveM-Spieler kicken/entbannen, Nachricht neu posten.

**NIE Tagesgeschäft:** Einstellungen jeder Art (Kanäle, Texte, Limits, Sprache …), Rollen-Vergabe
und -Zuordnung (Panel-/Beitritts-/Inhaber-/Belohnungsrollen), Rechte/Staff-Listen, alles, was zur
**Selbst-Hochstufung** führen kann (z. B. XP/Level setzen → Belohnungsrollen, Rollen-Panels),
**Massenaktionen** (alle löschen, alle zurücksetzen, Import) und Löschen ganzer Konfigurationen.
Im Zweifel: *Bearbeiten* verlangen.

## Für Cog-Entwickler: Mitglieder-Seiten („Mein Bereich“)

```python
def _register_dashboard(self, webcore):
    webcore.register_page(owner=self, slug="tickets", name="Tickets", handler=self.dashboard_page)
    webcore.register_member_page(
        owner=self, slug="tickets", name="Meine Tickets", handler=self.member_page,
        icon="bi-ticket-perforated", description="Deine offenen und geschlossenen Tickets.",
    )

async def member_page(self, request):
    guild = request["wc_member_guild"]      # discord.Guild (gewählter Server)
    member = request["wc_member"]           # discord.Member des angemeldeten Users auf diesem Server
    csrf = request["webcore_csrf"]
    ui = request.app["webcore"].ui
    if request.method == "POST":            # CSRF + Rate-Limit schon geprüft
        form = await request.post()
        ...                                  # nur Daten von `member` ändern!
        return {"redirect": f"/me/tickets?guild={guild.id}&ok=Gespeichert"}
    return {"title": "Meine Tickets", "content": ui.card("Offen", "…")}
```

| API | Zweck |
|---|---|
| `register_member_page(owner, slug, name, handler, icon="bi-grid", description="")` | Seite unter `/me/<slug>` (GET + POST); Kachel auf `/me` mit Icon, Name, Beschreibung |
| `request["wc_member_guild"]` / `request["wc_member"]` / `request["webcore_csrf"]` | vor dem Handler gesetzt: Server, eigenes `discord.Member`, CSRF-Token |
| `await webcore.portal_guilds(request)` | Server, die der User in „Mein Bereich“ wählen darf |
| `await webcore.member_context(request)` | `(guild, member)` oder `None` (auch außerhalb von `/me/<slug>` nutzbar) |
| `unregister_owner(owner)` | entfernt auch Mitglieder-Seiten und öffentliche APIs |

- Handler-Rückgabe wie bei Cog-Seiten: `{"title", "content"}`, `{"redirect": url}` oder eine `web.Response`.
- Server-Auswahl: `?guild=<id>` (WebCore hängt ihn an und zeigt den Wechsler). Bei POST zählt das Feld
  `guild`/`guild_id`, sonst `?guild=` – immer gegen die erlaubten Server geprüft.
- Jedes Formular sendet `csrf_token` mit (z. B. über `ui.form(..., csrf=request["webcore_csrf"])`).
- Fehler im Handler zeigen Mitgliedern nur eine neutrale Meldung (Details im Bot-Log).

**Regeln (Pflicht):**
1. **Nur eigene Daten** des Mitglieds anzeigen und ändern – immer über `request["wc_member"].id` filtern,
   nie über IDs aus Formular/URL (sonst kann man fremde Tickets/Profile abrufen).
2. **Jede Aktion serverseitig prüfen** wie der entsprechende Discord-Button (Cooldowns, Limits,
   „darf dieses Mitglied das überhaupt“ – z. B. Ticket nur schließen, wenn es sein eigenes ist).
3. Keine Team-Informationen (interne Notizen, Logs, andere Mitglieder) ausgeben; Werte mit `html.escape`.
4. `visible_guilds`/`page_level` gelten hier nicht (liefern im Mitglieder-Bereich `[]` bzw. 0) –
   `portal_guilds`/`member_context` verwenden.

## Für Cog-Entwickler: öffentliche API (Launcher/Websites)

```python
from aiohttp import web

def _register_dashboard(self, webcore):
    webcore.register_public_api(owner=self, slug="serverstatus", handler=self.public_status)

async def public_status(self, request):
    tail = request.match_info.get("tail", "")   # /api/public/serverstatus/<tail>
    return web.json_response({"online": 42, "tail": tail})
```

- Erreichbar unter `GET /api/public/<slug>` und `GET /api/public/<slug>/<beliebiger/rest>` –
  **ohne Login und ohne Sitzung** (es wird kein Cookie gelesen oder gesetzt).
- WebCore setzt `Access-Control-Allow-Origin: *` (nur GET/OPTIONS, Preflight wird beantwortet) und
  `Cache-Control: public, max-age=60` (ein eigener `Cache-Control`-Header des Handlers hat Vorrang).
- Rate-Limit: **60 Anfragen pro Minute und IP** (danach `429` mit `Retry-After`).
- Fehler im Handler → `500` mit `{"error": "internal_error"}` (kein Stacktrace, Details im Bot-Log);
  unbekannter slug → `404` `{"error": "not_found"}`. `web.HTTPNotFound()` usw. im Handler werden als
  JSON-Fehler mit passendem Status ausgeliefert.
- Nur **öffentliche** Daten ausliefern (keine Nutzer-IDs, Tokens, internen Notizen).
- Hinter einem Reverse-Proxy: Die Client-IP für das Rate-Limit kommt aus `X-Forwarded-For`, aber nur,
  wenn die Verbindung von `127.0.0.1`/`::1` oder aus einem privaten Netz (z. B. Docker, Synology-Proxy)
  kommt; sonst zählt die direkte Gegenstelle (gefälschte Header aus dem Internet wirken nicht).

## Einfacher navigieren und bearbeiten

Die Modulsuche filtert die freigegebenen Module. Mit dem Stern speicherst du persönliche Favoriten für dieses Browserprofil und dieses Dashboard-Konto; Rechte werden weiterhin serverseitig geprüft.

Neue UI-Helfer: `ui.disclosure(...)` für erweiterte Optionen, `ui.conditional(...)` für auswahlabhängige Felder und `ui.member_picker(...)` für eindeutige Mitgliedersuche mit Avatarvorschau. Live-Vorschauen senden nur freigegebene Felder per POST mit CSRF-Schutz und speichern oder veröffentlichen nichts. Formularentwürfe bleiben höchstens eine Stunde im Speicher und sind nach Sitzung, Server und Formular getrennt.
