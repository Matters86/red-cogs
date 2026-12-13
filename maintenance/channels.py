"""Fresh channel reads across discord.py versions with unmodelled channel types.

No cache fallback and no process-wide library patches: only this cog's channel
listing uses the raw REST response if discord.py rejects an unknown channel.
"""
from __future__ import annotations

from dataclasses import dataclass

import discord


SUPPORTED = (discord.TextChannel, discord.VoiceChannel, discord.StageChannel,
             discord.ForumChannel, discord.CategoryChannel)
FACTORIES = {0: discord.TextChannel, 2: discord.VoiceChannel, 4: discord.CategoryChannel,
             5: discord.TextChannel, 13: discord.StageChannel, 15: discord.ForumChannel,
             16: discord.ForumChannel}


@dataclass(frozen=True)
class UnsupportedChannel:
    id: int
    name: str
    kind: int
    category_id: int | None
    system_area: bool = False


def supported(channel):
    return isinstance(channel, SUPPORTED)


def in_scope(channel, settings):
    if channel.id == settings.get("notice_channel_id"):
        return True
    excluded = set(settings.get("excluded_channel_ids") or [])
    if channel.id in excluded or channel.category_id in excluded:
        return False
    included = settings.get("included_category_ids") or []
    return not included or channel.category_id in included


def _snowflake(value):
    raw = str(value)
    if isinstance(value, bool) or not raw.isascii() or not raw.isdigit() or not 0 < int(raw) < 2**64:
        raise ValueError("Discord hat ungültige Kanaldaten geliefert. Bitte die Vorschau erneut laden.")
    return int(raw)


def _raw_channel(guild, state, data):
    if not isinstance(data, dict) or type(data.get("type")) is not int:
        raise ValueError("Discord hat unvollständige Kanaldaten geliefert. Die aktuelle Kanalliste konnte nicht vollständig geprüft werden.")
    cid = _snowflake(data.get("id"))
    if data.get("guild_id") is not None and _snowflake(data["guild_id"]) != guild.id:
        raise ValueError("Discord hat einen Kanal eines anderen Servers geliefert. Bitte erneut prüfen.")
    # Do not infer missing parent/overwrite fields: that could hide an unknown channel
    # behind a supposedly safe category exclusion or the explicit type-20 exception.
    kind = data["type"]
    factory = FACTORIES.get(kind)
    if ("permission_overwrites" not in data or not isinstance(data["permission_overwrites"], list)
            or (factory is None and "parent_id" not in data)):
        raise ValueError("Discord hat unvollständige Kanalrechte geliefert. Bitte die Vorschau erneut laden.")
    parent = _snowflake(data["parent_id"]) if data.get("parent_id") is not None else None
    name = str(data.get("name") or f"Kanal {cid}")[:100]
    if factory is not None:
        try:
            return factory(guild=guild, state=state, data=data)
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise ValueError("Discords Kanalrechte konnten nicht vollständig gelesen werden. Bitte erneut prüfen.") from exc
    return UnsupportedChannel(cid, name, kind, parent,
                              system_area=(kind == 20 and parent is None and not data["permission_overwrites"]))


async def fetch_channels(guild):
    """Return (fresh supported models, explicit unsupported descriptors)."""
    try:
        models = await guild.fetch_channels()
    except discord.InvalidData:
        state = getattr(guild, "_state", None)
        http = getattr(state, "http", None)
        if http is None or not callable(getattr(http, "get_all_guild_channels", None)):
            raise ValueError("Die Bot-Bibliothek kennt einen Discord-Kanaltyp noch nicht. Die aktuelle Kanalliste konnte nicht vollständig geladen werden.") from None
        data = await http.get_all_guild_channels(guild.id)
        if not isinstance(data, list):
            raise ValueError("Discord hat keine vollständige Kanalliste geliefert. Bitte erneut prüfen.")
        models = [_raw_channel(guild, state, item) for item in data]
    channels, unknown = [], []
    for channel in models:
        if isinstance(channel, UnsupportedChannel):
            unknown.append(channel)
        elif supported(channel):
            channels.append(channel)
        else:
            # Future versions may return partial objects instead of InvalidData.
            # Inspect the current REST payload rather than guessing absent fields.
            state = getattr(guild, "_state", None)
            http = getattr(state, "http", None)
            if http is None:
                raise ValueError("Ein nicht unterstützter Discord-Bereich konnte nicht vollständig geprüft werden.")
            data = await http.get_channel(channel.id)
            model = _raw_channel(guild, state, data)
            if isinstance(model, UnsupportedChannel):
                unknown.append(model)
            else:
                channels.append(model)
    return channels, unknown


def limitations(unknown, settings):
    errors, warnings = [], []
    for channel in unknown:
        label = f"„{channel.name}“ (Typ {channel.kind}, ID {channel.id})"
        if channel.system_area:
            warnings.append(f"Discord-Bereich {label} bleibt unverändert und kann weiter erreichbar sein. "
                            "Typ 20 wird als Server-Hub beobachtet. Für vollständige Wartung den Server-Hub in Discord ausschalten; seine Widgets werden durch die Kanalsperre nicht gesperrt.")
        elif not in_scope(channel, settings):
            warnings.append(f"Nicht unterstützter Discord-Bereich {label} liegt außerhalb der Wartungsauswahl und bleibt unverändert.")
        else:
            errors.append(f"Discord-Bereich {label} kann mit dieser Bot-Bibliothek noch nicht gesperrt werden. "
                          "Bitte die Auswahl auf unterstützte Kategorien begrenzen oder die Bot-Bibliothek aktualisieren.")
    return errors, warnings
