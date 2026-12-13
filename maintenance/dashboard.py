"""Deutsches WebCore-Dashboard; alle Massenaktionen erfordern Bearbeiten.

GET und Vorschau lesen ausschließlich. Die tatsächliche Berechtigungsplanung,
Serialisierung und Wiederherstellung liegen im Cog, auch für Dashboard-Aktionen.
"""
from __future__ import annotations

import html
import hashlib
import json
import re
from datetime import datetime, timezone
from urllib.parse import urlencode
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from aiohttp import web

BASE = "/cogs/maintenance"
TITLE = "Wartungsmodus"
ZONE = "Europe/Berlin"
MODES = {"readonly": "Nur lesen", "hidden": "Verbergen"}
PHASES = {
    "idle": ("Inaktiv", "muted"),
    "scheduled": ("Geplant", "info"),
    "activating": ("Wird aktiviert", "warn"),
    "active": ("Aktiv", "warn"),
    "recovering": ("Wird wiederhergestellt", "info"),
}
EVENTS = {
    "start": "Start angefordert", "started": "Wartung gestartet", "active": "Wartung aktiv",
    "schedule": "Wartung geplant", "scheduled": "Wartung geplant", "extend": "Dauer geändert",
    "extended": "Dauer geändert", "stop": "Beenden angefordert", "stopped": "Wartung beendet",
    "end": "Wartung beendet", "restored": "Wiederhergestellt", "cancel": "Planung abgebrochen",
    "cancelled": "Planung abgebrochen", "error": "Fehler", "recovery": "Wiederherstellung",
}


def _esc(value):
    return html.escape(str(value)) if value is not None else ""


def _message(value):
    """Standard-Kit-Klasse bricht auch lange Fehler-/Kanalnamen sicher um."""
    return f"<div class='wc-msg'>{_esc(value)}</div>"


def _actor(guild, actor_id):
    raw = str(actor_id or "")
    member = guild.get_member(int(raw)) if raw.isascii() and raw.isdigit() else None
    return f"{member.display_name} ({raw})" if member is not None else raw or "—"


def _go(gid=None, *, tab="status", ok=None, err=None):
    params = {"tab": tab}
    if gid is not None:
        params["guild"] = gid
    if ok:
        params["ok"] = str(ok)[:500]
    if err:
        params["err"] = str(err)[:500]
    return {"redirect": BASE + "?" + urlencode(params)}


def _minutes(raw):
    value = str(raw or "0").strip()
    if not value.isascii() or not value.isdigit() or not 0 <= int(value) <= 525600:
        raise ValueError("Die Dauer muss zwischen 0 und 525600 ganzen Minuten liegen.")
    return int(value)


def parse_start(raw):
    """Berlin-Ortszeit ohne Raten bei einer Sommer-/Winterzeitumstellung."""
    value = str(raw or "").strip()
    if len(value) > 64 or not re.search(r"(?:T|\s)\d{2}:\d{2}", value):
        raise ValueError("Bitte Beginn mit Datum und Uhrzeit angeben.")
    try:
        local = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("Bitte den Beginn als JJJJ-MM-TT HH:MM eingeben; optional mit UTC-Offset.") from None
    if not 2000 <= local.year <= 2100:
        raise ValueError("Bitte ein Datum zwischen 2000 und 2100 wählen.")
    if local.tzinfo is not None:
        return int(local.timestamp())
    try:
        zone = ZoneInfo(ZONE)
    except ZoneInfoNotFoundError:
        raise ValueError("Die Zeitzonendaten für Europe/Berlin fehlen. Bitte tzdata installieren.") from None
    candidates = set()
    for fold in (0, 1):
        aware = local.replace(tzinfo=zone, fold=fold)
        back = aware.astimezone(timezone.utc).astimezone(zone)
        if back.replace(tzinfo=None) == local:
            candidates.add(int(aware.timestamp()))
    if not candidates:
        raise ValueError("Diese Uhrzeit existiert wegen der Zeitumstellung nicht. Bitte eine andere Uhrzeit wählen.")
    if len(candidates) != 1:
        raise ValueError("Diese Uhrzeit kommt wegen der Zeitumstellung zweimal vor. Bitte einen UTC-Offset angeben, z. B. +02:00 oder +01:00.")
    return candidates.pop()


