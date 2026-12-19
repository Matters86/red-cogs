"""Serververwaltung über HTTP, mit simulierten Discord-Austritten."""
import asyncio
import re
from html.parser import HTMLParser
from types import SimpleNamespace
from unittest.mock import patch

import wc_harness as H
import discord
from aiohttp.test_utils import TestClient, TestServer
from multidict import MultiDict
from yarl import URL

from rc.maintenance.maintenance import Maintenance
from rc.serverlayout.serverlayout import LoadError, ServerLayout
from rc.webcore import server_departures


class FakeGuild(H.Guild):
    async def leave(self):
        self.bot.leave_calls.append(self.id)
        await asyncio.sleep(0)
        if self.id == 2000:
            response = SimpleNamespace(status=403, reason="Forbidden")
            raise discord.Forbidden(response, "Simulierte vertrauliche Discord-Antwort")
        self.bot.guilds.remove(self)


class Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.fields = MultiDict()
        self.links = set()
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"input", "button"} and "name" in attrs:
            self.fields.add(attrs["name"], attrs.get("value", ""))
        if tag == "a":
            self.links.add(attrs.get("href"))


def redirect(response, key):
    location = URL(response.headers.get("Location", ""))
    assert response.status == 303 and location.path == "/servers", (response.status, location)
    if key is not None:
        assert location.query.get(key), location
    return location


