"""Wartung: effektive Rechte, Journal, Fehler/Neustart, Terminierung und Grenzen."""
import asyncio
import copy
import json
import types

import maintenance_harness as M
import discord
from rc.maintenance.maintenance import Maintenance
from rc.webcore import backup


async def fixture(**settings):
    bot = M.FakeBot(M.build_world())
    cog = await M.make_cog(bot, reset=True)
    guild, other = bot.guilds
    await cog.save_settings(guild, staff_role_ids=[guild.staff.id],
                            notice_channel_id=guild.notice.id, **settings)
    return bot, cog, guild, other


async def invalid(call, message):
    try:
        await call
    except ValueError as exc:
        assert str(exc).strip(), "Fehler müssen eine verständliche UI-Meldung enthalten"
    else:
        raise AssertionError(message)


async def start(cog, guild, **kwargs):
    plan = await cog.preview(guild)
    assert not plan["errors"], plan["errors"]
    await cog.start(guild, expected_hash=plan["hash"], **kwargs)
    return await M.settle(cog, guild)


async def stop(cog, guild):
    await cog.stop(guild, actor_id=1)
    return await M.settle(cog, guild)


def mutations(guild):
    return [call for call in guild.calls if call[0] == "edit"]


async def permission_modes():
    for mode in ("readonly", "hidden"):
        _bot, cog, guild, other = await fixture(mode=mode)
        original = guild.general.overwrites
        original[guild.get_member(11)] = discord.PermissionOverwrite(send_messages=False)
        guild.general.set_overwrites(original)
        before = M.overwrite_snapshot(guild)
        foreign = M.overwrite_snapshot(other)
        staff_before = {(channel.id, member.id): channel.permissions_for(member).value
                        for channel in guild.channels for member in (guild.get_member(11), guild.get_member(12))}
        before_voice = list(guild.voice.members)
        result = await start(cog, guild, reason="Datenbankwartung", duration_minutes=10, actor_id=11)
        assert result["phase"] == "active" and cog.busy(guild.id), result
        for member in (guild.get_member(13), guild.get_member(14)):
            perms = guild.general.permissions_for(member)
            assert not perms.send_messages, "Rollen- und Member-Allow dürfen die Schreibsperre nicht umgehen"
            assert not perms.send_messages_in_threads and not perms.create_public_threads
            assert not guild.threads[0].permissions_for(member).send_messages_in_threads
            assert perms.view_channel == (mode == "readonly")
            assert not guild.forum.permissions_for(member).send_messages
            assert not guild.voice.permissions_for(member).connect
        assert guild.voice.members == before_voice, "Bereits verbundene Sprachmitglieder werden nicht getrennt"
        for channel in guild.channels:
            for member in (guild.get_member(11), guild.get_member(12)):
                previous = staff_before[(channel.id, member.id)]
                assert previous & ~channel.permissions_for(member).value == 0, (mode, channel.name, member.id)
        assert not guild.private.permissions_for(guild.get_member(11)).view_channel
        assert not guild.private.permissions_for(guild.get_member(12)).view_channel
        assert not guild.general.permissions_for(guild.get_member(11)).send_messages, "Staff erhält keine zuvor verwehrten Schreibrechte"
        assert guild.notice.permissions_for(guild.get_member(13)).view_channel, "Öffentlicher Hinweis bleibt sichtbar"
        assert M.overwrite_snapshot(other) == foreign and not mutations(other)
        ended = await stop(cog, guild)
        assert ended["phase"] == "idle" and not cog.busy(guild.id)
        assert M.overwrite_snapshot(guild) == before, "Alle drei Overwrite-Zustände und fehlende Einträge werden restauriert"
        assert any(item.get("reason") == "Datenbankwartung" for item in ended["history"])
    print("OK   Beide Modi sperren explizite Allows, Threads/Forum/Voice; Staff und private Kanäle bleiben korrekt")