def _date(value, *, empty="—"):
    if not value:
        return empty
    try:
        return datetime.fromtimestamp(float(value), ZoneInfo(ZONE)).strftime("%d.%m.%Y %H:%M %Z (UTC%z)")
    except (ValueError, TypeError, OverflowError, OSError, ZoneInfoNotFoundError):
        return "—"


def _ids(form, name, objects):
    raw_values = form.getall(name, []) if hasattr(form, "getall") else form.get(name, [])
    if isinstance(raw_values, str):
        raw_values = [raw_values]
    allowed = {obj.id for obj in objects}
    ids = []
    for raw in raw_values:
        value = str(raw).strip()
        if not value:
            continue
        if not value.isascii() or not value.isdigit() or int(value) not in allowed:
            raise ValueError("Eine ausgewählte Rolle, Kategorie oder ein Kanal gehört nicht zu diesem Server.")
        if int(value) not in ids:
            ids.append(int(value))
    return ids


def _channel_id(form, name, channels):
    ids = _ids(form, name, channels)
    if len(ids) > 1:
        raise ValueError("Bitte genau einen Kanal auswählen.")
    return ids[0] if ids else None


def _channels(guild):
    return list({c.id: c for c in [*guild.channels, *getattr(guild, "threads", [])]}.values())


def _progress(runtime):
    journal = runtime.get("journal") or {}
    records = list(journal.values()) if isinstance(journal, dict) else []
    total = len(records)
    phase = runtime.get("phase") or "idle"
    if phase == "recovering":
        done = sum(1 for rec in records if rec.get("status") in {"restored", "skipped"})
    else:
        done = sum(1 for rec in records if rec.get("status") == "applied")
    revision = hashlib.sha256(json.dumps([runtime.get("last_error") or "", runtime.get("warnings") or []],
                                        ensure_ascii=False).encode()).hexdigest()
    return {"phase": phase, "label": PHASES.get(phase, (phase, "muted"))[0], "revision": revision,
            "done": done, "total": total, "percent": int(done * 100 / total) if total else 0,
            "remaining": total - done,
            "errors": sum(bool(rec.get("error")) for rec in records),
            "last_error": str(runtime.get("last_error") or ""),
            "ends_at": runtime.get("ends_at") or 0, "scheduled_at": runtime.get("scheduled_at") or 0}


async def dashboard_handler(cog, request):
    wc = request.app["webcore"]
    guilds = await wc.visible_guilds(request)
    by_id = {guild.id: guild for guild in guilds}
    if request.method == "POST":
        form = await request.post()
        raw = str(form.get("guild") or form.get("guild_id") or "")
        guild = by_id.get(int(raw)) if raw.isascii() and raw.isdigit() else None
        if guild is None:
            return _go(err="Kein Bearbeitungsrecht auf diesem Server.")
        if not await wc.can_edit(request, guild):
            return _go(guild.id, err="Für Wartungsaktionen brauchst du das Recht Bearbeiten.")
        # WebCore kontrolliert CSRF zentral; auch ein direkter Handler-Aufruf bleibt sicher.
        token = request.get("webcore_csrf")
        if not token or form.get("csrf_token") != token:
            raise web.HTTPBadRequest(text="Ungültiges oder fehlendes CSRF-Token.")
        return await _post(cog, request, wc, guild, form)

    raw = str(request.query.get("guild") or "")
    guild = by_id.get(int(raw)) if raw.isascii() and raw.isdigit() else (guilds[0] if not raw and guilds else None)
    if guild is None:
        if request.query.get("status") == "json":
            raise web.HTTPForbidden(text="Kein Zugriff auf diesen Server.")
        return {"title": TITLE, "content": wc.ui.card(body=wc.ui.empty("bi-hdd-network", "Keine Server verfügbar."))}
    snapshot = await cog.snapshot(guild)
    settings, runtime = snapshot.get("settings") or {}, snapshot.get("runtime") or {}
    if request.query.get("status") == "json":
        return web.json_response(_progress(runtime), headers={"Cache-Control": "private, no-store"})
    return {"title": TITLE, "content": await _page(cog, request, wc, guild, guilds, settings, runtime)}


