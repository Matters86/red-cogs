"""Serveraustritte für Bot-Owner mit sitzungsgebundener Vorschau."""
from __future__ import annotations

import asyncio
import secrets
from time import monotonic
from urllib.parse import urlencode

import aiohttp
import aiohttp_jinja2
import discord
from aiohttp import web

from . import drafts
from .access import form_values
from .server_departures_ui import render

PATH = "/servers"
TITLE = "Serververwaltung"
PREVIEW_TTL = 300
PREVIEW_FORM = "server-leave-preview"


def redirect(**query):
    location = f"{PATH}?{urlencode(query)}" if query else PATH
    raise web.HTTPSeeOther(location, headers={"Cache-Control": "no-store"})


class ServerDepartures:
    def __init__(self, webcore):
        self.webcore = webcore
        self.bot = webcore.bot
        self._lock = asyncio.Lock()
        self._guild_locks = {}
        self._departed = {}

    def operation_lock(self, guild_id):
        maintenance = self.bot.get_cog("Maintenance")
        if maintenance is not None:
            return maintenance.operation_lock(guild_id)
        return self._guild_locks.setdefault(guild_id, asyncio.Lock())

    def has_departed(self, guild):
        return self.bot.get_guild(guild.id) is not guild or self._departed.get(guild.id) is guild

    def _guilds(self):
        guilds = {guild.id: guild for guild in self.bot.guilds}
        # Discord bestätigt den HTTP-Aufruf vor dem Gateway-Ereignis. Ein alter
        # Cache-Eintrag darf deshalb nicht gleich wieder zur Auswahl stehen.
        self._departed = {gid: guild for gid, guild in self._departed.items() if guilds.get(gid) is guild}
        return {gid: guild for gid, guild in guilds.items() if gid not in self._departed}

    def _blocker(self, guild):
        if self.bot.user is None or getattr(guild, "unavailable", False):
            return "Discord meldet den Server derzeit als nicht verfügbar."
        if getattr(guild, "owner_id", None) == self.bot.user.id:
            return "Der Bot ist Inhaber dieses Servers. Übertrage zuerst die Serverinhaberschaft."
        maintenance = self.bot.get_cog("Maintenance")
        if maintenance is not None and maintenance.busy(guild.id):
            return "Beende zuerst den Wartungsmodus und warte auf die Wiederherstellung der Kanalrechte."
        layout = self.bot.get_cog("ServerLayout")
        if layout is not None and layout.running(guild.id):
            return "Auf diesem Server wird gerade ein Layout angewendet."
        return None

    async def _checked_blocker(self, guild, maintenance):
        reason = self._blocker(guild)
        if reason or maintenance is None:
            return reason
        # Auch eine gespeicherte Wartung berücksichtigen, bevor der Cog seinen
        # Arbeitsspeicher nach einem Neustart vollständig aufgebaut hat.
        phase = (await maintenance.snapshot(guild))["runtime"].get("phase")
        if phase == "scheduled":
            return "Brich zuerst die geplante Wartung ab."
        if phase in {"activating", "active", "recovering"}:
            return "Beende zuerst den Wartungsmodus und warte auf die Wiederherstellung der Kanalrechte."
        return self._blocker(guild)

    async def _selection(self, form):
        raw_ids = form_values(form, "guild_ids")
        if not raw_ids:
            redirect(err="Wähle mindestens einen Server aus.")
        guilds = self._guilds()
        selected = {}
        for raw in raw_ids:
            if not (0 < len(raw) <= 20 and raw.isascii() and raw.isdigit()):
                redirect(err="Die Auswahl enthält eine ungültige Server-ID.")
            guild = guilds.get(int(raw))
            if guild is None:
                redirect(err="Ein ausgewählter Server ist nicht mehr in der Serverliste. Bitte erneut auswählen.")
            selected[guild.id] = guild
        maintenance = self.bot.get_cog("Maintenance")
        for guild in selected.values():
            reason = await self._checked_blocker(guild, maintenance)
            if reason:
                redirect(err=f"{guild.name} · {reason}")
        return [{"id": guild.id, "name": guild.name} for guild in selected.values()]

    def _preview(self, request, user_id, token):
        plan = drafts.restore(self.webcore, request, 0, PREVIEW_FORM)
        if (plan.get("token") == token and plan.get("user_id") == user_id
                and plan["expires_at"] > monotonic()):
            return plan
        return None

    async def _leave_one(self, guild_id, user_id):
        async with self.operation_lock(guild_id):
            guild = self._guilds().get(guild_id)
            if guild is None:
                return False, "Der Server steht nicht mehr in der Serverliste."
            maintenance = self.bot.get_cog("Maintenance")
            reason = await self._checked_blocker(guild, maintenance)
            if reason:
                return False, reason
            if user_id not in self.bot.owner_ids:
                return False, "Die Aktion ist Bot-Ownern vorbehalten."
            if self.bot.get_guild(guild_id) is not guild:
                return False, "Die Serververbindung hat sich geändert. Bitte erneut auswählen."
            try:
                await guild.leave()
            except discord.Forbidden:
                return False, "Discord hat den Austritt verweigert."
            except discord.NotFound:
                return False, "Discord konnte den Server nicht mehr finden."
            except (discord.HTTPException, aiohttp.ClientError, TimeoutError, OSError):
                return False, "Discord konnte den Austritt nicht bestätigen. Prüfe den Serverstatus vor einem neuen Versuch."
            if self.bot.get_guild(guild_id) is guild:
                self._departed[guild_id] = guild
        return True, "Server verlassen."

    async def _post(self, request, user, csrf):
        form = await request.post()
        if form.get("csrf_token") != csrf:
            return self.webcore._error_page(request, "Abgelehnt", "Ungültiges CSRF-Token. Bitte neu laden.",
                                            status=400, active="servers")
        action = form.get("form")
        if action == "preview":
            servers = await self._selection(form)
            token = secrets.token_urlsafe(18)
            drafts.remember(self.webcore, request, 0, PREVIEW_FORM, {
                "token": token, "user_id": user["id"], "servers": servers,
                "expires_at": monotonic() + PREVIEW_TTL,
            })
            redirect(preview=token)

        if action not in ("confirm", "cancel"):
            redirect(err="Unbekannte Aktion.")
        plan = self._preview(request, user["id"], form.get("preview"))
        if plan is None:
            redirect(err="Diese Vorschau ist abgelaufen oder wurde bereits verwendet. Bitte erneut auswählen.")
        # Ohne await zwischen Prüfung und Verbrauch. Ein Doppelklick oder eine
        # wiederholte Übermittlung kann dieselbe Vorschau nicht erneut ausführen.
        drafts.discard(self.webcore, request, 0, PREVIEW_FORM)
        if action == "cancel":
            redirect(ok="Austritt abgebrochen.")

        results = []
        async with self._lock:
            for server in plan["servers"]:
                ok, message = await self._leave_one(server["id"], user["id"])
                results.append({**server, "ok": ok, "message": message})
                await self.webcore._audit(request, user, page="servers", guild_id=server["id"],
                                          guild_name=server["name"], action="leave", result=message,
                                          ok=ok, post_to_discord=False)
        token = plan["token"]
        drafts.remember(self.webcore, request, 0, f"server-leave-result:{token}", {
            "user_id": user["id"], "entries": results,
        })
        redirect(result=token)

    async def handle(self, request):
        user, denied = await self.webcore._require_owner_page(request)
        if denied is not None:
            return denied
        if user["id"] not in self.bot.owner_ids:
            return self.webcore._error_page(request, "Kein Zugriff", "Diese Seite ist dem Bot-Owner vorbehalten.",
                                            status=403, icon="bi-shield-lock")
        csrf = await self.webcore._csrf_token(request)
        request["webcore_csrf"] = csrf
        if request.method == "POST":
            return await self._post(request, user, csrf)

        preview = result = None
        if token := request.query.get("preview"):
            preview = self._preview(request, user["id"], token)
            if preview is None:
                redirect(err="Diese Vorschau ist abgelaufen oder wurde bereits verwendet. Bitte erneut auswählen.")
        if token := request.query.get("result"):
            stored = drafts.restore(self.webcore, request, 0, f"server-leave-result:{token}")
            if stored.get("user_id") == user["id"]:
                result = stored
        guilds = sorted(self._guilds().values(), key=lambda guild: (guild.name.casefold(), guild.id))
        servers = [{"id": guild.id, "name": guild.name, "members": guild.member_count,
                    "blocked": self._blocker(guild)} for guild in guilds]
        content = render(servers=servers, csrf=csrf, preview=preview, result=result)
        response = aiohttp_jinja2.render_template(
            "page.html", request, self.webcore._page_ctx(request, title=TITLE, content=content, active_page="servers"),
        )
        response.headers["Cache-Control"] = "no-store"
        return response
