"""Maintenance: unbekannte REST-Kanaltypen, aktuelle Rechte und sicheres Restore."""
import asyncio
import copy
import types

import maintenance_harness as M
import discord
from rc.maintenance import channels as C
from rc.maintenance import permissions as P


def payload(channel):
    """Discords Guild-Channel-Payload, einschließlich echter Member-Overwrites."""
    kind = (4 if isinstance(channel, discord.CategoryChannel) else
            15 if isinstance(channel, discord.ForumChannel) else
            2 if isinstance(channel, discord.VoiceChannel) else 0)
    return dict(id=str(channel.id), guild_id=str(channel.guild.id), type=kind,
                name=channel.name, position=channel.position,
                parent_id=str(channel.category_id) if channel.category_id else None,
                permission_overwrites=[dict(id=str(ow.id), type=ow.type,
                                           allow=str(ow.allow), deny=str(ow.deny))
                                       for ow in channel._overwrites],
                bitrate=64000, user_limit=0)


def unknown(guild, ident=1080, kind=20, *, parent_id=None, overwrites=None):
    return dict(id=str(ident), guild_id=str(guild.id), type=kind,
                name=f"Systembereich-{ident}" if kind == 20 else f"Unbekannt-{ident}",
                position=0, parent_id=str(parent_id) if parent_id else None,
                permission_overwrites=[] if overwrites is None else overwrites)


class HTTP:
    """REST-Daten ändern sich unabhängig vom absichtlich veralteten Guild-Cache."""
    def __init__(self, guild):
        self.guild = guild
        self.rows = {channel.id: payload(channel) for channel in guild.channels}
        self.bulk_calls, self.edits, self.fetches = [], [], []
        self.bulk_errors, self.bulk_responses = [], []

    async def get_all_guild_channels(self, guild_id):
        assert guild_id == self.guild.id, "REST darf keinen anderen Server lesen"
        self.bulk_calls.append(guild_id)
        if self.bulk_errors:
            error = self.bulk_errors.pop(0)
            if error is not None:
                raise error
        if self.bulk_responses:
            return copy.deepcopy(self.bulk_responses.pop(0))
        return copy.deepcopy(list(self.rows.values()))

    async def get_channel(self, channel_id):
        self.fetches.append(channel_id)
        if channel_id not in self.rows:
            raise M.http_error(404)
        return copy.deepcopy(self.rows[channel_id])

    async def edit_channel(self, channel_id, *, reason=None, **options):
        assert channel_id in self.rows, "Es werden nur aktuelle REST-Kanäle bearbeitet"
        assert self.rows[channel_id]["type"] in {0, 2, 4, 5, 13, 15, 16}
        self.edits.append((channel_id, reason, copy.deepcopy(options)))
        row = self.rows[channel_id]
        for key, value in options.items():
            if key != "overwrites":
                row[key] = copy.deepcopy(value)
        return copy.deepcopy(row)


class RestGuild(M.Guild):
    def __init__(self, gid=1000, name="REST-Testserver"):
        super().__init__(gid, name)
        self.http = HTTP(self)
        self._state = types.SimpleNamespace(http=self.http)
        self._voice_states = {}
        self.public_fetches = 0

    async def fetch_channels(self):
        self.public_fetches += 1
        return await discord.Guild.fetch_channels(self)

    async def fetch_channel(self, cid):
        return await discord.Guild.fetch_channel(self, cid)


async def fixture(*, hub=True, **settings):
    guild, foreign = RestGuild(), M.Guild(2000, "Anderer Server")
    bot = M.FakeBot([guild, foreign])
    cog = await M.make_cog(bot, reset=True)
    await cog.save_settings(guild, staff_role_ids=[guild.staff.id],
                            notice_channel_id=guild.notice.id, **settings)
    if hub:
        guild.http.rows[1080] = unknown(guild)
    return cog, guild, foreign


def permissions(rows):
    return {str(cid): sorted((str(ow["id"]), int(ow["type"]),
                              int(ow["allow"]), int(ow["deny"]))
                             for ow in row["permission_overwrites"])
            for cid, row in rows.items()}