async def preview_and_full_journal():
    _bot, cog, guild, other = await fixture()
    before = await cog.snapshot(guild)
    overwrites = M.overwrite_snapshot(guild)
    plan = await cog.preview(guild)
    assert plan["hash"] == (await cog.preview(guild))["hash"]
    assert await cog.snapshot(guild) == before and not mutations(guild)
    assert M.overwrite_snapshot(guild) == overwrites
    assert {row["id"] for row in plan["channels"]} <= {channel.id for channel in guild.channels}
    assert all(isinstance(row["changes"], int) for row in plan["channels"])
    await invalid(cog.start(guild, expected_hash="veraltet"), "Veraltete Vorschau wurde akzeptiert")
    changed = guild.general.overwrites
    changed[guild.bypass].add_reactions = None
    guild.general.set_overwrites(changed)
    await invalid(cog.start(guild, expected_hash=plan["hash"]), "Änderung nach Vorschau muss neue Bestätigung verlangen")
    assert not mutations(guild) and not mutations(other)
    plan = await cog.preview(guild)
    expected = {str(row["id"]) for row in plan["channels"] if row["changes"]}
    observed = []

    async def before_edit(channel, _kwargs):
        state = await M.runtime(cog, guild)
        assert state["phase"] == "activating", state
        assert expected <= set(state["journal"]), "Vor erster Mutation muss das vollständige Journal dauerhaft gespeichert sein"
        assert str(channel.id) in state["journal"]
        assert state["journal"][str(channel.id)]["status"] == "pending"
        observed.append(channel.id)

    for channel in guild.channels:
        channel.before_edit = before_edit
    await cog.start(guild, expected_hash=plan["hash"])
    result = await M.settle(cog, guild)
    assert result["phase"] == "active" and observed
    assert all(entry["status"] == "applied" for entry in result["journal"].values())
    for channel in guild.channels:
        channel.before_edit = None
    await stop(cog, guild)
    print("OK   Vorschau bleibt lesend, Hash verwirft Änderungen, vollständiges Journal steht vor erstem REST-Edit")


async def restore_preserves_manual_changes():
    _bot, cog, guild, _other = await fixture()
    old_bypass = copy.copy(guild.general.overwrites_for(guild.bypass))
    await start(cog, guild)
    current = guild.general.overwrites
    current[guild.bypass].attach_files = False  # nicht durch Maintenance verwaltet
    current[guild.get_member(14)].send_messages = None  # absichtlich abweichendes verwaltetes Feld
    current[guild.get_member(11)].manage_messages = True  # neuer unabhängiger Staff-Eintrag
    guild.general.set_overwrites(current)
    guild.general.topic = "Während der Wartung manuell geändert"
    result = await stop(cog, guild)
    restored = guild.general.overwrites
    assert restored[guild.bypass].send_messages is old_bypass.send_messages is True
    assert restored[guild.bypass].attach_files is False
    assert restored[guild.get_member(14)].send_messages is None
    assert restored[guild.get_member(11)].manage_messages is True
    assert restored[guild.get_member(11)].send_messages is None
    assert guild.default_role not in restored, "Künstlicher Everyone-Eintrag wird nach Wiederherstellung entfernt"
    assert guild.general.topic == "Während der Wartung manuell geändert"
    assert result.get("warnings") or any(item.get("warnings") for item in result.get("history", [])), result
    print("OK   Restore bewahrt manuelle Felder, konkurrierende Tri-State-Änderungen und hinzugefügte Overwrites")


async def exceptions_and_voice_switch():
    _bot, cog, guild, _other = await fixture(
        mode="hidden", included_category_ids=[1090], excluded_channel_ids=[1060], lock_voice=False)
    before = M.overwrite_snapshot(guild)
    await start(cog, guild)
    for channel in (guild.excluded, guild.uncategorized, guild.forum, guild.log):
        assert M.overwrite_snapshot(guild)[str(channel.id)] == before[str(channel.id)], channel.name
    assert guild.general.permissions_for(guild.get_member(13)).view_channel is False
    # Hidden sperrt das Sehen und damit auch Voice-Zutritt; lock_voice ist die zusätzliche Readonly-Join-Sperre.
    await stop(cog, guild)
    await cog.save_settings(guild, mode="readonly", included_category_ids=[], excluded_channel_ids=[1091])
    before = M.overwrite_snapshot(guild)
    await start(cog, guild)
    assert guild.voice.permissions_for(guild.get_member(13)).connect
    assert guild.voice.members == [guild.get_member(13)]
    assert M.overwrite_snapshot(guild)[str(guild.excluded.id)] == before[str(guild.excluded.id)]
    assert not guild.uncategorized.permissions_for(guild.get_member(14)).send_messages
    await stop(cog, guild)
    print("OK   Kategorien-/Kanal-Ausnahmen, Auswahl ohne Kategorie und abschaltbare Voice-Join-Sperre")


