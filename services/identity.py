"""VK identity resolver. Numeric VK IDs remain canonical in storage."""
import logging
log = logging.getLogger("prime_manager.identity")

class IdentityResolver:
    def __init__(self, bot):
        self.bot = bot
        self.cache = {}

    async def get(self, user_id):
        uid = int(user_id)
        try:
            users = await self.bot.api.users.get(user_ids=[uid])
            if users:
                user = users[0]
                screen = getattr(user, "screen_name", None)
                first = getattr(user, "first_name", "") or ""
                last = getattr(user, "last_name", "") or ""
                if screen and not str(screen).startswith("id"):
                    result = f"@{screen}"
                else:
                    result = (first + " " + last).strip() or f"id{uid}"
                self.cache[uid] = result
                return result
        except Exception as exc:
            log.debug("VK identity lookup failed for %s: %s", uid, exc)
        return self.cache.get(uid, f"id{uid}")

    async def resolve(self, value):
        value = value.strip()
        if value.startswith("[id") and "|" in value:
            try: return int(value[3:value.index("|")])
            except ValueError: return None
        if value.isdigit(): return int(value)
        screen = value.lstrip("@")
        try:
            users = await self.bot.api.users.get(user_ids=[screen])
            if users: return int(users[0].id)
        except Exception:
            return None
        return None
