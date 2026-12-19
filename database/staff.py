"""Backward-compatible global staff service used by GRAND integrations."""
from datetime import datetime, timezone

ROOT_OWNER_ID = 1121818404
ROLE_ALIASES = {
    "support": "agent", "agent": "agent", "helper": "agent",
    "moderator": "moderator", "mod": "moderator",
    "admin": "admin", "administrator": "admin",
}
ROLE_PERMISSIONS = {
    "agent": {"support", "tickets", "reply", "take", "close", "reopen"},
    "moderator": {"support", "tickets", "reply", "take", "close", "reopen", "moderation"},
    "admin": {"support", "tickets", "reply", "take", "close", "reopen", "moderation", "staff", "settings", "stats"},
}


class Staff:
    def __init__(self, db):
        self.db = db

    @staticmethod
    def _now():
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    async def get(self, user_id):
        user_id = int(user_id)
        if user_id == ROOT_OWNER_ID:
            return {"user_id": user_id, "role": "root_dev", "status": "active",
                    "reason": "", "expires_at": None, "appointed_by": 0}
        with self.db.connect() as con:
            row = con.execute(
                "SELECT user_id,role,status,reason,expires_at,appointed_by "
                "FROM global_staff WHERE user_id=?", (user_id,)
            ).fetchone()
            if not row:
                # The canonical table is bot_staff; support older installations
                # whose compatibility table has not yet been populated.
                row = con.execute(
                    "SELECT user_id,role,'active' AS status,'' AS reason,NULL AS expires_at,"
                    "granted_by AS appointed_by FROM bot_staff WHERE user_id=?", (user_id,)
                ).fetchone()
            if not row:
                return None
            result = dict(row)
        if result["status"] != "active":
            return None
        if result["expires_at"] and result["expires_at"] <= self._now():
            await self.remove(0, user_id, "Срок полномочий истёк")
            return None
        result["role"] = ROLE_ALIASES.get(result["role"], result["role"])
        return result

    async def can(self, user_id, permission):
        user_id = int(user_id)
        if user_id == ROOT_OWNER_ID:
            return True
        staff = await self.get(user_id)
        if not staff:
            return False
        role = staff["role"]
        if permission in ("support", "tickets", "reply", "take", "close", "reopen"):
            return role in ROLE_PERMISSIONS
        return permission in ROLE_PERMISSIONS.get(role, set())

    async def appoint(self, actor_id, target_id, role, reason="", expires_at=None):
        actor_id, target_id = int(actor_id), int(target_id)
        if target_id == ROOT_OWNER_ID:
            raise ValueError("Основатель is protected")
        role = ROLE_ALIASES.get(str(role).lower())
        if role not in ("admin", "moderator", "agent"):
            raise ValueError("Unsupported staff role")
        if actor_id != ROOT_OWNER_ID:
            actor = await self.get(actor_id)
            if not actor or actor["role"] != "admin":
                raise PermissionError("Only Основатель or bot admin can appoint staff")
            if role == "admin":
                raise PermissionError("Only Основатель can appoint bot admins")
        now = self._now()
        with self.db.connect() as con:
            con.execute("""INSERT INTO global_staff
                (user_id,role,status,reason,appointed_by,created_at,expires_at)
                VALUES(?,?,'active',?,?,?,?)
                ON CONFLICT(user_id) DO UPDATE SET role=excluded.role,status='active',
                reason=excluded.reason,appointed_by=excluded.appointed_by,
                created_at=excluded.created_at,expires_at=excluded.expires_at""",
                (target_id, role, str(reason or "")[:500], actor_id, now, expires_at))
            con.execute("INSERT INTO global_staff_audit(actor_id,target_id,action,details,created_at) VALUES(?,?,?,?,?)",
                        (actor_id, target_id, "appoint", f"role={role}; reason={reason or ''}", now))
        return True

    async def remove(self, actor_id, target_id, reason=""):
        actor_id, target_id = int(actor_id), int(target_id)
        if target_id == ROOT_OWNER_ID:
            return False
        now = self._now()
        with self.db.connect() as con:
            row = con.execute("SELECT 1 FROM global_staff WHERE user_id=?", (target_id,)).fetchone()
            if not row:
                row = con.execute("SELECT 1 FROM bot_staff WHERE user_id=?", (target_id,)).fetchone()
            if not row:
                return False
            con.execute("DELETE FROM global_staff WHERE user_id=?", (target_id,))
            con.execute("DELETE FROM bot_staff WHERE user_id=?", (target_id,))
            con.execute("INSERT INTO global_staff_audit(actor_id,target_id,action,details,created_at) VALUES(?,?,?,?,?)",
                        (actor_id, target_id, "remove", str(reason or "")[:500], now))
        return True
