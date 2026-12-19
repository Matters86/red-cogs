"""Darstellung der Serververwaltung mit serverseitig gespeicherter Vorschau."""

from __future__ import annotations

from . import ui

_PATH = "/servers"


def _selection(servers, csrf: str) -> str:
    if not servers:
        return ui.card("Discord-Server", ui.empty("bi-hdd-network", "Keine Server vorhanden"))

    rows = []
    for server in servers:
        name, server_id = server["name"], server["id"]
        blocked = server["blocked"]
        label = f"{name} (Server-ID {server_id}) auswählen"
        checkbox = (
            "<label class='wc-server-choice'>"
            f"<input type='checkbox' name='guild_ids' value='{ui.esc(server_id)}' "
            f"aria-label='{ui.esc(label)}'{' disabled' if blocked else ''}><span>{ui.esc(name)}</span></label>"
        )
        status = ui.badge("Gesperrt", "warn") + f"<div>{ui.esc(blocked)}</div>" if blocked else "Verfügbar"
        members = server["members"]
        member_count = ui.esc(members if members is not None else "—")
        rows.append(ui.row(checkbox, ui.esc(server_id), f">{member_count}", status,
                           attrs={"data-wc-server-row": ""} if not blocked else None))

    search = (
        "<div class='wc-table-tools'><div class='wc-search'><i class='bi bi-search' aria-hidden='true'></i>"
        "<input type='search' data-wc-filter='#wc-servers' aria-label='Nach Servername oder ID suchen' "
        "placeholder='Servername oder ID suchen …'></div></div>"
    )
    table = ui.table(("Server", "Server-ID", ">Mitglieder", "Status"), rows, id="wc-servers")
    actions = ui.actions(
        ui.button("Auswahl prüfen", icon="bi-list-check", attrs={
            "disabled": all(server["blocked"] for server in servers),
        }),
        "<span class='wc-help' data-wc-server-count role='status' hidden></span>",
    )
    form = ui.form(_PATH, table + actions, csrf=csrf, hidden={"form": "preview"},
                   attrs={"data-wc-server-selection": ""})
    return ui.card("Discord-Server", search + form, desc="Markiere die gewünschten Server und prüfe deine Auswahl.")


def _preview(preview: dict, csrf: str) -> str:
    rows = [ui.row(ui.esc(server["name"]), ui.esc(server["id"])) for server in preview["servers"]]
    notice = ui.callout(
        "Der Bot verlässt die aufgeführten Server nach deiner Bestätigung. Für die Rückkehr braucht er eine neue Einladung.",
        tone="warn",
    )
    actions = ui.actions(
        ui.button("Abbrechen", name="form", value="cancel", kind="ghost"),
        ui.button("Server verlassen", name="form", value="confirm", kind="danger", icon="bi-box-arrow-right"),
    )
    form = ui.form(_PATH, actions, csrf=csrf, hidden={"preview": preview["token"]})
    return ui.card("Auswahl bestätigen", notice + ui.table(("Server", "Server-ID"), rows) + form)


def _result(result: dict) -> str:
    rows = []
    for entry in result["entries"]:
        status = ui.badge("Verlassen", "ok") if entry["ok"] else ui.badge("Fehlgeschlagen", "bad")
        rows.append(ui.row(ui.esc(entry["name"]), ui.esc(entry["id"]), status, ui.esc(entry["message"])))
    return ui.card("Ergebnis", ui.table(("Server", "Server-ID", "Status", "Details"), rows))


def render(*, servers, csrf: str, preview: dict | None = None, result: dict | None = None) -> str:
    if preview is not None:
        return _preview(preview, csrf)
    selection = _selection(servers, csrf)
    return _result(result) + selection if result is not None else selection
