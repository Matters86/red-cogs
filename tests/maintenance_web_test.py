"""Wartungs-Dashboard im echten WebCore: Rechte, CSRF, Servergrenzen und sichere Formulare.

Der Core-Vertrag wird hier durch einen beobachtbaren Stub ersetzt. Discord-
Berechtigungsänderungen und Wiederherstellung prüft maintenance_test separat.
TestServer nutzt einen dynamischen lokalen Testport, keinen externen Dienst.
"""
import asyncio
import re
from copy import deepcopy
from datetime import datetime, timezone
from urllib.parse import unquote_plus

import live_harness as L
from aiohttp.test_utils import TestClient, TestServer
from rc.maintenance.dashboard import dashboard_handler, parse_start, _progress
from rc.maintenance.maintenance import Maintenance


class CoreStub:
    qualified_name = "Maintenance"

    def __init__(self, bot):
        self.bot = bot
        self.writes = []
        self.reads = []
        self.revisions = {g.id: 1 for g in bot.guilds}
        self.states = {g.id: {"phase": "idle"} for g in bot.guilds}
        self.settings = {g.id: {"mode": "readonly", "notice_channel_id": None,
            "staff_role_ids": [], "included_category_ids": [], "excluded_channel_ids": [],
            "log_channel_id": None, "mention_everyone": False, "announce_end": True,
            "lock_voice": True} for g in bot.guilds}
        self.preview_errors = []
        self.now = int(datetime(2027, 1, 1, tzinfo=timezone.utc).timestamp())

    async def dashboard_page(self, request):
        return await dashboard_handler(self, request)

    def _now(self):
        return self.now

    def token(self, guild):
        return f"plan-{guild.id}-{self.revisions[guild.id]}"

    async def snapshot(self, guild):
        self.reads.append(("snapshot", guild.id))
        return deepcopy({"settings": self.settings[guild.id], "runtime": self.states[guild.id]})

    async def preview(self, guild, *, mode=None):
        self.reads.append(("preview", guild.id))
        return {"mode": mode or self.settings[guild.id]["mode"], "hash": self.token(guild),
                "channels": [{"id": guild.id + 1, "name": "<img src=x onerror=alert(1)>", "kind": "text", "changes": 4}],
                "errors": list(self.preview_errors), "warnings": ["Warnung <script>alert(2)</script>"]}

    async def save_settings(self, guild, **settings):
        if self.states[guild.id]["phase"] != "idle":
            raise ValueError("Zuerst die Wartung vollständig beenden.")
        self.settings[guild.id].update(settings)
        self.revisions[guild.id] += 1
        self.writes.append(("settings", guild.id, deepcopy(settings)))

    def _validate_start(self, guild, args):
        if args["expected_hash"] != self.token(guild):
            raise ValueError("Die Vorschau ist veraltet. Bitte erneut prüfen.")
        if self.states[guild.id]["phase"] != "idle":
            raise ValueError("Es besteht bereits eine Wartung.")

    async def start(self, guild, **args):
        self._validate_start(guild, args)
        self.writes.append(("start", guild.id, deepcopy(args)))
        self.states[guild.id] = {"phase": "active", "started_at": self.now, **args}
        return deepcopy(self.states[guild.id])

    async def schedule(self, guild, *, starts_at, **args):
        self._validate_start(guild, args)
        self.writes.append(("schedule", guild.id, {"starts_at": starts_at, **deepcopy(args)}))
        self.states[guild.id] = {"phase": "scheduled", "scheduled_at": starts_at, **args}
        return deepcopy(self.states[guild.id])

    async def stop(self, guild, *, actor_id=0):
        self.writes.append(("stop", guild.id, {"actor_id": actor_id}))
        self.states[guild.id] = {"phase": "idle"}
        return deepcopy(self.states[guild.id])

    async def extend(self, guild, *, minutes, actor_id=0):
        if self.states[guild.id]["phase"] != "active":
            raise ValueError("Nur eine aktive Wartung lässt sich verlängern.")
        self.writes.append(("extend", guild.id, {"minutes": minutes, "actor_id": actor_id}))
        return deepcopy(self.states[guild.id])


