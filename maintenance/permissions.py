"""Temporäre Kanalrechte mit gezielter, konfliktbewahrender Wiederherstellung."""
from __future__ import annotations

import copy
import hashlib
import json

import discord

WRITE_FLAGS = tuple(name for name in (
    "send_messages", "send_messages_in_threads", "create_public_threads",
    "create_private_threads", "add_reactions", "use_application_commands",
    "send_voice_messages", "send_polls", "use_external_apps",
) if name in discord.Permissions.VALID_FLAGS)
MAX_OVERWRITES = 100


def is_role(target):
    return (isinstance(target, discord.Role) or getattr(target, "type", None) is discord.Role
            or (hasattr(target, "permissions") and not hasattr(target, "roles")))


def target_key(target):
    return f"{'r' if is_role(target) else 'm'}:{target.id}"


def encode(overwrites):
    return {target_key(target): [int(ow.pair()[0].value), int(ow.pair()[1].value)]
            for target, ow in overwrites.items()}


def resolve(guild, key):
    kind, ident = key.split(":", 1)
    if kind == "r":
        return guild.get_role(int(ident)) or discord.Object(id=int(ident), type=discord.Role)
    return guild.get_member(int(ident)) or discord.Object(id=int(ident), type=discord.User)


def unpack(pair):
    return discord.PermissionOverwrite.from_pair(discord.Permissions(int(pair[0])), discord.Permissions(int(pair[1])))


def decode(guild, data):
    return {target: unpack(pair) for key, pair in data.items()
            if (target := resolve(guild, key)) is not None}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def flags_for(channel, settings):
    voice = isinstance(getattr(channel, "channel", channel), (discord.VoiceChannel, discord.StageChannel))
    notice = channel.id == settings.get("notice_channel_id")
    if settings.get("mode") == "hidden" and not notice:
        return ("view_channel", "connect") if voice and settings.get("lock_voice", True) else ("view_channel",)
    flags = list(WRITE_FLAGS)
    if voice and settings.get("lock_voice", True):
        flags.append("connect")
    return tuple(flags)


def selected(channel, settings):
    if isinstance(channel, (discord.CategoryChannel, discord.Thread)):
        return False
    if channel.id == settings.get("notice_channel_id"):
        return True
    category_id = getattr(channel, "category_id", None)
    excluded = set(settings.get("excluded_channel_ids") or [])
    if channel.id in excluded or category_id in excluded:
        return False
    included = settings.get("included_category_ids") or []
    return not included or category_id in included


def staff_member(member, settings, owner_ids=()):
    return (member.id in owner_ids or member.id == getattr(member.guild, "owner_id", None)
            or getattr(member.guild_permissions, "administrator", False)
            or any(role.id in (settings.get("staff_role_ids") or []) for role in member.roles))


def plan_channel(channel, settings, *, owner_ids=(), members=None):
    """Alle Zielrechte gemeinsam planen, damit Rollen-Allows die Sperre nicht umgehen.

    Wartungsausnahmen für Mitglieder werden ausschließlich aus deren bisherigen
    effektiven Rechten abgeleitet. Eine Teamrolle erhält nie pauschal neue Sichtrechte.
    """
    guild = channel.guild
    flags = flags_for(channel, settings)
    original = channel.overwrites
    final = {target: copy.deepcopy(ow) for target, ow in original.items()}
    staff_roles = set(settings.get("staff_role_ids") or [])
    exceptions = [member for member in (members if members is not None else guild.members)
                  if staff_member(member, settings, owner_ids) or member.id == guild.me.id]
    exception_ids = {member.id for member in exceptions}
    for target, overwrite in final.items():
        exempt = (target.id in staff_roles or getattr(getattr(target, "permissions", None), "administrator", False)) if is_role(target) else target.id in exception_ids
        if exempt:
            continue
        for flag in flags:
            if getattr(overwrite, flag) is True:
                setattr(overwrite, flag, False)
    everyone = final.setdefault(guild.default_role, discord.PermissionOverwrite())
    for flag in flags:
        setattr(everyone, flag, False)
    for member in exceptions:
        # Admins already bypass overwrites; their existing member-overwrites stay unchanged.
        if getattr(member.guild_permissions, "administrator", False) or member.id == getattr(guild, "owner_id", None):
            continue
        previous = channel.permissions_for(member)
        overwrite = final.setdefault(member, discord.PermissionOverwrite())
        for flag in flags:
            if getattr(previous, flag, False):
                setattr(overwrite, flag, True)
        if overwrite.is_empty() and member not in original:
            final.pop(member)
    # Keep a non-admin bot's ability to maintain and restore its own changes.
    before, after = encode(original), encode(final)
    changes = {}
    for key in set(before) | set(after):
        old, new = unpack(before.get(key, [0, 0])), unpack(after.get(key, [0, 0]))
        delta = {flag: [getattr(old, flag), getattr(new, flag)] for flag in flags
                 if getattr(old, flag) != getattr(new, flag)}
        if delta:
            changes[key] = {"before_exists": key in before, "flags": delta}
    return final, {
        "name": channel.name, "channel_id": channel.id,
        "category_id": getattr(channel, "category_id", None),
        "synced": bool(getattr(channel, "permissions_synced", False)),
        "before": before, "after": after, "changes": changes,
        "status": "pending", "error": "",
    }


