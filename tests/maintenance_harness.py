"""Maintenance mit echter Red-Config und Discord-eigener Permission-Auflösung.

Nur REST-Aufrufe werden simuliert. Rollen-/Member-Overwrites, Administratoren,
implizite Rechte und Thread-Vererbung berechnet die installierte discord.py-Version.
"""
import asyncio
import copy
import itertools
import types

import bootstrap  # zuerst: isolierte Red-Instanz, kein produktiver Config-Zugriff
import discord
import wc_harness as H


ROOT = bootstrap.ROOT
_ids = itertools.count(80_000_000)


def http_error(status=403):
    response = types.SimpleNamespace(status=status, reason="Simulierter REST-Fehler")
    cls = {403: discord.Forbidden, 404: discord.NotFound}.get(status, discord.HTTPException)
    return cls(response, {"message": "Simulierter REST-Fehler", "code": 50013})


class Role(discord.Role):
    def __init__(self, guild, rid, name, position=1, **permissions):
        super().__init__(guild=guild, state=None,
                         data={"id": str(rid), "name": name, "position": position,
                               "permissions": str(discord.Permissions(**permissions).value),
                               "color": 0, "hoist": False, "managed": False,
                               "mentionable": False, "flags": 0})


class Member(discord.Member):
    # User-bezogene Properties benötigen hier keine Gateway-ConnectionState.
    id = name = display_name = bot = mention = None

    def __init__(self, guild, uid, name, roles=(), *, bot=False):
        self.guild, self.id = guild, uid
        self.name = self.display_name = name
        self.bot, self.mention = bot, f"<@{uid}>"
        self._roles = discord.utils.SnowflakeList(role.id for role in roles)

    def is_timed_out(self):
        return False

    def __hash__(self):
        return hash(self.id)

    def __eq__(self, other):
        return isinstance(other, discord.Member) and self.id == other.id

    def __repr__(self):
        return f"<Member id={self.id} name={self.name!r}>"


class Message:
    def __init__(self, channel, content, kwargs):
        self.id, self.channel, self.guild = next(_ids), channel, channel.guild
        self.content, self.kwargs = content or "", kwargs
        self.sent_kwargs = copy.copy(kwargs)
        self.embeds = kwargs.get("embeds") or ([kwargs["embed"]] if kwargs.get("embed") else [])
        self.author = channel.guild.me

    async def edit(self, **kwargs):
        self.kwargs.update(kwargs)
        self.content = kwargs.get("content", self.content)
        return self

    @property
    def jump_url(self):
        return f"https://discord.com/channels/{self.guild.id}/{self.channel.id}/{self.id}"


class RestMixin:
    def _init_rest(self, guild, cid, name, category=None):
        self.guild, self.id, self.name = guild, cid, name
        self._state = None
        self.category_id = category.id if category else None
        self.position, self.nsfw, self._overwrites = 0, False, []
        self.forbid, self.fail_next, self.calls = set(), {}, []
        self.messages, self.before_edit = [], None

    def set_overwrites(self, overwrites):
        self._fill_overwrites({"permission_overwrites": [
            {"id": str(target.id), "type": 0 if (isinstance(target, discord.Role)
                                                or getattr(target, "type", None) is discord.Role) else 1,
             "allow": str(overwrite.pair()[0].value), "deny": str(overwrite.pair()[1].value)}
            for target, overwrite in overwrites.items()]})

    def _error(self, operation):
        queue = self.fail_next.get(operation)
        if queue:
            raise queue.pop(0)
        if operation in self.forbid:
            raise http_error()

    async def edit(self, *, reason=None, **kwargs):
        if self.before_edit is not None:
            await self.before_edit(self, kwargs)
        self.calls.append(("edit", copy.deepcopy({k: v for k, v in kwargs.items() if k != "overwrites"})))
        self.guild.calls.append(("edit", self.id))
        self._error("edit")
        if "overwrites" in kwargs:
            self.set_overwrites(kwargs.pop("overwrites"))
        if kwargs.pop("sync_permissions", False) and self.category is not None:
            self.set_overwrites(self.category.overwrites)
        for key, value in kwargs.items():
            setattr(self, key, value)
        return self

    async def set_permissions(self, target, *, overwrite=None, reason=None, **permissions):
        self._error("set_permissions")
        current = self.overwrites
        if permissions:
            overwrite = discord.PermissionOverwrite(**permissions)
        if overwrite is None:
            current.pop(target, None)
        else:
            current[target] = overwrite
        return await self.edit(overwrites=current, reason=reason)

    async def send(self, content=None, **kwargs):
        self._error("send")
        self.guild.calls.append(("send", self.id))
        message = Message(self, content, kwargs)
        self.messages.append(message)
        return message

    async def fetch_message(self, message_id):
        self._error("fetch_message")
        found = next((message for message in self.messages if message.id == message_id), None)
        if found is None:
            raise http_error(404)
        return found

    async def history(self, *, limit=100, **kwargs):
        self._error("history")
        for message in list(reversed(self.messages))[:limit]:
            yield message