async def validation():
    _bot, cog, guild, other = await fixture()
    invalid_settings = [
        {"mode": "unknown"}, {"mode": True}, {"mention_everyone": "false"},
        {"announce_end": 1}, {"lock_voice": None}, {"staff_role_ids": [other.staff.id]},
        {"staff_role_ids": [True]}, {"staff_role_ids": "1101"},
        {"included_category_ids": [guild.general.id]}, {"included_category_ids": [2090]},
        {"excluded_channel_ids": [other.general.id]}, {"excluded_channel_ids": [-1]},
        {"notice_channel_id": guild.voice.id}, {"notice_channel_id": other.notice.id},
        {"notice_channel_id": True}, {"log_channel_id": guild.categories[0].id},
        {"unbekannt": True},
    ]
    for values in invalid_settings:
        before = await cog.snapshot(guild)
        await invalid(cog.save_settings(guild, **values), f"Ungültige Einstellungen akzeptiert: {values}")
        assert await cog.snapshot(guild) == before
    for value in (-1, 525601, True, 0.5):
        await invalid(cog.start(guild, duration_minutes=value), f"Ungültige Dauer akzeptiert: {value!r}")
    await invalid(cog.start(guild, reason="x" * 1001), "Überlanger Grund akzeptiert")
    await invalid(cog.schedule(guild, starts_at=cog._now() - 1), "Vergangener Beginn akzeptiert")
    await invalid(cog.schedule(guild, starts_at=cog._now() + 367 * 86400), "Beginn über 366 Tage akzeptiert")
    await invalid(cog.schedule(guild, starts_at=True), "Bool als Beginn akzeptiert")
    assert not mutations(guild) and not mutations(other)
    await start(cog, guild)
    await invalid(cog.save_settings(guild, mode="hidden"), "Einstellungen während laufender Wartung geändert")
    await invalid(cog.start(guild), "Zweiter gleichzeitiger Start akzeptiert")
    await stop(cog, guild)
    await invalid(cog.extend(guild, minutes=5), "Inaktive Wartung verlängert")
    print("OK   Fremde IDs, falsche Kanaltypen, Bool/Zahlen/Text, Grenzen und unzulässige Zustandswechsel werden abgelehnt")


async def rest_failures_and_restart():
    bot, cog, guild, _other = await fixture()
    before = M.overwrite_snapshot(guild)
    await start(cog, guild)
    guild.general.forbid.add("edit")
    result = await stop(cog, guild)
    assert result["phase"] == "recovering" and cog.busy(guild.id), result
    assert str(guild.general.id) in result["journal"] and result["journal"][str(guild.general.id)].get("error")
    assert not guild.general.permissions_for(guild.get_member(13)).send_messages
    # Eine zweite Wiederherstellung scheitert mit HTTP500, ohne das Journal zu verlieren.
    guild.general.forbid.clear()
    guild.general.fail_next["edit"] = [M.http_error(500)]
    restarted = await M.make_cog(bot)
    await restarted.cog_load()
    try:
        await M.settle(restarted, guild)
        await restarted.tick_guild(guild)
        result = await M.settle(restarted, guild)
        # cog_load darf bereits einen Wiederholungsversuch gestartet haben.
        if result["phase"] != "idle":
            await restarted.tick_guild(guild)
            result = await M.settle(restarted, guild)
        assert result["phase"] == "idle" and not restarted.busy(guild.id), result
        assert M.overwrite_snapshot(guild) == before
    finally:
        await restarted.cog_unload()
    print("OK   Teilweise Recovery behält Journal bei 403/500 und wird nach Cog-Neustart vollständig wiederholt")