async def _post(cog, request, wc, guild, form):
    action = str(form.get("form") or "")
    user = request.get("user") or await wc.current_user(request) or {}
    actor_id = int(user.get("id") or 0)
    tab = "einstellungen" if action == "settings" else "starten" if action in {"start", "schedule"} else "status"
    try:
        if action == "settings":
            mode = str(form.get("mode") or "")
            if mode not in MODES:
                raise ValueError("Bitte einen gültigen Wartungsmodus wählen.")
            await cog.save_settings(
                guild, mode=mode,
                notice_channel_id=_channel_id(form, "notice_channel_id", guild.text_channels),
                staff_role_ids=_ids(form, "staff_role_ids", [r for r in guild.roles if r.id != guild.id and not getattr(r, "managed", False)]),
                included_category_ids=_ids(form, "included_category_ids", guild.categories),
                excluded_channel_ids=_ids(form, "excluded_channel_ids", guild.channels),
                log_channel_id=_channel_id(form, "log_channel_id", guild.text_channels),
                mention_everyone=bool(form.get("mention_everyone")),
                announce_end=bool(form.get("announce_end")), lock_voice=bool(form.get("lock_voice")),
            )
            return _go(guild.id, tab=tab, ok="Wartungseinstellungen gespeichert. Vor dem Start eine neue Vorschau prüfen.")
        if action in {"start", "schedule"}:
            expected_hash = str(form.get("hash") or "").strip()
            if not expected_hash or len(expected_hash) > 256:
                raise ValueError("Bitte zuerst eine aktuelle Vorschau erstellen und prüfen.")
            reason = str(form.get("reason") or "").strip()
            if len(reason) > 1000:
                raise ValueError("Der Grund darf höchstens 1000 Zeichen lang sein.")
            args = {"reason": reason, "duration_minutes": _minutes(form.get("duration_minutes")),
                    "actor_id": actor_id, "expected_hash": expected_hash}
            if action == "schedule":
                starts_at = parse_start(form.get("starts_at"))
                now = cog._now()
                if not now < starts_at <= now + 366 * 86400:
                    raise ValueError("Der Beginn muss in der Zukunft und höchstens 366 Tage entfernt liegen.")
                await cog.schedule(guild, starts_at=starts_at, **args)
                return _go(guild.id, ok="Wartung geplant. Beim Beginn werden die Kanalrechte erneut geprüft.")
            await cog.start(guild, **args)
            return _go(guild.id, ok="Wartung wird aktiviert. Fortschritt und Fehler stehen im Status.")
        if action == "stop":
            await cog.stop(guild, actor_id=actor_id)
            return _go(guild.id, ok="Beenden angefordert. Geplante Wartungen werden abgesagt; geänderte Rechte werden wiederhergestellt.")
        if action == "extend":
            await cog.extend(guild, minutes=_minutes(form.get("minutes")), actor_id=actor_id)
            return _go(guild.id, ok="Wartungsdauer geändert.")
        raise ValueError("Unbekannte Aktion.")
    except ValueError as exc:
        return _go(guild.id, tab=tab, err=str(exc))