class TextChannel(RestMixin, discord.TextChannel):
    def __init__(self, guild, cid, name, category=None):
        self._init_rest(guild, cid, name, category)
        self._type = discord.ChannelType.text.value
        self.topic, self.slowmode_delay, self.last_message_id = None, 0, None


class VoiceChannel(RestMixin, discord.VoiceChannel):
    members = None

    def __init__(self, guild, cid, name, category=None):
        self._init_rest(guild, cid, name, category)
        self._type = discord.ChannelType.voice.value
        self.bitrate, self.user_limit, self.members = 64000, 0, []


class CategoryChannel(RestMixin, discord.CategoryChannel):
    def __init__(self, guild, cid, name):
        self._init_rest(guild, cid, name)


class ForumChannel(RestMixin, discord.ForumChannel):
    def __init__(self, guild, cid, name, category=None):
        self._init_rest(guild, cid, name, category)
        self._type = discord.ChannelType.forum.value


class Thread(discord.Thread):
    def __init__(self, guild, cid, name, parent):
        self.guild, self.id, self.name, self.parent_id = guild, cid, name, parent.id
        self._type = discord.ChannelType.public_thread
        self.archived, self.locked = False, False


class Guild:
    def __init__(self, gid, name):
        self.id, self.name, self.owner_id = gid, name, 1
        self.roles, self.members, self._channels, self.threads, self.calls = [], [], {}, [], []
        self.forbid, self.fail_next = set(), {}
        self.default_role = Role(self, gid, "@everyone", 0, view_channel=True,
                                 send_messages=True, send_messages_in_threads=True,
                                 create_public_threads=True, create_private_threads=True,
                                 read_message_history=True, add_reactions=True, connect=True,
                                 speak=True, stream=True, use_voice_activation=True)
        self.staff = Role(self, gid + 101, "Support", 5)
        self.bypass = Role(self, gid + 102, "VIP", 2)
        self.bot_role = Role(self, gid + 103, "Bot", 20, administrator=True)
        self.roles.extend([self.default_role, self.staff, self.bypass, self.bot_role])
        self.me = Member(self, 999, "Bot", [self.bot_role], bot=True)
        self.members = [Member(self, 1, "Owner"), Member(self, 11, "Support", [self.staff]),
                        Member(self, 12, "Mehrere Rollen", [self.staff, self.bypass]),
                        Member(self, 13, "VIP", [self.bypass]), Member(self, 14, "Mitglied"), self.me]
        self.member_count, self.chunked, self.unavailable = len(self.members), True, False
        category = self.add(CategoryChannel(self, gid + 90, "Öffentlich"))
        other = self.add(CategoryChannel(self, gid + 91, "Ausnahme"))
        self.general = self.add(TextChannel(self, gid + 1, "allgemein", category))
        self.notice = self.add(TextChannel(self, gid + 2, "hinweise", category))
        self.private = self.add(TextChannel(self, gid + 3, "privat", category))
        self.voice = self.add(VoiceChannel(self, gid + 50, "Lobby", category))
        self.forum = self.add(ForumChannel(self, gid + 60, "Forum", category))
        self.excluded = self.add(TextChannel(self, gid + 4, "ausnahme", other))
        self.uncategorized = self.add(TextChannel(self, gid + 5, "ohne-kategorie"))
        self.log = self.add(TextChannel(self, gid + 6, "logs", other))
        self.private.set_overwrites({self.default_role: discord.PermissionOverwrite(view_channel=False)})
        self.general.set_overwrites({
            self.bypass: discord.PermissionOverwrite(view_channel=True, send_messages=True, send_messages_in_threads=True,
                                                      create_public_threads=True, add_reactions=True),
            self.get_member(14): discord.PermissionOverwrite(view_channel=True, send_messages=True,
                                                             send_messages_in_threads=True)})
        self.voice.set_overwrites({self.bypass: discord.PermissionOverwrite(connect=True)})
        self.voice.members = [self.get_member(13)]
        self.threads.append(Thread(self, gid + 70, "Diskussion", self.general))

    def add(self, channel):
        self._channels[channel.id] = channel
        return channel

    @property
    def _members(self):
        return {member.id: member for member in self.members}

    @property
    def _roles(self):
        return {role.id: role for role in self.roles}

    @property
    def channels(self):
        return list(self._channels.values())

    @property
    def categories(self):
        return [c for c in self.channels if isinstance(c, discord.CategoryChannel)]

    @property
    def text_channels(self):
        return [c for c in self.channels if isinstance(c, discord.TextChannel)]

    @property
    def voice_channels(self):
        return [c for c in self.channels if isinstance(c, discord.VoiceChannel)]

    @property
    def forums(self):
        return [c for c in self.channels if isinstance(c, discord.ForumChannel)]

    def get_channel(self, cid):
        return self._channels.get(cid)

    def get_channel_or_thread(self, cid):
        return self.get_channel(cid) or next((thread for thread in self.threads if thread.id == cid), None)

    def get_role(self, rid):
        return next((role for role in self.roles if role.id == rid), None)

    def get_member(self, uid):
        return next((member for member in self.members if member.id == uid), None)

    def _error(self, operation):
        if self.fail_next.get(operation):
            raise self.fail_next[operation].pop(0)
        if operation in self.forbid:
            raise http_error()

    async def fetch_channels(self):
        self.calls.append(("fetch_channels", self.id))
        self._error("fetch_channels")
        return self.channels

    async def fetch_channel(self, cid):
        self.calls.append(("fetch_channel", cid))
        self._error("fetch_channel")
        found = self.get_channel_or_thread(cid)
        if found is None:
            raise http_error(404)
        return found

    async def chunk(self, *, cache=True):
        return list(self.members)