async def rejected(call):
    try:
        await call
    except ValueError as exc:
        assert str(exc).strip(), "Fehler müssen im Dashboard verständlich sein"
    else:
        raise AssertionError("Unsicherer Wartungsstart wurde akzeptiert")


async def activate(cog, guild):
    plan = await cog.preview(guild)
    assert not plan["errors"], plan["errors"]
    await cog.start(guild, expected_hash=plan["hash"])
    state = await M.settle(cog, guild)
    assert state["phase"] == "active", state
    return state


async def public_api_and_whitelist():
    _cog, guild, _foreign = await fixture(hub=False)
    for ident, kind in ((1081, 5), (1082, 13), (1083, 16)):
        row = payload(guild.general)
        row.update(id=str(ident), type=kind, name=f"Kanaltyp-{kind}")
        guild.http.rows[ident] = row
    supported, unsupported = await C.fetch_channels(guild)
    assert not unsupported
    assert guild.public_fetches == 1 and len(guild.http.bulk_calls) == 1
    assert {channel.type.value for channel in supported} == {0, 2, 4, 5, 13, 15, 16}
    assert all(type(channel) in {discord.TextChannel, discord.VoiceChannel,
                               discord.CategoryChannel, discord.StageChannel,
                               discord.ForumChannel} for channel in supported)
    assert not P.selected(types.SimpleNamespace(id=1080, category_id=None), {})
    print("OK   Öffentliche Discord-API bleibt erster Pfad; alle unterstützten Kanaltypen sind echte SDK-Objekte")


async def fresh_rest_and_member_overwrites():
    _cog, guild, _foreign = await fixture()
    stale = copy.deepcopy(list(guild.http.rows.values()))
    fresh = copy.deepcopy(stale)
    # Discords dokumentierter Kategorie-Payload kann parent_id auslassen;
    # die SDK-Konstruktoren behandeln dies als Kategorie ohne Elternkanal.
    next(row for row in fresh if row["type"] == 4).pop("parent_id")
    new = payload(guild.general)
    new.update(id="1085", name="nur-im-REST")
    fresh.append(new)
    private = next(row for row in fresh if int(row["id"]) == guild.private.id)
    private["permission_overwrites"].append(dict(
        id="11", type=1, allow="0", deny=str(discord.Permissions(view_channel=True).value)))
    guild.http.bulk_responses = [stale, fresh]
    supported, unsupported = await C.fetch_channels(guild)
    assert guild.public_fetches == 1 and len(guild.http.bulk_calls) == 2
    assert guild.get_channel(1085) is None
    assert 1085 in {channel.id for channel in supported}, "Die zweite REST-Antwort muss statt Cache/erster Antwort gelten"
    actual = next(channel for channel in supported if channel.id == guild.private.id)
    assert not actual.permissions_for(guild.get_member(11)).view_channel
    assert P.encode(actual.overwrites)["m:11"][1] & discord.Permissions(view_channel=True).value
    assert len(unsupported) == 1 and unsupported[0].id == 1080 and unsupported[0].system_area
    assert not P.selected(unsupported[0], {}), "Deskriptoren sind niemals planbare Kanalobjekte"
    print("OK   Typ 20 löst gezieltes frisches REST-Nachladen aus; neue Kanäle und private Member-Overwrites bleiben erhalten")


