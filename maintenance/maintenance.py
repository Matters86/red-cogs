"""Serverbezogene Wartung mit dauerhaftem Änderungsjournal und WebCore-Bedienung."""
from __future__ import annotations

import asyncio
import copy
import logging
import time

import discord
from redbot.core import Config, commands

from . import permissions as P
from . import channels as C

log = logging.getLogger("red.red-cogs.maintenance")
DEFAULTS = dict(mode="readonly", notice_channel_id=None, staff_role_ids=[],
                included_category_ids=[], excluded_channel_ids=[], log_channel_id=None,
                mention_everyone=False, announce_end=True, lock_voice=True)
MAX_MINUTES = 525600
HISTORY_LIMIT = 100


def fresh_state():
    return dict(phase="idle", mode="readonly", reason="", actor_id=0,
                started_at=0, ends_at=0, scheduled_at=0, duration_minutes=0,
                journal={}, history=[], warnings=[], last_error="", notice_message_id=None)


def valid_int(value, label, *, low=0, high=MAX_MINUTES):
    raw = str(value).strip()
    if isinstance(value, bool) or not raw.isascii() or not raw.isdigit():
        raise ValueError(f"{label}: Bitte eine ganze Zahl zwischen {low} und {high} eingeben.")
    number = int(value)
    if not low <= number <= high:
        raise ValueError(f"{label}: Erlaubt sind {low} bis {high}.")
    return number