async def _page(cog, request, wc, guild, guilds, settings, runtime):
    ui = wc.ui
    csrf = request.get("webcore_csrf", "")
    edit = await wc.can_edit(request, guild)
    phase = runtime.get("phase") or "idle"
    label, tone = PHASES.get(phase, (phase, "muted"))
    stat_label = "Rücksetzen" if phase == "recovering" else label
    out = ui.hero("bi-cone-striped", "", f"Wartung für <b>{_esc(guild.name)}</b>: Kanalrechte gezielt einschränken und anschließend wiederherstellen.")
    if not request.get("wc_switcher") and len(guilds) > 1:
        out += ui.form(BASE, ui.field("Server", ui.select("guild", [(g.id, g.name) for g in guilds], guild.id, autosubmit=True)),
                       csrf=csrf, method="get")
    out += ui.stats([
        ("Status", stat_label, "bi-activity", None, tone),
        ("Modus", MODES.get(runtime.get("mode") if phase != "idle" else settings.get("mode"), "Nur lesen"), "bi-shield-lock", None, None),
        ("Beginn", _date(runtime.get("scheduled_at") if phase == "scheduled" else runtime.get("started_at")), "bi-calendar-event", ZONE, None),
        ("Ende", _date(runtime.get("ends_at"), empty="Unbegrenzt" if phase in {"active", "activating"} else "—"), "bi-clock", None, None),
    ])
    if not edit:
        out += ui.callout("Du kannst Status und Vorschau ansehen. Einstellungen und Wartungsaktionen benötigen <b>Bearbeiten</b>.", tone="info")
    out += ui.tab("status", "Status", "bi-activity", _status(ui, csrf, guild, runtime, edit))
    out += ui.tab("starten", "Vorschau & Start", "bi-eye", await _start_tab(cog, request, ui, guild, settings, runtime, edit))
    out += ui.tab("einstellungen", "Einstellungen", "bi-sliders", _settings(ui, csrf, guild, settings, phase, edit))
    history = runtime.get("history") or []
    out += ui.tab("verlauf", "Verlauf", "bi-clock-history", _history(ui, guild, history), count=len(history) or None)
    return out


def _status(ui, csrf, guild, runtime, edit):
    phase = runtime.get("phase") or "idle"
    progress = _progress(runtime)
    out = "<dl class='wc-kv'>"
    for label, value in (("Grund", runtime.get("reason") or "—"), ("Ausgelöst von", _actor(guild, runtime.get("actor_id"))),
                         ("Geplanter Beginn", _date(runtime.get("scheduled_at"))),
                         ("Aktiv seit", _date(runtime.get("started_at"))),
                         ("Ende", _date(runtime.get("ends_at"), empty="Unbegrenzt" if phase == "active" else "—"))):
        out += f"<dt>{_esc(label)}</dt><dd>{_message(value)}</dd>"
    out += "</dl>"
    if phase in {"activating", "recovering", "active"}:
        count_label = "Verbleibend" if phase == "recovering" else "Kanäle bearbeitet"
        count_value = progress["remaining"] if phase == "recovering" else f"{progress['done']} / {progress['total']}"
        out += ui.stats([(count_label, count_value, "bi-list-check", None, None),
                         ("Kanalfehler", progress["errors"], "bi-exclamation-triangle", None, "bad" if progress["errors"] else None)])
        out += f"<p class='wc-help' id='maintenance-live' aria-live='polite'>{_esc(progress['label'])}: {_esc(count_value)} Kanäle</p>"
    out += ui.actions(ui.button("Status aktualisieren", icon="bi-arrow-clockwise", kind="ghost", href=f"{BASE}?guild={guild.id}&tab=status"))
    if runtime.get("last_error"):
        out += ui.callout(_message(runtime["last_error"]), tone="bad")
    for warning in runtime.get("warnings") or []:
        out += ui.callout(_message(warning), tone="warn")
    journal = runtime.get("journal") or {}
    rows = []
    for cid, record in journal.items():
        status = record.get("status") or "pending"
        status_label = {"pending": "Ausstehend", "applied": "Angewendet", "restored": "Wiederhergestellt", "skipped": "Übersprungen"}.get(status, status)
        rows.append(ui.row(_message(record.get("name") or cid), ui.badge(status_label, "bad" if record.get("error") else "muted"), _message(record.get("error") or "—")))
    if rows:
        out += ui.disclosure("Kanalfortschritt und Fehler", ui.table(["Kanal", "Status", "Fehler"], rows, search=len(rows) > 10, id="maintenance-progress"), expanded=bool(progress["errors"]))
    if edit and phase in {"scheduled", "activating", "active", "recovering"}:
        stop_label = "Planung absagen" if phase == "scheduled" else "Wiederherstellung erneut versuchen" if phase == "recovering" else "Wartung beenden"
        out += ui.form(BASE, ui.actions(ui.button(stop_label, icon="bi-stop-circle", kind="danger")), csrf=csrf,
                       hidden={"form": "stop", "guild": guild.id}, confirm=f"{stop_label}? Geänderte Kanalrechte werden wiederhergestellt.")
    if edit and phase == "active":
        out += ui.form(BASE, ui.grid(ui.field("Verlängern um", ui.number("minutes", 30, min=0, max=525600, unit="Minuten", step=1),
                                                      help="0 hebt das Zeitlimit auf. Bei unbegrenzter Wartung setzt eine positive Zahl ein Ende ab jetzt."))
                       + ui.actions(ui.button("Dauer ändern", icon="bi-clock-history")), csrf=csrf,
                       hidden={"form": "extend", "guild": guild.id})
    if phase == "recovering":
        out += ui.callout("Die Wiederherstellung läuft im Hintergrund. Fehler bleiben sichtbar und werden erneut versucht. Zwischenzeitliche fremde Änderungen werden geschützt.", tone="info")
    script = ""
    if phase in {"activating", "recovering", "active"}:
        # Nur lesende Statusabfragen; Nutzerdaten werden ausschließlich als Text eingesetzt.
        script = ("<script>(function(){var phase=" + repr(phase) + ";var revision='" + progress["revision"]
                  + "';var url='" + BASE + "?guild=" + str(int(guild.id))
                  + "&status=json';function tick(){fetch(url,{credentials:'same-origin',headers:{Accept:'application/json'}})"
                  ".then(function(r){if(!r.ok||r.redirected)throw Error();return r.json();}).then(function(s){"
                  "if(s.phase!==phase||s.revision!==revision){location.replace('" + BASE + "?guild=" + str(int(guild.id)) + "&tab=status');return;}"
                  "var e=document.getElementById('maintenance-live');if(e)e.textContent=s.label+': '+(s.phase==='recovering'?s.remaining+' verbleibende':s.done+' / '+s.total)+' Kanäle, '+s.errors+' Fehler';"
                  "setTimeout(tick,3000);}).catch(function(){setTimeout(tick,10000);});}setTimeout(tick,3000);})();</script>")
    return ui.card("Aktuelle Wartung", out, icon="bi-activity") + script