async def partial_activation_restart():
    bot, cog, guild, _other = await fixture()
    before = M.overwrite_snapshot(guild)
    reached = asyncio.Event()
    release = asyncio.Event()
    edits = []

    async def pause_second(channel, _kwargs):
        edits.append(channel.id)
        if len(edits) == 2:
            reached.set()
            await release.wait()

    for channel in guild.channels:
        channel.before_edit = pause_second
    await cog.start(guild)
    await asyncio.wait_for(reached.wait(), timeout=5)
    state = await M.runtime(cog, guild)
    assert state["phase"] == "activating" and state["journal"]
    task = cog._jobs[guild.id]
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    for channel in guild.channels:
        channel.before_edit = None
    restarted = await M.make_cog(bot)
    await restarted.cog_load()
    try:
        await M.settle(restarted, guild)
        await restarted.tick_guild(guild)
        await M.settle(restarted, guild)
        state = await M.runtime(restarted, guild)
        if state["phase"] == "active":
            state = await stop(restarted, guild)
        assert state["phase"] == "idle", state
        assert M.overwrite_snapshot(guild) == before
    finally:
        await restarted.cog_unload()
    print("OK   Prozessabbruch nach erster Mutation verliert weder Pending-Journal noch ursprüngliche Rechte")


async def fetch_errors_and_deleted_channels():
    _bot, cog, guild, _other = await fixture()
    guild.forbid.add("fetch_channels")
    assert (await cog.preview(guild))["errors"]
    await invalid(cog.start(guild), "Kanalliste konnte nicht vollständig geladen werden, trotzdem gestartet")
    assert not mutations(guild)
    guild.forbid.clear()
    guild.fail_next["fetch_channel"] = [M.http_error(500)]
    result = await start(cog, guild)
    assert result["phase"] == "activating" and result["journal"] and result["last_error"]
    assert not mutations(guild), "Ein Fetch-Fehler darf keine vermeintliche erfolgreiche Änderung erzeugen"
    await cog.tick_guild(guild)
    assert (await M.settle(cog, guild))["phase"] == "active"
    # Discord 404 bei einem inzwischen entfernten Kanal ist ein abgeschlossener Recovery-Schritt.
    guild._channels.pop(guild.general.id)
    result = await stop(cog, guild)
    assert result["phase"] == "idle" and not result["journal"]
    assert any("gelöscht" in warning for warning in result["warnings"])
    print("OK   REST-Kanallisten/Fetch-Fehler blockieren oder werden wiederholt; gelöschte Kanäle bleiben keine Recovery-Blockade")


async def scheduling_and_extension():
    _bot, cog, guild, _other = await fixture()
    begins = cog._now() + 60
    plan = await cog.preview(guild)
    result = await cog.schedule(guild, starts_at=begins, duration_minutes=2, reason="Geplant", expected_hash=plan["hash"])
    assert result["phase"] == "scheduled" and not cog.busy(guild.id) and not mutations(guild)
    await invalid(cog.save_settings(guild, mode="hidden"), "Terminierte Einstellungen wurden geändert")
    await cog.tick_guild(guild)
    assert (await M.runtime(cog, guild))["phase"] == "scheduled"
    fresh = guild.add(M.TextChannel(guild, 1080, "vor-beginn-neu", guild.categories[0]))
    cog.test_clock[0] = begins + 20
    await cog.tick_guild(guild)
    result = await M.settle(cog, guild)
    assert result["phase"] == "active" and not fresh.permissions_for(guild.get_member(13)).send_messages
    assert result["ends_at"] == begins + 120, "Geplantes Ende wird bei kurzem Offline-Intervall nicht nach hinten verschoben"
    old_end = result["ends_at"]
    result = await cog.extend(guild, minutes=3, actor_id=11)
    assert result["ends_at"] == old_end + 180
    result = await cog.extend(guild, minutes=0, actor_id=11)
    assert result["ends_at"] == 0
    await invalid(cog.extend(guild, minutes=-1), "Negative Verlängerung akzeptiert")
    await stop(cog, guild)
    await cog.schedule(guild, starts_at=cog._now() + 60, duration_minutes=1)
    before = len(mutations(guild))
    cog.test_clock[0] += 600
    await cog.tick_guild(guild)
    result = await M.settle(cog, guild)
    assert result["phase"] == "idle" and len(mutations(guild)) == before
    assert result.get("history"), result
    await cog.schedule(guild, starts_at=cog._now() + 60)
    assert (await stop(cog, guild))["phase"] == "idle"
    cog.test_clock[0] += 120
    await cog.tick_guild(guild)
    assert (await M.runtime(cog, guild))["phase"] == "idle"
    await start(cog, guild, duration_minutes=1)
    cog.test_clock[0] += 61
    await cog.tick_guild(guild)
    assert (await M.settle(cog, guild))["phase"] == "idle"
    print("OK   Terminstart plant aktuelle Kanäle, Downtime überspringt abgelaufene Wartung, Ende/Verlängern/Abbrechen")