async def hub_modes_preview_start_restore():
    for mode in ("readonly", "hidden"):
        cog, guild, foreign = await fixture(mode=mode)
        before, other = permissions(guild.http.rows), M.overwrite_snapshot(foreign)
        hub = copy.deepcopy(guild.http.rows[1080])
        plan = await cog.preview(guild)
        assert not plan["errors"], plan
        assert any(hub["name"] in warning for warning in plan["warnings"]), plan
        assert 1080 not in {row["id"] for row in plan["channels"]}
        assert not guild.http.edits and permissions(guild.http.rows) == before
        state = await activate(cog, guild)
        assert "1080" not in state["journal"]
        public = await guild.fetch_channel(guild.general.id)
        private = await guild.fetch_channel(guild.private.id)
        for member in (guild.get_member(13), guild.get_member(14)):
            assert not public.permissions_for(member).send_messages
            assert public.permissions_for(member).view_channel == (mode == "readonly")
        assert not private.permissions_for(guild.get_member(11)).view_channel
        assert not private.permissions_for(guild.get_member(12)).view_channel
        assert guild.http.rows[1080] == hub
        await cog.stop(guild)
        restored = await M.settle(cog, guild)
        assert restored["phase"] == "idle" and not restored["journal"], restored
        assert permissions(guild.http.rows) == before
        assert M.overwrite_snapshot(foreign) == other and not foreign.calls
        assert guild.http.rows[1080] == hub
    print("OK   Typ-20-Systembereich bleibt sichtbar ausgenommen; beide Wartungsmodi starten und restaurieren reale REST-Rechte")


async def unknown_scope_and_preview_hash():
    cog, guild, _foreign = await fixture()
    guild.http.rows[1084] = unknown(guild, 1084, 42, parent_id=1090)
    plan = await cog.preview(guild)
    assert plan["errors"] and any("Unbekannt-1084" in error for error in plan["errors"]), plan
    await rejected(cog.start(guild))
    assert not guild.http.edits
    # Auch gespeicherte/importierte Ausnahmen müssen auf frische REST-Deskriptoren wirken.
    await cog.config.guild(guild).excluded_channel_ids.set([1084])
    plan = await cog.preview(guild)
    assert not plan["errors"] and any("Unbekannt-1084" in warning for warning in plan["warnings"]), plan
    guild.http.rows[1084]["name"] = "Umbenannte-Ausnahme"
    changed = await cog.preview(guild)
    assert changed["hash"] != plan["hash"], "Ausgenommene Deskriptoren gehören in die Vorschau-Bestätigung"
    await rejected(cog.start(guild, expected_hash=plan["hash"]))
    state = await activate(cog, guild)
    assert "1084" not in state["journal"]
    await cog.stop(guild)
    assert (await M.settle(cog, guild))["phase"] == "idle"
    assert 1084 not in {cid for cid, _reason, _options in guild.http.edits}
    await cog.config.guild(guild).excluded_channel_ids.set([])
    await cog.config.guild(guild).included_category_ids.set([1091])
    outside = await cog.preview(guild)
    assert not outside["errors"] and any("Umbenannte-Ausnahme" in warning for warning in outside["warnings"]), outside
    await cog.config.guild(guild).included_category_ids.set([])
    guild.http.rows.pop(1084)
    for changes in (dict(parent_id="1090"),
                    dict(permission_overwrites=[dict(id="1000", type=0, allow="0", deny="0")])):
        guild.http.rows[1080] = {**unknown(guild), **changes}
        assert (await cog.preview(guild))["errors"], "Typ 20 mit Kategorie/Overwrites ist keine sichere Systemausnahme"
    print("OK   Unbekannte Typen blockieren im Zielbereich; explizite/äußere Ausnahmen warnen und ändern den Vorschau-Hash")


async def errors_never_use_stale_cache():
    for failures, expected_calls in (([M.http_error(403)], 1),
                                     ([None, M.http_error(500)], 2)):
        cog, guild, _foreign = await fixture()
        guild.http.bulk_errors = failures
        plan = await cog.preview(guild)
        assert plan["errors"] and not plan["channels"], plan
        assert len(guild.http.bulk_calls) == expected_calls
        assert not guild.http.edits
    print("OK   HTTP-Fehler im öffentlichen oder gezielten REST-Pfad liefern verständliche Fehler ohne Cache-Fallback")