async def main():
    moved = FakeGuild(1000, "Austritt & Testserver")
    failed = FakeGuild(2000, "Fehler-Testserver")
    untouched = FakeGuild(3000, "Nicht ausgewählt")
    maintained = FakeGuild(4000, "Wartungsserver")
    restoring = FakeGuild(5000, "Layoutserver")
    guilds = [moved, failed, untouched, maintained, restoring]
    moved.members.append(H.Member(moved, 12, "Tom", [], admin=True))
    bot = H.FakeBot(guilds.copy())
    bot.leave_calls = []
    bot.owner_ids.add(14)
    for guild in guilds:
        guild.bot = bot
    wc = await H.make_webcore(bot)
    maintenance = Maintenance(bot)
    layout = ServerLayout(bot)
    for cog in (maintenance, layout):
        bot._cogs[cog.qualified_name] = cog
        cog._register_dashboard(wc)
    await wc.config.access_mode.set("admin")
    await wc.config.allowed_users.set([11])

    async with TestClient(TestServer(wc.app)) as client, TestClient(TestServer(wc.app)) as other:
        async def get(url="/servers", *, user=1, session=client, status=200):
            response = await session.get(url, headers={"X-Test-User": str(user)}, allow_redirects=False)
            html = await response.text()
            assert response.status == status, (url, user, response.status, html[:200])
            if status == 303:
                redirect(response, "err")
            return html

        page = Page(await get())
        csrf = page.fields["csrf_token"]
        assert sorted(page.fields.getall("guild_ids")) == [str(guild.id) for guild in guilds]
        assert page.fields["form"] == "preview"
        assert "/servers" in Page(await get("/")).links
        other_csrf = Page(await get(session=other)).fields["csrf_token"]
        assert other_csrf != csrf

        async def post(form, *, ids=(), preview=None, user=1, session=client, token=csrf):
            data = MultiDict({"form": form, "csrf_token": token})
            for guild_id in ids:
                data.add("guild_ids", str(guild_id))
            if preview is not None:
                data.add("preview", preview)
            return await session.post("/servers", data=data, headers={"X-Test-User": str(user)},
                                      allow_redirects=False)

        async def preview_for(*guild_ids):
            response = await post("preview", ids=guild_ids)
            location = redirect(response, "preview")
            return location, location.query["preview"]

        # Allowlist und Server-Admin haben Dashboard-Zugriff, erhalten hier jedoch 403.
        for user, existing_link in ((11, "/status"), (12, "/cogs/maintenance")):
            nav = Page(await get("/", user=user)).links
            assert existing_link in nav and "/servers" not in nav
            await get(user=user, status=403)
            for form in ("preview", "confirm", "cancel"):
                response = await post(form, ids=[moved.id], preview="falsch", user=user)
                assert response.status == 403
        assert (await post("preview", ids=[moved.id], token="falsch")).status == 400
        for ids in ((), ("1000x",), (moved.id, "1e10"), (moved.id, 9999)):
            redirect(await post("preview", ids=ids), "err")
        assert bot.guilds == guilds and not bot.leave_calls
        print("Owner-Navigation, Allowlist-/Admin-Sperre, CSRF und Zielvalidierung – OK")

        location, pending = await preview_for(untouched.id)
        for _ in range(2):
            html = await get(location)
            page = Page(html)
            assert "Auswahl bestätigen" in html
            assert {"confirm", "cancel"} <= set(page.fields.getall("form"))
            assert set(page.fields.getall("preview")) == {pending}
        await get(location, user=14, status=303)
        await get(location, session=other, status=303)
        assert (await post("confirm", preview=pending, token=other_csrf)).status == 400
        redirect(await post("confirm", preview=pending, user=14), "err")
        redirect(await post("confirm", preview=pending, session=other, token=other_csrf), "err")
        redirect(await post("confirm", preview="erfunden"), "err")
        redirect(await post("cancel", preview=pending), None)
        redirect(await post("confirm", preview=pending), "err")
        await get(location, status=303)

        with patch.object(server_departures, "monotonic", return_value=1000) as clock:
            location, expired = await preview_for(untouched.id)
            clock.return_value = 1299
            assert "Auswahl bestätigen" in await get(location)
            clock.return_value = 1301
            await get(location, status=303)
            redirect(await post("confirm", preview=expired), "err")
        assert bot.guilds == guilds and not bot.leave_calls
        print("Lesende Vorschau, Nutzer-/Sitzungsbindung, Verfall und Abbruch – OK")

        location, pending = await preview_for(moved.id, failed.id, maintained.id, restoring.id)
        preview_html = await get(location)
        assert "Auswahl bestätigen" in preview_html and "Austritt &amp; Testserver" in preview_html
        assert not bot.leave_calls
        # Beide Hindernisse entstehen erst nach der Vorschau. Die Wartung ist nur
        # gespeichert, wie nach einem Neustart vor dem Laden des Phasen-Caches.
        await maintenance.config.custom("RUNTIME", str(maintained.id)).state.set({"phase": "active"})
        layout._jobs[restoring.id] = SimpleNamespace(running=True)
        responses = await asyncio.gather(
            post("confirm", preview=pending, ids=[untouched.id]),
            post("confirm", preview=pending, ids=[untouched.id]),
        )
        locations = [redirect(response, None) for response in responses]
        assert sorted(tuple(location.query) for location in locations) == [("err",), ("result",)]
        result = next(location for location in locations if "result" in location.query)
        assert sorted(bot.leave_calls) == [moved.id, failed.id]
        assert bot.guilds == [failed, untouched, maintained, restoring]
        html = await get(result)
        assert "Ergebnis" in html
        rows = re.findall(r"<tr\b[^>]*>.*?</tr>", html, re.DOTALL)
        for expected_row in (("Austritt &amp; Testserver", "Verlassen"),
                             (failed.name, "Fehlgeschlagen", "Discord"),
                             (maintained.name, "Fehlgeschlagen", "Wartung"),
                             (restoring.name, "Fehlgeschlagen", "Layout angewendet")):
            assert any(all(text in row for text in expected_row) for row in rows), expected_row
        assert "Simulierte vertrauliche Discord-Antwort" not in html
        assert str(moved.id) not in Page(html).fields.getall("guild_ids")
        assert "Ergebnis" not in await get(result, user=14)
        assert "Ergebnis" not in await get(result, session=other)
        redirect(await post("confirm", preview=pending), "err")
        assert sorted(bot.leave_calls) == [moved.id, failed.id]
        entries = [entry for entry in await wc.config.audit()
                   if entry["page"] == "servers" and entry["action"] == "leave"]
        expected = {moved.id: True, failed.id: False, maintained.id: False, restoring.id: False}
        assert len(entries) == len(expected)
        assert {entry["guild_id"]: entry["ok"] for entry in entries} == expected
        assert all(entry["user_id"] == 1 and entry["guild_name"] and entry["result"] for entry in entries)
        print("Bestätigung, Teilfehler, aktuelle Sperren, Einmaligkeit und Audit – OK")

        async def verify_queued_action(guild, operation, error):
            entered, release = asyncio.Event(), asyncio.Event()

            async def leave_before_gateway_update():
                entered.set()
                await release.wait()

            _, pending = await preview_for(guild.id)
            with patch.object(guild, "leave", leave_before_gateway_update):
                leaving = asyncio.create_task(post("confirm", preview=pending))
                await asyncio.wait_for(entered.wait(), timeout=5)
                queued = asyncio.create_task(operation())
                try:
                    await asyncio.sleep(0)
                    assert not queued.done()
                finally:
                    release.set()
                response, outcome = await asyncio.wait_for(
                    asyncio.gather(leaving, queued, return_exceptions=True), timeout=5,
                )
            redirect(response, "result")
            assert isinstance(outcome, error), outcome
            assert guild in bot.guilds  # Der Gateway-Cache enthält noch das alte Objekt.
            assert str(guild.id) not in Page(await get()).fields.getall("guild_ids")
            return outcome

        outcome = await verify_queued_action(
            untouched, lambda: maintenance.schedule(untouched, starts_at=maintenance._now() + 60), ValueError,
        )
        assert "nicht mehr verfügbar" in str(outcome)
        assert (await maintenance.snapshot(untouched))["runtime"]["phase"] == "idle"

        # ServerLayout braucht den gemeinsamen Lock auch ohne Maintenance.
        bot._cogs.pop("Maintenance")

        async def layouts():
            return [{"id": "test", "name": "Testlayout"}]

        async def layout_preview(*args, **kwargs):
            return {}, {"actionable": True, "blockers": [], "mode": "merge", "parts": ["roles"]}

        with patch.object(layout, "layouts", layouts), patch.object(layout, "preview", layout_preview):
            outcome = await verify_queued_action(
                failed, lambda: layout.start_load(failed, "test", mode="merge", parts=["roles"], user=None),
                LoadError,
            )
        assert outcome.key == "server_departed"
        assert not layout.running(failed.id)
        print("Austritt, Wartungsplanung und Layout-Start sind auch bei verzögertem Discord-Cache getrennt – OK")

    print("ALLE SERVERVERWALTUNGS-TESTS OK")


asyncio.run(main())