async def _start_tab(cog, request, ui, guild, settings, runtime, edit):
    csrf = request.get("webcore_csrf", "")
    phase = runtime.get("phase") or "idle"
    out = ui.card("Vorschau prüfen", ui.callout(
        "<b>Nur lesen</b> sperrt Schreiben, Reaktionen und neue Threads. <b>Verbergen</b> entzieht den Kanalzugriff. "
        "Bestehender Staff-Zugriff bleibt erhalten; private Kanäle werden nicht zusätzlich freigegeben. "
        "Der öffentliche Wartungskanal bleibt in beiden Modi sichtbar und erhält Lesemodus. "
        "Bereits verbundene Sprachmitglieder werden nicht getrennt. Die Einstellung „Sprachbeitritt sperren“ gilt für neue Beitritte.", tone="info")
        + ui.form(BASE, ui.actions(ui.button("Aktuelle Vorschau erstellen", icon="bi-eye")), csrf=csrf, method="get",
                  hidden={"guild": guild.id, "tab": "starten", "preview": "1"}), icon="bi-eye",
        desc=f"Die Vorschau verwendet die gespeicherten Einstellungen: {_esc(MODES.get(settings.get('mode'), 'Nur lesen'))}.")
    if request.query.get("preview") != "1":
        return out
    try:
        plan = await cog.preview(guild)
    except ValueError as exc:
        return out + ui.callout(_esc(exc), tone="bad")
    channels = plan.get("channels") or []
    errors = plan.get("errors") or []
    out += ui.stats([("Betroffene Kanäle", len(channels), "bi-hash", None, None),
                     ("Änderungen", sum(int(c.get("changes") or 0) for c in channels), "bi-shield-lock", None, None),
                     ("Blockierende Fehler", len(errors), "bi-x-octagon", None, "bad" if errors else "ok")])
    for error in errors:
        out += ui.callout(_message(error), tone="bad")
    for warning in plan.get("warnings") or []:
        out += ui.callout(_message(warning), tone="warn")
    rows = [ui.row(_message(c.get("name") or c.get("id")), _esc(c.get("kind") or "Kanal"), ">" + _esc(c.get("changes") or 0)) for c in channels]
    out += ui.card("Geplante Kanaländerungen", ui.table(["Kanal", "Typ", ">Änderungen"], rows, search=len(rows) > 10,
                   id="maintenance-preview", empty_text="Keine betroffenen Kanäle."), icon="bi-list-check")
    if phase != "idle":
        return out + ui.callout("Es besteht bereits eine Wartung oder Planung. Zum erneuten Start zuerst im Status beenden.", tone="warn")
    if errors or not plan.get("hash") or not edit:
        return out
    fields = ui.grid(
        ui.field("Grund", ui.textarea("reason", rows=3, placeholder="z. B. Server-Update"), help="Optional, höchstens 1000 Zeichen.", wide=True),
        ui.field("Dauer", ui.number("duration_minutes", 60, min=0, max=525600, step=1, unit="Minuten"),
                 help="0 = unbegrenzt. Beim Sofortstart ab Start; bei einer Planung ab geplantem Beginn, auch wenn der Start verspätet nachgeholt wird."),
        ui.field("Geplanter Beginn (Europe/Berlin)", ui.text_input("starts_at", "", placeholder="2026-12-15 20:00"),
                 help="Nur für „Wartung planen“. Bei doppelten Ortszeiten UTC-Offset angeben, z. B. 2027-10-31T02:30+01:00. Nicht existierende Ortszeiten werden abgelehnt."),
    )
    actions = ui.actions(
        ui.button("Jetzt starten", name="form", value="start", icon="bi-play-circle", kind="danger", confirm=f"Wartung jetzt auf „{guild.name}“ starten und Kanalrechte ändern?"),
        ui.button("Wartung planen", name="form", value="schedule", icon="bi-calendar-plus", confirm=f"Wartung auf „{guild.name}“ zum angegebenen Zeitpunkt planen?"),
    )
    return out + ui.card("Wartung starten oder planen", ui.form(BASE, fields + actions, csrf=csrf,
                         hidden={"guild": guild.id, "hash": plan["hash"]}), icon="bi-play-circle",
                         desc="Bei veränderten Einstellungen oder Kanalrechten ist eine neue Vorschau erforderlich. Geplante Starts werden nochmals geprüft.")