async def new_channels_and_parallel_actions():
    _bot, cog, guild, _other = await fixture()
    baseline = M.overwrite_snapshot(guild)
    # Drei Startversuche dürfen maximal eine Session und eine Mutationsserie erzeugen.
    results = await asyncio.gather(cog.start(guild), cog.start(guild), cog.start(guild), return_exceptions=True)
    assert sum(not isinstance(result, Exception) for result in results) == 1, results
    await M.settle(cog, guild)
    fresh = guild.add(M.TextChannel(guild, 1081, "während-wartung", guild.categories[0]))
    await cog.on_guild_channel_create(fresh)
    await M.settle(cog, guild)
    assert not fresh.permissions_for(guild.get_member(13)).send_messages
    assert fresh.permissions_for(guild.get_member(11)).send_messages
    assert str(fresh.id) in (await M.runtime(cog, guild))["journal"]
    await asyncio.gather(cog.stop(guild), cog.stop(guild), return_exceptions=True)
    assert (await M.settle(cog, guild))["phase"] == "idle"
    current = M.overwrite_snapshot(guild)
    assert all(current[cid] == entries for cid, entries in baseline.items())
    assert not fresh.overwrites
    print("OK   Gleichzeitige Aktionen serialisieren; neue Kanäle werden journalisiert und später restauriert")


async def staff_changes_and_offline_channels():
    for mode in ("readonly", "hidden"):
        bot, cog, guild, _other = await fixture(mode=mode)
        baseline = M.overwrite_snapshot(guild)
        await start(cog, guild)
        # Regelmäßige Konsistenzprüfung darf die Sprachsperre nicht versehentlich entfernen.
        await cog.tick_guild(guild)
        await M.settle(cog, guild)
        assert not guild.voice.permissions_for(guild.get_member(13)).connect
        promoted = guild.get_member(13)
        before = M.Member(guild, promoted.id, promoted.name, [guild.bypass])
        promoted._roles.add(guild.staff.id)
        await cog.on_member_update(before, promoted)
        await M.settle(cog, guild)
        assert guild.general.permissions_for(promoted).view_channel
        assert guild.general.permissions_for(promoted).send_messages
        assert guild.voice.permissions_for(promoted).connect
        assert not guild.private.permissions_for(promoted).view_channel
        former = guild.get_member(11)
        before = M.Member(guild, former.id, former.name, [guild.staff])
        former._roles.remove(guild.staff.id)
        await cog.on_member_update(before, former)
        await M.settle(cog, guild)
        assert not guild.general.permissions_for(former).send_messages
        assert guild.general.permissions_for(former).view_channel == (mode == "readonly")
        assert not guild.voice.permissions_for(former).connect
        # Während Downtime fehlen Gateway-Create-Events. Der Startscan muss das nachholen.
        fresh = guild.add(M.TextChannel(guild, 1082, "offline-erstellt", guild.categories[0]))
        restarted = await M.make_cog(bot)
        await restarted.cog_load()
        try:
            assert restarted.busy(guild.id), "cog_load hydriert den synchronen Busy-Cache aus Red-Config"
            await restarted.tick_guild(guild)
            await M.settle(restarted, guild)
            assert not fresh.permissions_for(former).send_messages
            assert fresh.permissions_for(promoted).send_messages
            assert not guild.private.permissions_for(promoted).view_channel
            await stop(restarted, guild)
            current = M.overwrite_snapshot(guild)
            assert all(current[cid] == entries for cid, entries in baseline.items())
            assert not fresh.overwrites
        finally:
            await restarted.cog_unload()
    print("OK   Staffrollen-Gewinn/-Entzug, periodischer Voice-Schutz und Kanäle aus Bot-Downtime bleiben sicher")


