from .maintenance import Maintenance

__red_end_user_data_statement__ = (
    "Gespeichert werden Einstellungen je Server, zeitweilig die vorherigen Kanalrechte "
    "einschließlich darin enthaltener Mitglieder-IDs sowie ein begrenztes Wartungsprotokoll "
    "mit den IDs der ausführenden Personen. Nachrichteninhalte werden nicht gespeichert."
)


async def setup(bot):
    await bot.add_cog(Maintenance(bot))