async def main():
    runtime = {"phase": "active", "journal": {}}
    revision = _progress(runtime)["revision"]
    assert _progress(dict(runtime))["revision"] == revision
    error_revision = _progress({**runtime, "last_error": "Discord-Bereich kann nicht geprüft werden </script>"})["revision"]
    warning_revision = _progress({**runtime, "warnings": ["Server-Hub bleibt erreichbar"]})["revision"]
    assert revision != error_revision != warning_revision
    assert re.fullmatch(r"[0-9a-f]{64}", error_revision)
    print("Statuspoll erkennt neue Fehler und Einschränkungen auch ohne Phasenwechsel – OK")
    bot = L.H.FakeBot(L.H.build_world())
    wc = await L.H.make_webcore(bot)
    cog = CoreStub(bot)
    # Die echte Registrierung muss alle Massenaktionen auf Bearbeiten belassen.
    Maintenance._register_dashboard(cog, wc)
    assert not wc.pages["maintenance"].supports_operate
    guild, foreign = bot.guilds
    cog.states[foreign.id] = {"phase": "active", "reason": "FREMDER-SERVER-GEHEIM"}
    await wc.config.role_perms.set({"1000": {
        "1101": {"maintenance": "edit"}, "1102": {"maintenance": "operate"},
        "1104": {"maintenance": "view"}}})
    client = TestClient(TestServer(wc.app))
    second = TestClient(TestServer(wc.app))
    await client.start_server()
    await second.start_server()
    tokens = {}

    async def page(uid=11, params=None, session=None):
        response = await (session or client).get("/cogs/maintenance", params={"guild": "1000", **(params or {})},
            headers={"X-Test-User": str(uid)}, allow_redirects=False)
        text = await response.text()
        match = re.search(r"name='csrf_token' value='([^']+)'", text)
        if match and session is None:
            tokens[uid] = match.group(1)
        return response, text

    async def post(uid, form, values=None, token=None):
        if uid not in tokens:
            await page(uid)
        response = await client.post("/cogs/maintenance", headers={"X-Test-User": str(uid)},
            data={"csrf_token": token if token is not None else tokens.get(uid) or next(iter(tokens.values()), ""),
                  "guild": "1000", "form": form, **(values or {})}, allow_redirects=False)
        return response, unquote_plus(response.headers.get("Location", ""))

    try:
        response, text = await page(99)
        assert response.status == 403 and not cog.reads and not cog.writes
        for uid in (11, 12, 13, 1):
            response, text = await page(uid, {"preview": "1", "tab": "starten"})
            assert response.status == 200, (uid, response.status, text[:200])
            assert "Vorschau-Prüfsumme" not in text
            assert "tb-guild" in text and "name='guild'" in text
            assert "&lt;img src=x" in text and "<img src=x" not in text
            assert "Warnung &lt;script&gt;" in text and "<script>alert(2)" not in text
            if uid in (12, 13):
                assert "value='start'" not in text and "value='schedule'" not in text
                assert "value='settings'" not in text and "Bearbeiten" in text
                assert "plan-1000-1" not in text
            else:
                assert "value='start'" in text and "value='schedule'" in text and "value='settings'" in text
                assert "name='hash' value='plan-1000-1'" in text
                assert "öffentlichen Wartungskanal wählen" in text and "— kein Hinweis —" not in text
                assert re.search(r"<select[^>]+name='notice_channel_id'[^>]*\brequired", text)
        response, text = await page(11, {"form": "start", "hash": cog.token(guild), "status": "json"})
        assert response.status == 200 and response.content_type == "application/json"
        assert response.headers["Cache-Control"] == "private, no-store"
        assert (await response.json())["phase"] == "idle" and not cog.writes
        for uid in (11, 12, 13):
            before = len(cog.reads)
            response, text = await page(uid, {"guild": "2000", "status": "json"})
            assert response.status in (302, 403) and "FREMDER-SERVER-GEHEIM" not in text
            assert not any(gid == 2000 for _, gid in cog.reads[before:])
        print("Ansehen/Bedienen/Bearbeiten, globaler Serverwechsel, GET ohne Mutationen, Status-API und HTML-Escaping – OK")

        payloads = {"settings": {"mode": "hidden"}, "start": {"hash": cog.token(guild)},
                    "schedule": {"hash": cog.token(guild), "starts_at": "2027-01-03T18:00"},
                    "stop": {}, "extend": {"minutes": "30"}}
        before = deepcopy(cog.states)
        for uid in (12, 13):
            for action, values in payloads.items():
                response, _ = await post(uid, action, values)
                assert response.status in (302, 403) and not cog.writes and cog.states == before
        for action, values in payloads.items():
            response, _ = await post(11, action, values, token="wrong")
            assert response.status == 400 and not cog.writes
            response, _ = await post(11, action, {**values, "guild": "2000"})
            assert response.status in (302, 403) and not cog.writes
        # Auch Bot-Owner dürfen keinen unbekannten Zielserver unterschieben.
        response, location = await post(1, "start", {"guild": "9999", "hash": cog.token(guild)})
        assert response.status == 302 and "err=" in location and not cog.writes
        # Token einer anderen Sitzung wird zentral abgelehnt.
        response, text = await page(11, session=second)
        token_second = re.search(r"name='csrf_token' value='([^']+)'", text).group(1)
        assert token_second != tokens[11]
        response, _ = await post(11, "start", {"hash": cog.token(guild)}, token=token_second)
        assert response.status == 400 and not cog.writes
        print("Alle Massenaktionen brauchen Bearbeiten; CSRF, getrennte Sitzungen und manipulierte Zielserver – OK")

        for action, values in (
            ("start", {}), ("start", {"hash": "alter-plan"}),
            *(("start", {"hash": cog.token(guild), "duration_minutes": raw}) for raw in ("-1", "525601", "1.5", "falsch")),
            ("start", {"hash": cog.token(guild), "reason": "a" * 1001}),
            *(("schedule", {"hash": cog.token(guild), "starts_at": raw}) for raw in
              ("2027-03-28T02:30", "2027-10-31T02:30", "2026-12-31T18:00", "2029-01-01T18:00", "falsch")),
            ("settings", {"mode": "falsch"}),
            ("settings", {"mode": "readonly", "staff_role_ids": "2101"}),
            ("settings", {"mode": "readonly", "included_category_ids": "2090"}),
            ("settings", {"mode": "readonly", "excluded_channel_ids": "2001"}),
            ("settings", {"mode": "readonly", "notice_channel_id": "2001"}),
            ("settings", {"mode": "readonly", "log_channel_id": "2001"}),
        ):
            response, location = await post(11, action, values)
            assert response.status == 302 and "err=" in location and not cog.writes, (action, values, location)
        assert parse_start("2027-01-03T18:00") == int(datetime(2027, 1, 3, 17, tzinfo=timezone.utc).timestamp())
        assert parse_start("2027-10-31T02:30+02:00") + 3600 == parse_start("2027-10-31T02:30+01:00")
        cog.preview_errors = ["Bot-Rechte fehlen <b>"]
        response, text = await page(11, {"preview": "1"})
        assert response.status == 200 and "Bot-Rechte fehlen &lt;b&gt;" in text and "value='start'" not in text
        cog.preview_errors = []
        print("Vorschaupflicht, veralteter Hash, Grenzen, fremde IDs und Sommer-/Winterzeit – OK")

        old_hash = cog.token(guild)
        response, location = await post(11, "settings", {"mode": "hidden", "staff_role_ids": ["1101", "1102"],
            "included_category_ids": "1090", "excluded_channel_ids": ["1002", "1050"],
            "notice_channel_id": "1003", "log_channel_id": "1004", "lock_voice": "on", "announce_end": "on"})
        assert response.status == 302 and "ok=" in location
        settings = cog.settings[1000]
        assert settings["mode"] == "hidden" and settings["staff_role_ids"] == [1101, 1102]
        assert settings["excluded_channel_ids"] == [1002, 1050] and settings["included_category_ids"] == [1090]
        assert settings["notice_channel_id"] == 1003 and settings["log_channel_id"] == 1004
        assert settings["lock_voice"] and settings["announce_end"] and not settings["mention_everyone"]
        count = len(cog.writes)
        response, location = await post(11, "start", {"hash": old_hash})
        assert "err=" in location and len(cog.writes) == count
        response, location = await post(11, "schedule", {"hash": cog.token(guild), "reason": "Geplant <b>",
            "duration_minutes": "120", "starts_at": "2027-10-31T02:30+01:00", "actor_id": "1"})
        assert response.status == 302 and "ok=" in location
        assert cog.writes[-1] == ("schedule", 1000, {"starts_at": parse_start("2027-10-31T02:30+01:00"),
            "reason": "Geplant <b>", "duration_minutes": 120, "actor_id": 11, "expected_hash": cog.token(guild)})
        response, text = await page(11)
        assert "Planung absagen" in text and "value='settings'" not in text
        response, location = await post(11, "stop", {"actor_id": "1"})
        assert "ok=" in location and cog.writes[-1] == ("stop", 1000, {"actor_id": 11})
        response, location = await post(11, "start", {"hash": cog.token(guild), "reason": "Update <script>",
            "duration_minutes": "0", "actor_id": "1"})
        assert "ok=" in location and cog.writes[-1][2]["actor_id"] == 11 and cog.writes[-1][2]["duration_minutes"] == 0
        cog.states[1000].update(journal={"1001": {"name": "Kanal <b>", "status": "applied", "error": "Fehler <img>"}},
            warnings=["Warnung <b>"], last_error="Störung <script>",
            history=[{"at": cog.now, "event": "started", "reason": "Grund <b>", "actor_id": 11},
                     {"at": cog.now, "event": "stop", "reason": "Unbekannter Nutzer", "actor_id": 777}])
        guild.get_member(11).display_name = "Lena <img>"
        response, text = await page(11)
        assert response.status == 200 and "Wartung beenden" in text and "Dauer ändern" in text
        assert "Update &lt;script&gt;" in text and "Störung &lt;script&gt;" in text and "Grund &lt;b&gt;" in text
        assert "Kanal &lt;b&gt;" in text and "Fehler &lt;img&gt;" in text and "maintenance-live" in text
        assert "Lena &lt;img&gt; (11)" in text and "<div class='wc-msg'>777</div>" in text
        guild.get_member(11).display_name = "Lena"
        response, text = await page(13, {"status": "json"})
        status = await response.json()
        assert status["phase"] == "active" and status["done"] == 1 and status["errors"] == 1
        response, location = await post(11, "extend", {"minutes": "0", "actor_id": "1"})
        assert "ok=" in location and cog.writes[-1] == ("extend", 1000, {"minutes": 0, "actor_id": 11})
        response, location = await post(11, "extend", {"minutes": "525601"})
        assert "err=" in location and cog.writes[-1][0] == "extend"
        cog.states[1000]["phase"] = "recovering"
        response, text = await page(11)
        assert "Wiederherstellung erneut versuchen" in text and "Dauer ändern" not in text
        response, location = await post(11, "stop")
        assert "ok=" in location and cog.states[1000]["phase"] == "idle"
        # Rechte werden bei jedem Request neu geprüft, auch nach Entzug einer Rolle.
        guild.get_member(11).roles = [guild.default_role]
        count = len(cog.writes)
        response, _ = await post(11, "start", {"hash": cog.token(guild)})
        assert response.status in (302, 403) and len(cog.writes) == count
        print("Einstellungen, Start/Planung mit Hash, Actor aus Login, Absagen, Verlängern, Wiederherstellung und Rollenentzug – OK")
    finally:
        await client.close()
        await second.close()
        wc.unregister_owner(cog)
        await wc.cog_unload()


if __name__ == "__main__":
    asyncio.run(main())