async def pending_staff_revocation_restore():
    for mode in ("readonly", "hidden"):
        _bot, cog, guild, _other = await fixture(mode=mode)
        baseline = M.overwrite_snapshot(guild)
        await start(cog, guild)
        former = guild.get_member(11)
        protected = "send_messages" if mode == "readonly" else "view_channel"
        assert getattr(guild.general.overwrites_for(former), protected) is True
        before = M.Member(guild, former.id, former.name, [guild.staff])
        former._roles.remove(guild.staff.id)
        guild.general.forbid.add("edit")
        await cog.on_member_update(before, former)
        result = await M.settle(cog, guild)
        assert result["phase"] == "activating"
        assert result["journal"][str(guild.general.id)]["status"] == "pending"
        assert result["journal"][str(guild.general.id)]["error"]
        assert getattr(guild.general.overwrites_for(former), protected) is True, "Discord hält nach 403 noch den früher angewandten Staff-Allow"
        guild.general.forbid.clear()
        result = await stop(cog, guild)
        assert result["phase"] == "idle"
        assert former not in guild.general.overwrites, "Restore muss den alten eigenen Staff-Allow auch bei nie angewandtem Folgeplan entfernen"
        assert M.overwrite_snapshot(guild) == baseline
    print("OK   Staffentzug mit fehlgeschlagenem Pending-Update restauriert auch den zuvor angewandten Member-Allow")


async def announcement_and_cache_preconditions():
    _bot, cog, guild, _other = await fixture()
    guild.chunked = False
    await invalid(cog.start(guild), "Unvollständiger Mitglieder-Cache darf private Staff-Ausnahmen nicht raten")
    assert not mutations(guild)
    guild.chunked = True
    guild.notice.forbid.add("send")
    result = await start(cog, guild)
    assert result["phase"] == "activating" and result["last_error"]
    assert not mutations(guild), "Sperren dürfen erst nach einer erreichbaren öffentlichen Wartungsankündigung beginnen"
    guild.notice.forbid.clear()
    await cog.tick_guild(guild)
    assert (await M.settle(cog, guild))["phase"] == "active"
    assert guild.notice.messages and not guild.general.permissions_for(guild.get_member(13)).send_messages
    await stop(cog, guild)
    print("OK   Unvollständige Mitgliederliste und unerreichbarer Hinweis verhindern ungesicherte Permission-Änderungen")


async def uncached_overwrite_targets():
    _bot, cog, guild, _other = await fixture()
    await cog.save_settings(guild, staff_role_ids=[])
    member, role = guild.get_member(14), guild.bypass
    guild.general.set_overwrites({
        member: discord.PermissionOverwrite(view_channel=False, send_messages=True),
        role: discord.PermissionOverwrite(view_channel=False, send_messages=True),
    })
    before = M.overwrite_snapshot(guild)
    guild.members.remove(member)
    guild.roles.remove(role)
    assert all(isinstance(target, discord.Object) for target in guild.general.overwrites)
    await start(cog, guild)
    targets = {target.id: (target, overwrite) for target, overwrite in guild.general.overwrites.items()}
    for target_id, target_type in ((member.id, discord.abc.User), (role.id, discord.Role)):
        target, overwrite = targets[target_id]
        assert target.type is target_type, "Cachemiss-Ziele behalten ihren Discord-Typ"
        assert overwrite.view_channel is False, "Bestehende Sichtverbote dürfen bei Cachemiss nicht verschwinden"
        assert overwrite.send_messages is False
    await stop(cog, guild)
    assert M.overwrite_snapshot(guild) == before, "Auch nicht gecachte Member-/Rollen-Overwrites werden vollständig restauriert"
    print("OK   Cachemiss-Overwrites behalten Rolle/Member-Typ und private Sichtverbote über Start und Restore")