def _settings(ui, csrf, guild, settings, phase, edit):
    role_items = [(r.id, r.name) for r in guild.roles if r.id != guild.id and not getattr(r, "managed", False)]
    category_items = [(c.id, c.name) for c in guild.categories]
    channel_items = [(c.id, f"#{c.name}") for c in guild.text_channels]
    public_items = [(c.id, f"#{c.name}") for c in guild.text_channels if c.permissions_for(guild.default_role).view_channel]
    all_items = [(c.id, f"{getattr(c, 'type', 'Kanal')}: {c.name}") for c in guild.channels]
    if not edit or phase != "idle":
        def names(ids, objects):
            lookup = {str(obj.id): obj.name for obj in objects}
            return ", ".join(lookup.get(str(ident), str(ident)) for ident in ids) or "—"
        data = [("Modus", MODES.get(settings.get("mode"), "Nur lesen")),
                ("Staff-Rollen", names(settings.get("staff_role_ids") or [], guild.roles)),
                ("Einbezogene Kategorien", names(settings.get("included_category_ids") or [], guild.categories) if settings.get("included_category_ids") else "Alle Kategorien und Kanäle ohne Kategorie"),
                ("Ausgenommene Kanäle/Kategorien", names(settings.get("excluded_channel_ids") or [], _channels(guild))),
                ("Hinweiskanal", names([settings["notice_channel_id"]], _channels(guild)) if settings.get("notice_channel_id") else "—"),
                ("Protokollkanal", names([settings["log_channel_id"]], _channels(guild)) if settings.get("log_channel_id") else "—"),
                ("@everyone beim Start", "Ja" if settings.get("mention_everyone") else "Nein"),
                ("Ende ankündigen", "Ja" if settings.get("announce_end", True) else "Nein"),
                ("Sprachbeitritt sperren", "Ja" if settings.get("lock_voice", True) else "Nein")]
        body = "<dl class='wc-kv'>" + "".join(f"<dt>{_esc(label)}</dt><dd>{_message(value)}</dd>" for label, value in data) + "</dl>"
        if phase != "idle":
            body += ui.callout("Einstellungen lassen sich ändern, sobald die Wartung vollständig beendet oder die Planung abgesagt ist.", tone="info")
        return ui.card("Gespeicherte Einstellungen", body, icon="bi-sliders")
    body = ui.grid(
        ui.field("Modus", ui.select("mode", list(MODES.items()), settings.get("mode") or "readonly")),
        ui.field("Öffentlicher Wartungskanal", ui.select("notice_channel_id", public_items, settings.get("notice_channel_id"),
                 none_label="— öffentlichen Wartungskanal wählen —", attrs={"required": True}),
                 help="Pflicht: öffentlicher Textkanal für Beginn und Ende. Bleibt in beiden Modi sichtbar und erhält Lesemodus."),
        ui.field("Staff-Rollen", ui.select("staff_role_ids", role_items, settings.get("staff_role_ids") or [], multiple=True),
                 help="Bestehenden Zugriff erhalten. Die Rollen erhalten keinen zusätzlichen Zugriff auf private Kanäle.", wide=True),
        ui.field("Einbezogene Kategorien", ui.select("included_category_ids", category_items, settings.get("included_category_ids") or [], multiple=True),
                 help="Leer = alle Kategorien und Kanäle ohne Kategorie.", wide=True),
        ui.field("Ausnahmen: Kanäle und Kategorien", ui.select("excluded_channel_ids", all_items, settings.get("excluded_channel_ids") or [], multiple=True),
                 help="Eine ausgenommene Kategorie nimmt auch ihre Kanäle aus. Threads folgen ihrem übergeordneten Kanal; der Wartungskanal bleibt immer einbezogen.", wide=True),
        ui.field("Protokollkanal", ui.select("log_channel_id", channel_items, settings.get("log_channel_id"), none_label="— kein Protokoll —")),
        ui.field("Ankündigungen und Sprache", ui.switches(
            ui.switch("mention_everyone", "@everyone einmal beim Beginn erwähnen", settings.get("mention_everyone", False)),
            ui.switch("announce_end", "Wartungsende ankündigen", settings.get("announce_end", True)),
            ui.switch("lock_voice", "Sprachbeitritt sperren", settings.get("lock_voice", True), desc="Bereits verbundene Mitglieder bleiben im Sprachkanal.")), wide=True),
    )
    return ui.card("Wartungseinstellungen", ui.form(BASE, body + ui.save_row(), csrf=csrf,
                   hidden={"form": "settings", "guild": guild.id}, savebar=True), icon="bi-sliders")


def _history(ui, guild, history):
    rows = []
    for entry in reversed(history):
        if not isinstance(entry, dict):
            rows.append(ui.row("—", "—", _message(entry), "—"))
            continue
        event = str(entry.get("event") or entry.get("action") or entry.get("phase") or "Wartung")
        details = str(entry.get("reason") or entry.get("message") or "")
        if entry.get("error"):
            details += (" · " if details else "") + str(entry["error"])
        rows.append(ui.row(_esc(_date(entry.get("at") or entry.get("timestamp") or entry.get("started_at"))),
                           _message(EVENTS.get(event, event)), _message(details or "—"), _message(_actor(guild, entry.get("actor_id")))))
    return ui.card("Wartungsverlauf", ui.table(["Zeit (Europe/Berlin)", "Aktion", "Details", "Ausgelöst von"], rows,
                   id="maintenance-history", search=len(rows) > 8, empty_text="Noch keine Wartungsaktionen."), icon="bi-clock-history")