def restore_channel(channel, record):
    """Nur eigene Felder zurücksetzen; manuelle Änderungen in anderen Feldern erhalten."""
    final = {target: copy.deepcopy(ow) for target, ow in channel.overwrites.items()}
    conflicts = []
    for key, change in record.get("changes", {}).items():
        if key.startswith("r:") and channel.guild.get_role(int(key[2:])) is None and key not in encode(final):
            continue  # Discord already removed the overwrite of a deleted role.
        target = resolve(channel.guild, key)
        if target is None:
            continue
        overwrite = final.get(target, discord.PermissionOverwrite())
        for flag, (before, applied) in change["flags"].items():
            current = getattr(overwrite, flag)
            previous = change.get("previous", {}).get(flag, [])
            if current == applied or current in previous:
                setattr(overwrite, flag, before)
            elif current != before:
                label = getattr(target, "name", "Rollen-Ausnahme") if is_role(target) else "Mitglieder-Ausnahme"
                conflicts.append(f"{channel.name}: {label} / {flag} wurde manuell geändert und bleibt erhalten.")
        if overwrite.is_empty() and not change["before_exists"]:
            final.pop(target, None)
        else:
            final[target] = overwrite
    sync = (bool(record.get("synced")) and not conflicts
            and getattr(channel, "category_id", None) == record.get("category_id")
            and getattr(channel, "category", None) is not None
            and encode(final) == record.get("before", {}))
    return final, sync, conflicts


def merge_transition(old, new):
    """Keep both possible REST outcomes recoverable before a staff update is sent.

    In particular, revoking a staff role removes a temporary member-allow from the
    new target. Its old ownership must survive a stop/crash/HTTP failure before
    the removal reaches Discord.
    """
    merged = copy.deepcopy(new)
    for key in set(old.get("changes", {})) | set(new.get("changes", {})):
        prior = old.get("changes", {}).get(key, {})
        proposed = new.get("changes", {}).get(key, {})
        target = unpack(new["after"].get(key, [0, 0]))
        flags = {}
        previous = {}
        for flag in set(prior.get("flags", {})) | set(proposed.get("flags", {})):
            before = (prior.get("flags", {}).get(flag) or proposed["flags"][flag])[0]
            after = getattr(target, flag)
            flags[flag] = [before, after]
            if flag in prior.get("flags", {}):
                previous[flag] = list(prior.get("previous", {}).get(flag, []))
                previous[flag].append(prior["flags"][flag][1])
        merged["changes"][key] = dict(before_exists=prior.get("before_exists", proposed.get("before_exists", False)),
                                        flags=flags, previous=previous)
    merged["before"] = old["before"]
    merged["synced"] = old["synced"]
    return merged


def channel_kind(channel):
    if isinstance(channel, (discord.VoiceChannel, discord.StageChannel)):
        return "Sprache"
    return "Forum" if isinstance(channel, discord.ForumChannel) else "Text"