async def privacy_preserves_concurrent_runtime():
    _bot, cog, guild, _other = await fixture()
    before = M.overwrite_snapshot(guild)
    await start(cog, guild, actor_id=11)
    snapshot_taken, release = asyncio.Event(), asyncio.Event()
    original_custom = cog.config.custom

    async def delayed_runtime_index():
        snapshot = await original_custom("RUNTIME").all()
        snapshot_taken.set()
        await release.wait()
        return snapshot

    def custom_scope(*args):
        if args == ("RUNTIME",):
            return types.SimpleNamespace(all=delayed_runtime_index)
        return original_custom(*args)

    cog.config.custom = custom_scope
    task = asyncio.create_task(cog.red_delete_data_for_user(requester="discord_deleted_user", user_id=11))
    try:
        await asyncio.wait_for(snapshot_taken.wait(), timeout=5)
        ended = await stop(cog, guild)
        assert ended["phase"] == "idle" and not ended["journal"]
        release.set()
        await asyncio.wait_for(task, timeout=5)
    finally:
        release.set()
        cog.config.custom = original_custom
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    state = await M.runtime(cog, guild)
    assert state["phase"] == "idle" and not state["journal"], "Datenschutz darf keine bereits beendete Wartung wiederbeleben"
    assert state["actor_id"] == 0
    assert all(entry.get("actor_id") != 11 for entry in state["history"])
    assert state["history"][-1]["event"] == "Wartung beendet", "Neuere Verlaufseinträge bleiben erhalten"
    assert M.overwrite_snapshot(guild) == before
    print("OK   Datenschutz anonymisiert den aktuellen Runtime-Zustand und bewahrt eine zwischenzeitliche Wiederherstellung")


async def notifications_and_backup():
    bot, cog, guild, other = await fixture(mention_everyone=True, log_channel_id=1006)
    await start(cog, guild, reason="Wartung @everyone <@14>", actor_id=11)
    pings = [message for message in guild.notice.messages if message.kwargs.get("allowed_mentions")
             and message.kwargs["allowed_mentions"].everyone]
    assert len(pings) == 1
    assert not pings[0].kwargs["allowed_mentions"].users and not pings[0].kwargs["allowed_mentions"].roles
    lightweight_wc = types.SimpleNamespace(pages={"maintenance": types.SimpleNamespace(owner=cog)},
                                           member_pages={})
    exported = await backup.build_export(lightweight_wc, guild, include_global=True)
    portable = exported["cogs"]["Maintenance"]
    assert portable["guild"]["mention_everyone"] is True
    assert not {"state", "journal", "runtime", "history", "phase"} & set(portable["guild"])
    assert "RUNTIME" not in json.dumps(exported)
    runtime_before = await M.runtime(cog, guild)
    injected = copy.deepcopy(exported)
    injected["cogs"]["Maintenance"]["guild"].update(state={"phase": "active"}, journal={"123": {}})
    plan = await backup.plan_import(lightweight_wc, other, injected)
    await backup.apply_import(lightweight_wc, other, plan, include_global=True)
    assert (await M.runtime(cog, other))["phase"] == "idle"
    assert await M.runtime(cog, guild) == runtime_before
    restarted = await M.make_cog(bot)
    await restarted.cog_load()
    try:
        await restarted.tick_guild(guild)
        await M.settle(restarted, guild)
        assert len(guild.notice.messages) == 1
        await stop(restarted, guild)
        assert len(guild.notice.messages) == 2 and guild.log.messages
        assert not guild.notice.messages[-1].kwargs["allowed_mentions"].everyone
        assert len([message for message in guild.notice.messages if message.sent_kwargs["allowed_mentions"].everyone]) == 1
    finally:
        await restarted.cog_unload()
    print("OK   Everyone nur einmal mit begrenzten AllowedMentions; End-/Logmeldung; Backup exportiert nur portable Einstellungen")