class FakeBot(H.FakeBot):
    def __init__(self, guilds):
        super().__init__(guilds)
        self.loop = asyncio.get_running_loop()
        self.intents = discord.Intents.all()

    def is_ready(self):
        return True

    async def wait_until_ready(self):
        pass

    def get_channel(self, cid):
        return next((guild.get_channel_or_thread(cid) for guild in self.guilds
                     if guild.get_channel_or_thread(cid) is not None), None)


def build_world():
    return [Guild(1000, "Testserver"), Guild(2000, "Anderer Server")]


async def make_cog(bot, *, reset=False):
    from rc.maintenance.maintenance import Maintenance
    cog = Maintenance(bot)
    if reset:
        await cog.config.clear_all()
    bot._cogs["Maintenance"] = cog
    cog.test_clock = [1_800_000_000.0]
    cog._now = lambda: cog.test_clock[0]
    return cog


async def make_app():
    bot = FakeBot(build_world())
    wc = await H.make_webcore(bot)
    cog = await make_cog(bot, reset=True)
    cog._register_dashboard(wc)
    return wc, bot, wc.app, cog


async def runtime(cog, guild):
    return (await cog.snapshot(guild))["runtime"]


async def settle(cog, guild):
    """Wartet ausschließlich auf bereits gestartete Core-Jobs, ohne Timer/Schlaf."""
    for _ in range(20):
        await asyncio.sleep(0)
        task = cog._jobs.get(guild.id)
        if task is None:
            return await runtime(cog, guild)
        await asyncio.wait_for(asyncio.shield(task), timeout=5)
        if cog._jobs.get(guild.id) is task and task.done():
            return await runtime(cog, guild)
    raise AssertionError("Maintenance-Job-Kette beendet sich nicht")


def overwrite_snapshot(guild):
    return {str(channel.id): {str(target.id): (ow.pair()[0].value, ow.pair()[1].value)
                              for target, ow in channel.overwrites.items()}
            for channel in guild.channels}