class Maintenance(commands.Cog):
    """Wartung gezielt für einen Discord-Server starten, planen und sicher beenden."""

    def __init__(self, bot):
        self.bot = bot
        self.config = Config.get_conf(self, identifier=765482091637, force_registration=True)
        self.config.register_guild(**DEFAULTS)
        # Laufzeitdaten niemals in portable WebCore-Einstellungsbackups aufnehmen.
        self.config.init_custom("RUNTIME", 1)
        self.config.register_custom("RUNTIME", state=fresh_state())
        self._locks = {}
        self._operation_locks = {}
        self._jobs = {}
        self._phases = {}
        self._task = None
        self._unloading = False

    def _now(self):
        return time.time()

    def _lock(self, guild_id):
        return self._locks.setdefault(int(guild_id), asyncio.Lock())

    def operation_lock(self, guild_id):
        """Gemeinsamer Startschutz mit ServerLayout, vor dem eigenen Guild-Lock halten."""
        return self._operation_locks.setdefault(int(guild_id), asyncio.Lock())

    def busy(self, guild_id):
        return self._phases.get(int(guild_id)) in {"activating", "active", "recovering"}

    async def _state(self, guild):
        value = await self.config.custom("RUNTIME", str(guild.id)).state()
        return {**fresh_state(), **value}

    async def _save(self, guild, state):
        await self.config.custom("RUNTIME", str(guild.id)).state.set(state)
        self._phases[guild.id] = state["phase"]

    async def snapshot(self, guild):
        return {"settings": await self.config.guild(guild).all(), "runtime": await self._state(guild)}

    def _event(self, state, event, *, actor_id=0, reason=""):
        history = state.setdefault("history", [])
        history.append(dict(at=int(self._now()), event=event, actor_id=int(actor_id or 0), reason=str(reason)[:1000]))
        state["history"] = history[-HISTORY_LIMIT:]

    @staticmethod
    def _warning(state, text):
        if text not in state.setdefault("warnings", []):
            state["warnings"].append(text)
            state["warnings"] = state["warnings"][-100:]

    async def save_settings(self, guild, **values):
        if set(values) - set(DEFAULTS):
            raise ValueError("Unbekannte Wartungseinstellung.")
        async with self._lock(guild.id):
            state = await self._state(guild)
            if state["phase"] != "idle":
                raise ValueError("Bitte die laufende oder geplante Wartung zuerst beenden, bevor du Einstellungen änderst.")
            settings = {**await self.config.guild(guild).all(), **values}
            if settings["mode"] not in {"readonly", "hidden"}:
                raise ValueError("Bitte Lesemodus oder Vollwartung auswählen.")
            for key in ("mention_everyone", "announce_end", "lock_voice"):
                if type(settings[key]) is not bool:
                    raise ValueError("Schalter müssen ein- oder ausgeschaltet sein.")
            for key in ("staff_role_ids", "included_category_ids", "excluded_channel_ids"):
                if not isinstance(settings[key], list) or len(settings[key]) > 500:
                    raise ValueError("Bitte gültige Rollen oder Kanäle auswählen (höchstens 500).")
                settings[key] = sorted({valid_int(v, "Auswahl", low=1, high=2**64-1) for v in settings[key]})
            for rid in settings["staff_role_ids"]:
                role = guild.get_role(rid)
                if role is None or role.is_default() or getattr(role, "managed", False):
                    raise ValueError("Bitte eine normale Teamrolle dieses Servers auswählen; @everyone ist keine Ausnahme.")
            for cid in settings["included_category_ids"]:
                if not isinstance(guild.get_channel(cid), discord.CategoryChannel):
                    raise ValueError("Bitte nur Kategorien dieses Servers als betroffene Bereiche auswählen.")
            for cid in settings["excluded_channel_ids"]:
                channel = guild.get_channel(cid)
                if channel is None or isinstance(channel, discord.Thread):
                    raise ValueError("Bitte nur Kanäle oder Kategorien dieses Servers als Ausnahmen auswählen.")
            for key in ("notice_channel_id", "log_channel_id"):
                raw = settings[key]
                if raw in (None, "", 0, "0"):
                    settings[key] = None
                    continue
                cid = valid_int(raw, "Kanal", low=1, high=2**64-1)
                channel = guild.get_channel(cid)
                if not isinstance(channel, discord.TextChannel):
                    raise ValueError("Hinweise und Protokoll benötigen Textkanäle dieses Servers.")
                settings[key] = cid
            errors = self._settings_errors(guild, settings)
            if errors:
                raise ValueError(errors[0])
            await self.config.guild(guild).set(settings)

    def _settings_errors(self, guild, settings):
        errors = []
        if settings.get("mode") not in ("readonly", "hidden"):
            errors.append("Bitte einen gültigen Wartungsmodus in den Einstellungen speichern.")
        for key in ("staff_role_ids", "included_category_ids", "excluded_channel_ids"):
            values = settings.get(key)
            if not isinstance(values, list) or len(values) > 500 or any(type(v) is not int or not 0 < v < 2**64 for v in values):
                errors.append("Importierte Rollen- oder Kanalauswahlen sind ungültig. Bitte die Einstellungen neu speichern.")
        for key in ("notice_channel_id", "log_channel_id"):
            value = settings.get(key)
            if value is not None and (type(value) is not int or not 0 < value < 2**64):
                errors.append("Importierte Kanaleinstellungen sind ungültig. Bitte die Einstellungen neu speichern.")
        if any(type(settings.get(key)) is not bool for key in ("mention_everyone", "announce_end", "lock_voice")):
            errors.append("Importierte Schalter sind ungültig. Bitte die Einstellungen neu speichern.")
        if errors:
            return errors
        notice = guild.get_channel(int(settings.get("notice_channel_id") or 0))
        if not isinstance(notice, discord.TextChannel):
            errors.append("Bitte zuerst einen öffentlichen Wartungskanal in den Einstellungen auswählen.")
        elif guild.me is None:
            errors.append("Der Bot ist noch nicht mit diesem Server verbunden.")
        else:
            perms = notice.permissions_for(guild.me)
            if not all(getattr(perms, name, False) for name in
                       ("view_channel", "send_messages", "embed_links", "read_message_history")):
                errors.append("Im Wartungskanal braucht der Bot Kanal ansehen, Nachrichten senden, Links einbetten und Nachrichtenverlauf lesen.")
            if not notice.permissions_for(guild.default_role).view_channel:
                errors.append("Der Wartungskanal muss für @everyone sichtbar sein; private Kanäle werden nicht öffentlich gemacht.")
            if settings.get("mention_everyone") and not getattr(perms, "mention_everyone", False):
                errors.append("Für die Ankündigung mit @everyone fehlt dem Bot im Wartungskanal das Erwähnungsrecht.")
        for rid in settings.get("staff_role_ids") or []:
            role = guild.get_role(int(rid))
            if role is None or role.is_default():
                errors.append("Eine eingestellte Teamrolle existiert nicht mehr. Bitte die Einstellungen prüfen.")
        return errors

    async def _channels(self, guild):
        # Aktuelle REST-Daten statt eventuell verzögerter Gateway-Kanalrechte verwenden.
        return await C.fetch_channels(guild)

    async def _ensure_members(self, guild, settings):
        if not settings.get("staff_role_ids") or getattr(guild, "chunked", True):
            return
        if not getattr(getattr(self.bot, "intents", None), "members", False):
            raise ValueError("Teamrollen benötigen den Server Members Intent und eine vollständig geladene Mitgliederliste.")
        await guild.chunk(cache=True)
        if not guild.chunked:
            raise ValueError("Die Mitgliederliste ist noch unvollständig. Bitte gleich erneut prüfen.")

    async def _plan(self, guild, settings):
        errors = self._settings_errors(guild, settings)
        warnings = []
        records, rows = {}, []
        if errors:
            return dict(mode=settings.get("mode"), channels=[], errors=errors, warnings=warnings, hash="", _journal={})
        try:
            await self._ensure_members(guild, settings)
            channels, unsupported = await self._channels(guild)
        except (discord.HTTPException, discord.InvalidData, asyncio.TimeoutError, ValueError) as exc:
            message = str(exc) if isinstance(exc, ValueError) else "Discord konnte die Kanäle oder Mitglieder nicht vollständig laden. Bitte erneut prüfen."
            return dict(mode=settings["mode"], channels=[], errors=[message], warnings=[], hash="", _journal={})
        extra_errors, extra_warnings = C.limitations(unsupported, settings)
        errors.extend(extra_errors)
        warnings.extend(extra_warnings)
        for channel in sorted(channels, key=lambda ch: ch.id):
            if not P.selected(channel, settings):
                continue
            me = channel.permissions_for(guild.me)
            if not me.manage_channels or not me.manage_roles:
                errors.append(f"{channel.name}: Dem Bot fehlen Kanäle verwalten oder Berechtigungen verwalten.")
                continue
            final, record = P.plan_channel(channel, settings, owner_ids=getattr(self.bot, "owner_ids", set()))
            if len(final) > P.MAX_OVERWRITES:
                errors.append(f"{channel.name}: Die Wartungsausnahmen würden das Limit von 100 Kanal-Berechtigungseinträgen überschreiten.")
                continue
            if record["changes"]:
                records[str(channel.id)] = record
            rows.append(dict(id=channel.id, name=channel.name, kind=P.channel_kind(channel),
                             changes=sum(len(c["flags"]) for c in record["changes"].values())))
            if isinstance(channel, (discord.VoiceChannel, discord.StageChannel)) and channel.members:
                warnings.append(f"{channel.name}: Bereits verbundene Personen werden nicht aus dem Sprachkanal getrennt.")
        if not rows:
            errors.append("Keine passenden Kanäle gefunden. Bitte Kategorien und Ausnahmen prüfen.")
        warnings.append("Serverinhaber und Administratoren behalten Zugriff. Team-Ausnahmen erhalten ausschließlich bisherige Kanalrechte.")
        payload = dict(settings=settings, records=records, unsupported=[vars(channel) for channel in unsupported],
                       members=[(m.id, [r.id for r in m.roles]) for m in guild.members
                                if P.staff_member(m, settings, getattr(self.bot, "owner_ids", set()))])
        return dict(mode=settings["mode"], channels=rows, errors=errors, warnings=warnings,
                    hash=P.digest(payload), _journal=records)

    async def preview(self, guild, *, mode=None):
        settings = await self.config.guild(guild).all()
        if mode is not None:
            if mode not in {"readonly", "hidden"}:
                raise ValueError("Bitte Lesemodus oder Vollwartung auswählen.")
            settings["mode"] = mode
        plan = await self._plan(guild, settings)
        return {key: value for key, value in plan.items() if not key.startswith("_")}

    @staticmethod
    def _request(reason, duration_minutes):
        if not isinstance(reason, str) or len(reason.strip()) > 1000:
            raise ValueError("Der Wartungsgrund darf höchstens 1000 Zeichen enthalten.")
        return reason.strip() or "Wir führen Wartungsarbeiten durch.", valid_int(duration_minutes, "Dauer")

    async def _layout_available(self, guild):
        layout = self.bot.get_cog("ServerLayout")
        if layout is not None and layout.running(guild.id):
            raise ValueError("Es wird gerade ein Server-Layout geladen. Bitte erst diesen Vorgang abschließen lassen.")

    def _server_departed(self, guild):
        webcore = self.bot.get_cog("WebCore")
        departed = getattr(webcore, "has_departed_server", None)
        return departed is not None and departed(guild)

    async def start(self, guild, *, reason="", duration_minutes=0, actor_id=0, expected_hash=None):
        reason, duration = self._request(reason, duration_minutes)
        async with self.operation_lock(guild.id):
            async with self._lock(guild.id):
                if self._server_departed(guild):
                    raise ValueError("Der Bot ist auf diesem Server nicht mehr verfügbar.")
                state = await self._state(guild)
                if state["phase"] != "idle":
                    raise ValueError("Es läuft bereits eine Wartung oder Planung. Bitte diese zuerst beenden.")
                await self._layout_available(guild)
                settings = await self.config.guild(guild).all()
                plan = await self._plan(guild, settings)
                self._accept_plan(plan, expected_hash)
                state = self._activation(state, settings, plan, reason, duration, actor_id)
                await self._save(guild, state)
        self._launch(guild)
        return state

    @staticmethod
    def _accept_plan(plan, expected_hash):
        if plan["errors"]:
            raise ValueError(" ".join(plan["errors"][:5]))
        if expected_hash is not None and (not expected_hash or expected_hash != plan["hash"]):
            raise ValueError("Kanäle, Rollen oder Einstellungen haben sich geändert. Bitte die Vorschau neu laden.")

    def _activation(self, previous, settings, plan, reason, duration, actor_id, *, start_time=None):
        now = int(self._now()) if start_time is None else int(start_time)
        state = fresh_state()
        state.update(phase="activating", settings=copy.deepcopy(settings), mode=settings["mode"],
                     reason=reason, duration_minutes=duration, actor_id=int(actor_id or 0), started_at=now,
                     ends_at=now + duration*60 if duration else 0, journal=plan["_journal"],
                     warnings=plan["warnings"], history=previous.get("history", []),
                     notice_attempted=False, notice_ready=False, end_notice_attempted=False)
        self._event(state, "Wartung gestartet", actor_id=actor_id, reason=reason)
        return state

    async def schedule(self, guild, *, starts_at, reason="", duration_minutes=0, actor_id=0, expected_hash=None):
        reason, duration = self._request(reason, duration_minutes)
        if isinstance(starts_at, bool) or not isinstance(starts_at, (int, float)) or not self._now() + 5 <= starts_at <= self._now()+366*86400:
            raise ValueError("Bitte einen Beginn in der Zukunft innerhalb der nächsten 366 Tage auswählen.")
        async with self.operation_lock(guild.id), self._lock(guild.id):
            if self._server_departed(guild):
                raise ValueError("Der Bot ist auf diesem Server nicht mehr verfügbar.")
            state = await self._state(guild)
            if state["phase"] != "idle":
                raise ValueError("Es läuft bereits eine Wartung oder Planung.")
            settings = await self.config.guild(guild).all()
            plan = await self._plan(guild, settings)
            self._accept_plan(plan, expected_hash)
            state.update(phase="scheduled", settings=settings, mode=settings["mode"], reason=reason,
                         actor_id=int(actor_id or 0), scheduled_at=int(starts_at), duration_minutes=duration,
                         ends_at=int(starts_at)+duration*60 if duration else 0, warnings=[], last_error="")
            self._event(state, "Wartung geplant", actor_id=actor_id, reason=reason)
            await self._save(guild, state)
            return state

    async def stop(self, guild, *, actor_id=0):
        async with self._lock(guild.id):
            state = await self._state(guild)
            if state["phase"] == "idle":
                raise ValueError("Es ist keine Wartung aktiv oder geplant.")
            if state["phase"] == "scheduled":
                state.update(phase="idle", scheduled_at=0, ends_at=0, last_error="")
                self._event(state, "Planung abgebrochen", actor_id=actor_id)
            else:
                state["phase"] = "recovering"
                state["last_error"] = ""
                self._event(state, "Wiederherstellung angefordert", actor_id=actor_id)
            await self._save(guild, state)
        if state["phase"] == "recovering":
            self._launch(guild)
        return state

    async def extend(self, guild, *, minutes, actor_id=0):
        minutes = valid_int(minutes, "Verlängerung")
        async with self._lock(guild.id):
            state = await self._state(guild)
            if state["phase"] != "active":
                raise ValueError("Verlängern ist nur bei einer vollständig gestarteten Wartung möglich.")
            state["ends_at"] = max(int(self._now()), int(state.get("ends_at") or 0)) + minutes*60 if minutes else 0
            self._event(state, "Wartung verlängert" if minutes else "Automatisches Ende aufgehoben", actor_id=actor_id)
            await self._save(guild, state)
            await self._notice(guild, state, update=True)
            return state

    def _launch(self, guild):
        current = self._jobs.get(guild.id)
        if self._unloading or (current is not None and not current.done()):
            return
        task = asyncio.create_task(self._drive(guild), name=f"maintenance:{guild.id}")
        self._jobs[guild.id] = task

        def completed(done):
            if not done.cancelled() and done.exception() is not None:
                log.error("Wartungsschritt auf Server %s fehlgeschlagen", guild.id, exc_info=done.exception())
        task.add_done_callback(completed)

    async def _fetch_channel(self, guild, cid):
        return await guild.fetch_channel(int(cid))

    async def _drive(self, guild):
        # Pro Kanal freigeben, damit „Beenden“ nicht auf einen kompletten Server warten muss.
        failed = set()
        while not self._unloading:
            async with self._lock(guild.id):
                state = await self._state(guild)
                phase = state["phase"]
                if phase not in {"activating", "recovering"}:
                    return
                if phase == "activating" and state.get("ends_at") and state["ends_at"] <= self._now():
                    state["phase"] = "recovering"
                    await self._save(guild, state)
                    continue
                if phase == "activating" and not state.get("notice_ready"):
                    # Markierung vor dem Send: ein unsicheres HTTP-Ergebnis erzeugt nie einen zweiten Ping.
                    first_attempt = not state.get("notice_attempted")
                    state["notice_attempted"] = True
                    await self._save(guild, state)
                    if not await self._notice(guild, state, initial=first_attempt):
                        state["last_error"] = "Der Wartungshinweis ist noch nicht erreichbar. Es werden bis zur erfolgreichen Ankündigung keine Kanäle gesperrt."
                        await self._save(guild, state)
                        return
                    state["notice_ready"] = True
                    await self._save(guild, state)
                    continue
                journal = state["journal"]
                key = next((key for key, rec in journal.items() if key not in failed
                            and (phase == "recovering" or rec["status"] == "pending")), None)
                if key is None:
                    if failed:
                        return
                    if phase == "activating":
                        state.update(phase="active", last_error="")
                        await self._save(guild, state)
                        if not state.get("activation_logged"):
                            state["activation_logged"] = True
                            await self._save(guild, state)
                            await self._log(guild, state, "Wartung aktiv")
                    else:
                        await self._finish(guild, state)
                    return
                record = journal[key]
                try:
                    channel = await self._fetch_channel(guild, key)
                    if phase == "activating":
                        # A stale preview never overwrites manual edits made after activation began.
                        current = P.encode(channel.overwrites)
                        if current == record["after"]:
                            pass  # Discord applied the edit before a previous process interruption.
                        elif current != record.get("expected_current", record["before"]):
                            raise ValueError(f"{channel.name}: Kanalrechte wurden während des Starts geändert. Wiederherstellung wird eingeleitet.")
                        else:
                            await channel.edit(overwrites=P.decode(guild, record["after"]), reason="Wartungsmodus aktivieren")
                        for change in record["changes"].values():
                            change.pop("previous", None)
                        record.update(status="applied", error="")
                    else:
                        final, sync, conflicts = P.restore_channel(channel, record)
                        if P.encode(final) != P.encode(channel.overwrites) or sync:
                            if sync:
                                await channel.edit(sync_permissions=True, reason="Wartungsmodus beenden: Kategorie-Vererbung wiederherstellen")
                            else:
                                await channel.edit(overwrites=final, reason="Wartungsmodus beenden: vorherige Kanalrechte")
                        for warning in conflicts:
                            self._warning(state, warning)
                        del journal[key]
                    if not failed:
                        state["last_error"] = ""
                except discord.NotFound:
                    self._warning(state, f"{record['name']}: Kanal wurde gelöscht und wird übersprungen.")
                    del journal[key]
                except discord.InvalidData:
                    record["error"] = "Der Kanaltyp oder die Kanalzuordnung konnte nicht sicher gelesen werden. Die Wiederherstellungsdaten bleiben gespeichert; bitte Bot-Bibliothek und Kanal prüfen."
                    state["last_error"] = f"{record['name']}: {record['error']}"
                    if phase == "activating":
                        state["phase"] = "recovering"
                    else:
                        failed.add(key)
                except ValueError as exc:
                    self._warning(state, str(exc))
                    state.update(phase="recovering", last_error=str(exc))
                except (discord.HTTPException, asyncio.TimeoutError) as exc:
                    record["error"] = "Discord verweigert die Änderung oder ist vorübergehend nicht erreichbar. Rechte prüfen; der Bot versucht es erneut."
                    state["last_error"] = f"{record['name']}: {record['error']}"
                    await self._save(guild, state)
                    log.warning("Wartung auf Server %s / Kanal %s wartet auf Wiederholung (%s)", guild.id, key, type(exc).__name__)
                    if phase == "activating":
                        return
                    failed.add(key)
                await self._save(guild, state)
            await asyncio.sleep(0)

    async def _finish(self, guild, state):
        if not state.get("end_notice_attempted"):
            state["end_notice_attempted"] = True
            await self._save(guild, state)
            await self._notice(guild, state, ending=True)
            await self._log(guild, state, "Wartung beendet")
        state.update(phase="idle", journal={}, ends_at=0, scheduled_at=0, last_error="")
        self._event(state, "Wartung beendet", reason=f"{len(state.get('warnings', []))} Hinweise")
        # Keep the last outcome, never the temporary permission/member snapshots.
        state.pop("settings", None)
        await self._save(guild, state)

    async def _notice(self, guild, state, *, initial=False, update=False, ending=False):
        settings = state.get("settings") or await self.config.guild(guild).all()
        channel = guild.get_channel(int(settings.get("notice_channel_id") or 0))
        if not isinstance(channel, discord.TextChannel):
            self._warning(state, "Der Wartungskanal fehlt. Bitte die Hinweise im Dashboard prüfen.")
            await self._save(guild, state)
            return False
        embed = discord.Embed(title="Wartung beendet" if ending else "Wartungsarbeiten",
                              description=state.get("reason", ""),
                              colour=discord.Colour.green() if ending else discord.Colour.orange())
        if ending:
            embed.description = "Die Wartungsarbeiten sind abgeschlossen. Die vorherigen Kanalrechte wurden wiederhergestellt."
        else:
            embed.add_field(name="Modus", value="Lesemodus" if state["mode"] == "readonly" else "Vollwartung")
            embed.add_field(name="Voraussichtliches Ende", value=f"<t:{int(state['ends_at'])}:F>" if state.get("ends_at") else "Wird hier bekannt gegeben.")
        mention = bool(initial and settings.get("mention_everyone") and channel.permissions_for(guild.me).mention_everyone)
        allowed = discord.AllowedMentions(everyone=mention, users=False, roles=False, replied_user=False)
        try:
            if state.get("notice_message_id"):
                try:
                    message = await channel.fetch_message(int(state["notice_message_id"]))
                except discord.NotFound:
                    message = None
                if message is not None:
                    await message.edit(content="", embed=embed, allowed_mentions=discord.AllowedMentions.none())
                    if not ending or not settings.get("announce_end", True):
                        return True
            if ending and not settings.get("announce_end", True):
                return True
            if update and state.get("notice_message_id"):
                # Deleted notices can be repaired, but never with another ping.
                mention = False
                allowed = discord.AllowedMentions.none()
            message = await channel.send(content="@everyone" if mention else None, embed=embed, allowed_mentions=allowed)
            state["notice_message_id"] = message.id
            await self._save(guild, state)
            return True
        except (discord.HTTPException, asyncio.TimeoutError):
            self._warning(state, "Der Wartungshinweis konnte nicht gesendet oder aktualisiert werden. Die Kanalrechte werden trotzdem sicher verarbeitet.")
            await self._save(guild, state)
            return False

    async def _log(self, guild, state, title):
        settings = state.get("settings") or await self.config.guild(guild).all()
        channel = guild.get_channel(int(settings.get("log_channel_id") or 0))
        if not isinstance(channel, discord.TextChannel):
            return
        try:
            await channel.send(embed=discord.Embed(title=title, description=state.get("reason", "")[:1000]),
                               allowed_mentions=discord.AllowedMentions.none())
        except (discord.HTTPException, asyncio.TimeoutError):
            self._warning(state, "Der Protokollkanal ist nicht erreichbar; das Dashboard-Protokoll bleibt erhalten.")
            await self._save(guild, state)

    async def tick_guild(self, guild):
        async with self.operation_lock(guild.id):
            async with self._lock(guild.id):
                if self._server_departed(guild):
                    return
                state = await self._state(guild)
                now = self._now()
                if state["phase"] == "scheduled" and state["scheduled_at"] <= now:
                    if state.get("ends_at") and state["ends_at"] <= now:
                        state.update(phase="idle", scheduled_at=0, ends_at=0)
                        self._event(state, "Verpasste Wartung übersprungen", reason="Das gesamte Wartungsfenster lag in der Bot-Ausfallzeit.")
                        await self._save(guild, state)
                        return
                    try:
                        await self._layout_available(guild)
                        settings = state.get("settings") or await self.config.guild(guild).all()
                        plan = await self._plan(guild, settings)
                        self._accept_plan(plan, None)
                    except ValueError as exc:
                        state["last_error"] = str(exc)
                        await self._save(guild, state)
                        return
                    state = self._activation(state, settings, plan, state["reason"], state["duration_minutes"],
                                             state["actor_id"], start_time=state["scheduled_at"])
                    await self._save(guild, state)
                if state["phase"] in {"active", "activating"} and state.get("ends_at") and state["ends_at"] <= now:
                    state["phase"] = "recovering"
                    self._event(state, "Automatisches Ende erreicht")
                    await self._save(guild, state)
                if state["phase"] in {"activating", "recovering"}:
                    self._launch(guild)
        if state["phase"] == "active":
            await self._refresh_staff(guild)

    async def _watch(self):
        await self.bot.wait_until_red_ready()
        while not self._unloading:
            for guild in self.bot.guilds:
                try:
                    # Restoring permissions must work even when Red disables command handling.
                    await self.tick_guild(guild)
                except Exception:
                    log.exception("Wartungsprüfung für Server %s fehlgeschlagen", guild.id)
            await asyncio.sleep(20)

    async def cog_load(self):
        for guild in self.bot.guilds:
            self._phases[guild.id] = (await self._state(guild))["phase"]
        webcore = self.bot.get_cog("WebCore")
        if webcore is not None:
            self._register_dashboard(webcore)
        self._task = asyncio.create_task(self._watch(), name="maintenance-watch")

    async def cog_unload(self):
        self._unloading = True
        tasks = [task for task in [self._task, *self._jobs.values()] if task is not None and not task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        webcore = self.bot.get_cog("WebCore")
        if webcore is not None:
            webcore.unregister_owner(self)

    @commands.Cog.listener()
    async def on_webcore_ready(self, webcore):
        self._register_dashboard(webcore)

    def _register_dashboard(self, webcore):
        webcore.register_page(owner=self, slug="maintenance", name="Wartungsmodus", icon="bi-tools", handler=self.dashboard_page)

    async def dashboard_page(self, request):
        from .dashboard import dashboard_handler
        return await dashboard_handler(self, request)

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel):
        if not isinstance(channel, discord.CategoryChannel):
            await self._include_new_channel(channel)

    async def _include_new_channel(self, channel):
        guild = channel.guild
        async with self._lock(guild.id):
            state = await self._state(guild)
            if state["phase"] not in {"active", "activating"}:
                return
            settings = state.get("settings", {})
            if not P.selected(channel, settings) or str(channel.id) in state["journal"]:
                return
            _, record = P.plan_channel(channel, settings, owner_ids=getattr(self.bot, "owner_ids", set()))
            if len(record["after"]) > P.MAX_OVERWRITES:
                self._warning(state, f"{channel.name}: Neue Kanäle benötigen zu viele Team-Ausnahmen. Bitte Kanalrechte prüfen.")
                await self._save(guild, state)
                return
            state["journal"][str(channel.id)] = record
            state["phase"] = "activating"
            await self._save(guild, state)
        self._launch(guild)

    @commands.Cog.listener()
    async def on_member_update(self, before, after):
        if before.roles == after.roles:
            return
        await self._refresh_staff(after.guild)

    @commands.Cog.listener()
    async def on_member_join(self, member):
        await self._refresh_staff(member.guild)

    async def _refresh_staff(self, guild):
        # Adapt per-member staff exceptions when team membership changes. Use a virtual
        # unmodified channel to retain the original rights, not the current maintenance view.
        async with self._lock(guild.id):
            state = await self._state(guild)
            if state["phase"] != "active":
                return
            settings = state.get("settings", {})
            try:
                channels, unsupported = await self._channels(guild)
            except (discord.HTTPException, discord.InvalidData, asyncio.TimeoutError, ValueError) as exc:
                state["last_error"] = (str(exc) if isinstance(exc, ValueError) else
                                       "Die aktuelle Kanalliste konnte nicht vollständig geprüft werden. Bestehende Wartungs- und Wiederherstellungsdaten bleiben erhalten.")
                await self._save(guild, state)
                return
            errors, warnings = C.limitations(unsupported, settings)
            for warning in warnings:
                self._warning(state, warning)
            if errors:
                state["last_error"] = "Wartungsabdeckung eingeschränkt: " + " ".join(errors[:3])
                await self._save(guild, state)
                return
            state["last_error"] = ""
            for channel in channels:
                record = state["journal"].get(str(channel.id))
                if record is None:
                    if P.selected(channel, settings):
                        _, new_record = P.plan_channel(channel, settings, owner_ids=getattr(self.bot, "owner_ids", set()))
                        if new_record["changes"] and len(new_record["after"]) <= P.MAX_OVERWRITES:
                            state["journal"][str(channel.id)] = new_record
                        elif len(new_record["after"]) > P.MAX_OVERWRITES:
                            self._warning(state, f"{channel.name}: Neue Kanäle benötigen zu viele Team-Ausnahmen. Bitte Kanalrechte prüfen.")
                    continue
                # Staff role changes get handled by restoring the old member-specific
                # grants in a virtual copy, then computing current membership anew.
                original_ows, _sync, conflicts = P.restore_channel(channel, record)
                if conflicts:
                    for warning in conflicts:
                        self._warning(state, warning)
                    continue
                # Discord permission evaluation reads _overwrites, built through the
                # public edit result normally. Build a light facade instead of mutating cache.
                facade = _ChannelView(channel, original_ows)
                _, updated = P.plan_channel(facade, settings, owner_ids=getattr(self.bot, "owner_ids", set()))
                if updated["after"] == P.encode(channel.overwrites):
                    continue
                if len(updated["after"]) > P.MAX_OVERWRITES:
                    self._warning(state, f"{channel.name}: Rollenwechsel konnte wegen des Berechtigungslimits nicht übernommen werden.")
                    continue
                updated = P.merge_transition(record, updated)
                # Before applying the new target, the next worker compares against the
                # actual old maintenance state, while restoration still uses original deltas.
                updated["expected_current"] = P.encode(channel.overwrites)
                state["journal"][str(channel.id)] = updated
            if any(rec["status"] == "pending" for rec in state["journal"].values()):
                state["phase"] = "activating"
            await self._save(guild, state)
        self._launch(guild)

    async def red_delete_data_for_user(self, *, requester, user_id):
        runtimes = await self.config.custom("RUNTIME").all()
        for gid in runtimes:
            async with self._lock(int(gid)):
                state = await self.config.custom("RUNTIME", str(gid)).state()
                if state.get("actor_id") == user_id:
                    state["actor_id"] = 0
                for entry in state.get("history", []):
                    if entry.get("actor_id") == user_id:
                        entry["actor_id"] = 0
                # Active member-overwrite IDs are kept only until safe restoration.
                await self.config.custom("RUNTIME", str(gid)).state.set(state)

    @commands.hybrid_group(name="wartung", invoke_without_command=True)
    @commands.guild_only()
    @commands.admin_or_permissions(administrator=True)
    async def maintenance_group(self, ctx):
        """Wartungsmodus für diesen Discord-Server verwalten."""
        await self.maintenance_status.callback(self, ctx)

    @maintenance_group.command(name="status")
    async def maintenance_status(self, ctx):
        """Aktuellen Wartungszustand anzeigen."""
        state = await self._state(ctx.guild)
        labels = dict(idle="Aus", scheduled="Geplant", activating="Wird eingerichtet", active="Aktiv", recovering="Rechte werden wiederhergestellt")
        text = f"**Wartungsmodus:** {labels.get(state['phase'], state['phase'])}"
        if state.get("ends_at"):
            text += f"\nEnde: <t:{int(state['ends_at'])}:R>"
        if state.get("last_error"):
            text += "\n" + state["last_error"]
        await ctx.send(text, allowed_mentions=discord.AllowedMentions.none())

    @maintenance_group.command(name="vorschau")
    async def maintenance_preview(self, ctx):
        """Geplante Kanalsperren und fehlende Rechte prüfen."""
        plan = await self.preview(ctx.guild)
        text = "\n".join(plan["errors"][:5]) if plan["errors"] else f"{len(plan['channels'])} Kanäle geprüft. Modus: {'Lesemodus' if plan['mode'] == 'readonly' else 'Vollwartung'}."
        await ctx.send(text[:1900], allowed_mentions=discord.AllowedMentions.none())

    @maintenance_group.command(name="start")
    async def maintenance_start(self, ctx, minuten: int = 0, *, grund: str = ""):
        """Wartung starten; 0 Minuten bedeutet bis zum manuellen Ende."""
        if getattr(ctx, "interaction", None):
            await ctx.defer(ephemeral=True)
        try:
            await self.start(ctx.guild, reason=grund, duration_minutes=minuten, actor_id=ctx.author.id)
            text = "Wartung wird eingerichtet. Den Fortschritt siehst du in WebCore unter Wartungsmodus."
        except ValueError as exc:
            text = str(exc)
        await ctx.send(text[:1900], allowed_mentions=discord.AllowedMentions.none())

    @maintenance_group.command(name="ende")
    async def maintenance_end(self, ctx):
        """Planung abbrechen oder die bisherigen Kanalrechte wiederherstellen."""
        try:
            state = await self.stop(ctx.guild, actor_id=ctx.author.id)
            text = "Planung abgebrochen." if state["phase"] == "idle" else "Die bisherigen Kanalrechte werden wiederhergestellt."
        except ValueError as exc:
            text = str(exc)
        await ctx.send(text, allowed_mentions=discord.AllowedMentions.none())

    @maintenance_group.command(name="verlaengern")
    async def maintenance_extend(self, ctx, minuten: int):
        """Wartung verlängern; 0 Minuten hebt das automatische Ende auf."""
        try:
            await self.extend(ctx.guild, minutes=minuten, actor_id=ctx.author.id)
            text = "Wartungszeit aktualisiert."
        except ValueError as exc:
            text = str(exc)
        await ctx.send(text, allowed_mentions=discord.AllowedMentions.none())


class _ChannelView:
    """Permission planning facade, leaving the live Discord cache untouched."""

    def __init__(self, channel, overwrites):
        self.channel = channel
        self.overwrites = overwrites

    def __getattr__(self, name):
        return getattr(self.channel, name)

    def permissions_for(self, member):
        base = discord.Permissions.none()
        for role in member.roles:
            base.value |= role.permissions.value
        if member.id == getattr(self.guild, "owner_id", None) or base.administrator:
            return discord.Permissions.all()
        default = self.overwrites.get(self.guild.default_role, discord.PermissionOverwrite())
        allow, deny = default.pair()
        base.handle_overwrite(allow.value, deny.value)
        allow_bits = deny_bits = 0
        for role in member.roles:
            if role.id == self.guild.id:
                continue
            overwrite = self.overwrites.get(role)
            if overwrite is not None:
                allow, deny = overwrite.pair()
                allow_bits |= allow.value
                deny_bits |= deny.value
        base.handle_overwrite(allow_bits, deny_bits)
        overwrite = self.overwrites.get(member)
        if overwrite is not None:
            allow, deny = overwrite.pair()
            base.handle_overwrite(allow.value, deny.value)
        if not base.view_channel:
            base.value &= ~discord.Permissions.all_channel().value
        return base