async def ambiguous_notice_failure():
    bot, cog, guild, _other = await fixture(mention_everyone=True)
    real_send = guild.notice.send

    async def accepted_then_error(*args, **kwargs):
        await real_send(*args, **kwargs)
        raise M.http_error(500)

    guild.notice.send = accepted_then_error
    result = await start(cog, guild)
    assert len(guild.notice.messages) == 1
    assert result["phase"] == "activating" and result["last_error"]
    assert not mutations(guild), "Unklarer Hinweis-Sendeausgang muss vor der ersten Permission-Änderung warten"
    guild.notice.send = real_send
    restarted = await M.make_cog(bot)
    await restarted.cog_load()
    try:
        await restarted.tick_guild(guild)
        result = await M.settle(restarted, guild)
        assert result["phase"] == "active" and mutations(guild), "Erst der erfolgreiche Hinweis-Retry darf die Sperre anwenden"
        assert sum(bool(message.sent_kwargs["allowed_mentions"].everyone)
                   for message in guild.notice.messages) == 1, "Unklarer Sendeausgang darf nach Neustart keinen zweiten Everyone-Ping erzeugen"
        await stop(restarted, guild)
    finally:
        await restarted.cog_unload()
    print("OK   Akzeptierter Hinweis mit anschließender HTTP500-Antwort erzeugt keinen erneuten Everyone-Ping")


async def layout_exclusion_and_preflight():
    bot, cog, guild, _other = await fixture()
    bot._cogs["ServerLayout"] = types.SimpleNamespace(running=lambda gid: gid == guild.id)
    await invalid(cog.start(guild), "Maintenance startet während ServerLayout arbeitet")
    assert not mutations(guild)
    bot._cogs.pop("ServerLayout")
    original = guild.bot_role._permissions
    guild.bot_role._permissions = discord.Permissions(view_channel=True, send_messages=True).value
    plan = await cog.preview(guild)
    assert plan["errors"], "Preview muss fehlende Rechte zur sicheren Wiederherstellung zeigen"
    await invalid(cog.start(guild), "Maintenance startet ohne Manage-Roles/Manage-Channels")
    guild.bot_role._permissions = original
    await start(cog, guild)
    from rc.serverlayout.serverlayout import ServerLayout, LoadError
    layouts = ServerLayout(bot)
    async def blocked_layout():
        try:
            await layouts.start_load(guild, "irrelevant", mode="merge", parts=["channels"], user=guild.get_member(1))
        except LoadError as exc:
            assert exc.key == "maintenance_active", exc.key
        else:
            raise AssertionError("ServerLayout muss während aktiver Wartung blockieren")
    await blocked_layout()
    # Persistierter Zustand schützt auch vor der Hydrierung des synchronen busy-Caches.
    real_busy = cog.busy
    cog.busy = lambda _gid: False
    await blocked_layout()
    cog.busy = real_busy
    await stop(cog, guild)
    print("OK   Preflight stoppt fehlende Botrechte; ServerLayout und Maintenance schließen konkurrierende Permission-Jobs aus")


async def main():
    assert Maintenance.__name__ == "Maintenance"
    for case in (permission_modes, preview_and_full_journal, restore_preserves_manual_changes,
                 exceptions_and_voice_switch, validation, rest_failures_and_restart,
                 partial_activation_restart, fetch_errors_and_deleted_channels,
                 scheduling_and_extension, new_channels_and_parallel_actions,
                 staff_changes_and_offline_channels, pending_staff_revocation_restore,
                 announcement_and_cache_preconditions, uncached_overwrite_targets,
                 privacy_preserves_concurrent_runtime,
                 notifications_and_backup, ambiguous_notice_failure, layout_exclusion_and_preflight):
        await case()
    print("ALLE MAINTENANCE-TESTS OK")


if __name__ == "__main__":
    asyncio.run(main())