async def foreign_and_malformed_payloads():
    for mutate in (
            lambda row: row.update(guild_id="2000"),
            lambda row: row.update(id="keine-id"),
            lambda row: row.update(type=True),
            lambda row: row.update(parent_id="keine-kategorie"),
            lambda row: row.update(permission_overwrites="keine-overwrites")):
        cog, guild, _foreign = await fixture()
        row = payload(guild.general)
        mutate(row)
        # Der unverstandene Typ steht zuerst: die echte SDK-API wirft InvalidData,
        # anschließend muss der Adapter die ganze zweite Antwort validieren.
        guild.http.bulk_responses = [[unknown(guild)], [unknown(guild), row]]
        plan = await cog.preview(guild)
        assert plan["errors"] and not plan["channels"], plan
        assert not guild.http.edits
    for missing in ("parent_id", "permission_overwrites"):
        cog, guild, _foreign = await fixture()
        unsafe_hub = unknown(guild)
        unsafe_hub.pop(missing)
        guild.http.bulk_responses = [[unknown(guild)], [unsafe_hub, payload(guild.general)]]
        plan = await cog.preview(guild)
        assert plan["errors"] and not plan["channels"], "Unvollständige Typ-20-Daten dürfen keine Systemausnahme werden"
        assert not guild.http.edits
    print("OK   Fremde Guild-IDs und beschädigte REST-Payloads blockieren die Vorschau ohne Teilplan")


async def refresh_keeps_journal_and_reports_unknowns():
    cog, guild, _foreign = await fixture()
    active = await activate(cog, guild)
    original = copy.deepcopy(active["journal"])
    guild.http.rows[1084] = unknown(guild, 1084, 42, parent_id=1090)
    await cog._refresh_staff(guild)
    current = await M.runtime(cog, guild)
    assert current["journal"] == original, "Ein unverstandener Kanal darf bestehende Restore-Daten nicht verwerfen"
    assert current["last_error"] or any("Unbekannt-1084" in warning for warning in current["warnings"]), current
    guild.http.rows.pop(1084)
    new = payload(guild.excluded)
    new.update(id="1086", name="waehrend-wartung-im-REST")
    guild.http.rows[1086] = new
    assert guild.get_channel(1086) is None
    await cog._refresh_staff(guild)
    current = await M.settle(cog, guild)
    assert current["phase"] == "active" and "1086" in current["journal"], current
    await cog.stop(guild)
    assert (await M.settle(cog, guild))["phase"] == "idle"
    assert not permissions({1086: guild.http.rows[1086]})["1086"]
    print("OK   Staff-Neuberechnung benutzt denselben REST-Adapter, meldet unbekannte Kanäle und erhält das Journal")


async def invalid_data_during_activation_and_restore():
    for during_activation in (False, True):
        cog, guild, _foreign = await fixture()
        before = permissions(guild.http.rows)
        if during_activation:
            plan = await cog.preview(guild)
            await cog.start(guild, expected_hash=plan["hash"])
        else:
            await activate(cog, guild)
        # fetch_channel löst jetzt mit echten SDK-Konstruktoren InvalidData aus.
        guild.http.rows[guild.general.id]["type"] = 42
        if not during_activation:
            await cog.stop(guild)
        state = await M.settle(cog, guild)
        key = str(guild.general.id)
        assert state["phase"] == "recovering" and set(state["journal"]) == {key}, state
        assert state["journal"][key]["error"] and state["last_error"], state
        current = permissions(guild.http.rows)
        assert {cid: value for cid, value in current.items() if cid != key} == {
            cid: value for cid, value in before.items() if cid != key}
        guild.http.rows[guild.general.id]["type"] = 0
        await cog.tick_guild(guild)
        restored = await M.settle(cog, guild)
        assert restored["phase"] == "idle" and not restored["journal"], restored
        assert permissions(guild.http.rows) == before
    print("OK   InvalidData beim Start/Restore führt zu Recovery; übrige Kanäle werden restauriert und das offene Journal bleibt erhalten")


async def main():
    for case in (public_api_and_whitelist, fresh_rest_and_member_overwrites,
                 hub_modes_preview_start_restore, unknown_scope_and_preview_hash,
                 errors_never_use_stale_cache, foreign_and_malformed_payloads,
                 refresh_keeps_journal_and_reports_unknowns,
                 invalid_data_during_activation_and_restore):
        await case()
    print("ALLE MAINTENANCE-KANALTYP-TESTS OK")


if __name__ == "__main__":
    asyncio.run(main())
