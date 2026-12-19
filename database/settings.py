"""Настройки бесед хранятся в database.db через безопасный whitelist ключей."""
class SettingsRepository:
    def __init__(self, db): self.db = db
    async def get(self, peer_id, key, default=None): return await self.db.get_chat_setting(peer_id, key, default)
    async def set(self, peer_id, key, value): return await self.db.set_chat_setting(peer_id, key, value)
