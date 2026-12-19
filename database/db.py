import sqlite3
from pathlib import Path
from datetime import datetime, timezone


class _ClosingConnection(sqlite3.Connection):
    """SQLite context manager that commits/rolls back and always closes."""
    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        finally:
            self.close()


class Database:
    def __init__(self, path: str):
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def connect(self):
        conn = sqlite3.connect(self.path, timeout=15, factory=_ClosingConnection)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=15000")
        return conn

    def _init(self):
        with self.connect() as con:
            con.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS chats (
                peer_id INTEGER PRIMARY KEY, title TEXT DEFAULT '', rules TEXT DEFAULT '',
                welcome TEXT DEFAULT '', silence INTEGER NOT NULL DEFAULT 0, owner_id INTEGER, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, first_seen TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS user_preferences (
                user_id INTEGER PRIMARY KEY, inline_enabled INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS chat_roles (
                peer_id INTEGER NOT NULL, priority INTEGER NOT NULL, role TEXT NOT NULL,
                PRIMARY KEY(peer_id, priority), UNIQUE(peer_id, role)
            );
            CREATE TABLE IF NOT EXISTS chat_users (
                peer_id INTEGER NOT NULL, user_id INTEGER NOT NULL, role TEXT NOT NULL DEFAULT 'user',
                messages INTEGER NOT NULL DEFAULT 0, nickname TEXT DEFAULT '',
                PRIMARY KEY(peer_id, user_id)
            );
            CREATE TABLE IF NOT EXISTS warnings (
                id INTEGER PRIMARY KEY AUTOINCREMENT, peer_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
                moderator_id INTEGER NOT NULL, reason TEXT NOT NULL, created_at TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS warning_kick_events (
                peer_id INTEGER NOT NULL, user_id INTEGER NOT NULL, created_at TEXT NOT NULL,
                PRIMARY KEY(peer_id, user_id)
            );
            CREATE TABLE IF NOT EXISTS bans (
                id INTEGER PRIMARY KEY AUTOINCREMENT, peer_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
                moderator_id INTEGER NOT NULL, reason TEXT NOT NULL, expires_at TEXT,
                created_at TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS mutes (
                peer_id INTEGER NOT NULL, user_id INTEGER NOT NULL, moderator_id INTEGER NOT NULL,
                reason TEXT NOT NULL, expires_at TEXT NOT NULL, created_at TEXT NOT NULL,
                PRIMARY KEY(peer_id, user_id)
            );
            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT, peer_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
                body TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open', created_at TEXT NOT NULL,
                closed_at TEXT, staff_id INTEGER
            );
            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT, peer_id INTEGER NOT NULL, actor_id INTEGER NOT NULL,
                action TEXT NOT NULL, target_id INTEGER, details TEXT DEFAULT '', created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS command_permissions (
                peer_id INTEGER NOT NULL, command TEXT NOT NULL, min_role TEXT NOT NULL,
                PRIMARY KEY(peer_id, command)
            );
            CREATE TABLE IF NOT EXISTS chat_settings (
                peer_id INTEGER PRIMARY KEY, games_enabled INTEGER NOT NULL DEFAULT 0,
                notifications_enabled INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS chat_setting_values (
                peer_id INTEGER NOT NULL, setting_key TEXT NOT NULL, setting_value TEXT NOT NULL,
                PRIMARY KEY(peer_id, setting_key)
            );
            CREATE TABLE IF NOT EXISTS bot_developers (
                user_id INTEGER PRIMARY KEY, added_by INTEGER NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS global_bans (
                user_id INTEGER PRIMARY KEY, actor_id INTEGER NOT NULL, reason TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS bot_staff (
                user_id INTEGER PRIMARY KEY, role TEXT NOT NULL CHECK(role IN ('admin','moderator','agent')),
                granted_by INTEGER NOT NULL, created_at TEXT NOT NULL
            );
            -- Compatibility table for the legacy Staff service used by earlier builds.
            CREATE TABLE IF NOT EXISTS global_staff (
                user_id INTEGER PRIMARY KEY, role TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active',
                reason TEXT DEFAULT '', appointed_by INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT '', expires_at TEXT
            );
            CREATE TABLE IF NOT EXISTS global_staff_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                actor_id INTEGER NOT NULL,
                target_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                details TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS vip_users (
                user_id INTEGER PRIMARY KEY, granted_by INTEGER NOT NULL, created_at TEXT NOT NULL,
                expires_at TEXT
            );
            CREATE TABLE IF NOT EXISTS report_bans (
                user_id INTEGER PRIMARY KEY, actor_id INTEGER NOT NULL, reason TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL, expires_at TEXT
            );
            CREATE TABLE IF NOT EXISTS report_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT, report_id INTEGER NOT NULL,
                sender_id INTEGER NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL,
                FOREIGN KEY(report_id) REFERENCES reports(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS staff_actions (
                id INTEGER PRIMARY KEY AUTOINCREMENT, staff_id INTEGER NOT NULL,
                action TEXT NOT NULL, report_id INTEGER, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS staff_ticket_focus (
                staff_id INTEGER PRIMARY KEY, report_id INTEGER NOT NULL, updated_at TEXT NOT NULL
            );
            """)
            # Безопасные миграции старых БД. CREATE TABLE IF NOT EXISTS не меняет
            # уже существующие таблицы, поэтому проверяем каждое поле отдельно.
            self._ensure_column(con, "chats", "welcome", "TEXT DEFAULT ''")
            self._ensure_column(con, "chats", "owner_id", "INTEGER")
            self._ensure_column(con, "chats", "silence", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(con, "chat_users", "nickname", "TEXT DEFAULT ''")
            self._ensure_column(con, "bot_staff", "role", "TEXT NOT NULL DEFAULT 'agent'")
            self._ensure_column(con, "bot_staff", "granted_by", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(con, "bot_staff", "created_at", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(con, "global_staff", "status", "TEXT NOT NULL DEFAULT 'active'")
            self._ensure_column(con, "global_staff", "reason", "TEXT DEFAULT ''")
            self._ensure_column(con, "global_staff", "appointed_by", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(con, "global_staff", "created_at", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(con, "global_staff", "expires_at", "TEXT")
            self._ensure_column(con, "bot_developers", "added_by", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(con, "bot_developers", "created_at", "TEXT NOT NULL DEFAULT ''")
            # Global support tickets use peer_id=0. Older databases may have
            # a legacy reports table without this column; add it in place.
            self._ensure_column(con, "reports", "peer_id", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(con, "reports", "user_id", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(con, "reports", "body", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(con, "reports", "status", "TEXT NOT NULL DEFAULT 'open'")
            self._ensure_column(con, "reports", "created_at", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(con, "reports", "closed_at", "TEXT")
            self._ensure_column(con, "reports", "staff_id", "INTEGER")
            self._ensure_column(con, "reports", "priority", "TEXT NOT NULL DEFAULT 'normal'")
            # Legacy developers receive admin access. Root Owner is never migrated
            # into the public staff list and remains protected by application logic.
            con.execute("INSERT OR IGNORE INTO bot_staff(user_id,role,granted_by,created_at) "
                        "SELECT user_id,'admin',added_by,created_at FROM bot_developers WHERE user_id != 1121818404")
            # Keep the legacy Staff API and the current bot_staff permissions in sync.
            con.executescript("""
                CREATE TRIGGER IF NOT EXISTS trg_global_staff_insert
                AFTER INSERT ON global_staff
                WHEN NEW.user_id != 1121818404 AND NEW.status = 'active'
                BEGIN
                    INSERT INTO bot_staff(user_id,role,granted_by,created_at)
                    VALUES(NEW.user_id,
                        CASE WHEN NEW.role IN ('admin','moderator') THEN NEW.role ELSE 'agent' END,
                        NEW.appointed_by, NEW.created_at)
                    ON CONFLICT(user_id) DO UPDATE SET role=excluded.role,
                        granted_by=excluded.granted_by, created_at=excluded.created_at;
                END;
                CREATE TRIGGER IF NOT EXISTS trg_global_staff_update
                AFTER UPDATE ON global_staff
                WHEN NEW.user_id != 1121818404
                BEGIN
                    DELETE FROM bot_staff WHERE user_id=NEW.user_id;
                    INSERT INTO bot_staff(user_id,role,granted_by,created_at)
                    SELECT NEW.user_id,
                        CASE WHEN NEW.role IN ('admin','moderator') THEN NEW.role ELSE 'agent' END,
                        NEW.appointed_by, NEW.created_at
                    WHERE NEW.status = 'active';
                END;
                CREATE TRIGGER IF NOT EXISTS trg_global_staff_delete
                AFTER DELETE ON global_staff
                WHEN OLD.user_id != 1121818404
                BEGIN
                    DELETE FROM bot_staff WHERE user_id=OLD.user_id;
                END;
            """)
            # Import active legacy staff rows without discarding existing records.
            con.execute("""INSERT OR IGNORE INTO bot_staff(user_id,role,granted_by,created_at)
                SELECT user_id, CASE WHEN role IN ('admin','moderator') THEN role ELSE 'agent' END,
                    appointed_by, created_at FROM global_staff
                WHERE user_id != 1121818404 AND status='active'""")

    @staticmethod
    def _ensure_column(con, table, column, definition):
        columns = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
        if column not in columns:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    @staticmethod
    def now():
        return datetime.now(timezone.utc).isoformat(timespec="seconds")


    async def is_developer(self, user_id):
        with self.connect() as con:
            return con.execute("SELECT 1 FROM bot_developers WHERE user_id=?", (user_id,)).fetchone() is not None

    async def add_developer(self, user_id, actor_id):
        with self.connect() as con:
            con.execute("INSERT OR IGNORE INTO bot_developers(user_id,added_by,created_at) VALUES(?,?,?)",
                        (user_id, actor_id, self.now()))
            return con.total_changes > 0

    async def remove_developer(self, user_id):
        with self.connect() as con:
            cur = con.execute("DELETE FROM bot_developers WHERE user_id=?", (user_id,))
            return cur.rowcount > 0

    async def list_developers(self):
        with self.connect() as con:
            return con.execute("SELECT user_id,added_by,created_at FROM bot_developers ORDER BY created_at").fetchall()

    async def global_ban(self, user_id, actor_id, reason):
        if int(user_id) == 1121818404:
            raise ValueError("Основатель защищён")
        with self.connect() as con:
            con.execute("INSERT INTO global_bans(user_id,actor_id,reason,created_at) VALUES(?,?,?,?) "
                        "ON CONFLICT(user_id) DO UPDATE SET actor_id=excluded.actor_id,reason=excluded.reason,created_at=excluded.created_at",
                        (user_id, actor_id, reason, self.now()))

    async def global_unban(self, user_id):
        with self.connect() as con:
            cur = con.execute("DELETE FROM global_bans WHERE user_id=?", (user_id,))
            return cur.rowcount > 0

    async def is_global_banned(self, user_id):
        with self.connect() as con:
            return con.execute("SELECT 1 FROM global_bans WHERE user_id=?", (user_id,)).fetchone() is not None

    async def global_stats(self):
        with self.connect() as con:
            chats = con.execute("SELECT COUNT(*) n FROM chats").fetchone()["n"]
            users = con.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]
            messages = con.execute("SELECT COALESCE(SUM(messages),0) n FROM chat_users").fetchone()["n"]
            devs = con.execute("SELECT COUNT(*) n FROM bot_developers").fetchone()["n"]
            return {"chats": chats, "users": users, "messages": messages, "developers": devs}

    async def ensure_chat(self, peer_id):
        defaults = ((20, "helper"), (40, "moderator"), (60, "admin"), (80, "main_admin"))
        with self.connect() as con:
            con.execute("INSERT OR IGNORE INTO chats(peer_id, created_at) VALUES(?, ?)", (peer_id, self.now()))
            con.execute("INSERT OR IGNORE INTO chat_settings(peer_id) VALUES(?)", (peer_id,))
            con.executemany("INSERT OR IGNORE INTO chat_roles(peer_id,priority,role) VALUES(?,?,?)",
                            ((int(peer_id), priority, role) for priority, role in defaults))

    async def set_chat_owner(self, peer_id, owner_id):
        with self.connect() as con:
            con.execute("UPDATE chats SET owner_id=? WHERE peer_id=?", (int(owner_id), int(peer_id)))

    async def get_chat_owner(self, peer_id):
        with self.connect() as con:
            row = con.execute("SELECT owner_id FROM chats WHERE peer_id=?", (int(peer_id),)).fetchone()
            return int(row["owner_id"]) if row and row["owner_id"] is not None else None

    async def list_chat_roles(self, peer_id):
        with self.connect() as con:
            return [dict(row) for row in con.execute(
                "SELECT priority,role FROM chat_roles WHERE peer_id=? ORDER BY priority", (int(peer_id),)
            ).fetchall()]

    async def get_chat_role_by_priority(self, peer_id, priority):
        with self.connect() as con:
            row = con.execute("SELECT role FROM chat_roles WHERE peer_id=? AND priority=?",
                              (int(peer_id), int(priority))).fetchone()
            return row["role"] if row else None

    async def add_chat_role(self, peer_id, priority, role):
        with self.connect() as con:
            con.execute("INSERT INTO chat_roles(peer_id,priority,role) VALUES(?,?,?)",
                        (int(peer_id), int(priority), str(role)))

    async def remove_chat_role(self, peer_id, priority):
        with self.connect() as con:
            row = con.execute("SELECT role FROM chat_roles WHERE peer_id=? AND priority=?",
                              (int(peer_id), int(priority))).fetchone()
            if not row:
                return False
            con.execute("UPDATE chat_users SET role='user' WHERE peer_id=? AND role=?",
                        (int(peer_id), row["role"]))
            con.execute("DELETE FROM chat_roles WHERE peer_id=? AND priority=?",
                        (int(peer_id), int(priority)))
            return True

    async def set_chat_title(self, peer_id, title):
        with self.connect() as con:
            con.execute("UPDATE chats SET title=? WHERE peer_id=?", (str(title or '')[:255], int(peer_id)))

    async def list_chats(self):
        with self.connect() as con:
            return [dict(r) for r in con.execute(
                "SELECT peer_id,title,created_at FROM chats ORDER BY COALESCE(title,'') COLLATE NOCASE,peer_id"
            ).fetchall()]

    async def set_chat_setting(self, peer_id, key, value):
        """Persist arbitrary per-chat settings without requiring schema changes."""
        import json
        if not isinstance(key, str) or not key.strip():
            raise ValueError("Setting key must be a non-empty string")
        encoded = json.dumps(value, ensure_ascii=False)
        with self.connect() as con:
            con.execute("INSERT OR IGNORE INTO chat_settings(peer_id) VALUES(?)", (int(peer_id),))
            con.execute("""INSERT INTO chat_setting_values(peer_id,setting_key,setting_value)
                VALUES(?,?,?) ON CONFLICT(peer_id,setting_key) DO UPDATE SET
                setting_value=excluded.setting_value""", (int(peer_id), key.strip(), encoded))

    async def get_chat_setting(self, peer_id, key, default=None):
        import json
        with self.connect() as con:
            row = con.execute("SELECT setting_value FROM chat_setting_values WHERE peer_id=? AND setting_key=?",
                              (int(peer_id), str(key))).fetchone()
            if row is not None:
                try:
                    return json.loads(row["setting_value"])
                except (TypeError, ValueError):
                    return row["setting_value"]
            # Compatibility with the original fixed columns.
            aliases = {"games_enabled": "games_enabled", "notifications_enabled": "notifications_enabled"}
            column = aliases.get(str(key))
            if column:
                row = con.execute(f"SELECT {column} AS value FROM chat_settings WHERE peer_id=?", (int(peer_id),)).fetchone()
                if row is not None:
                    return bool(row["value"])
            return default

    async def get_inline_enabled(self, user_id):
        with self.connect() as con:
            row = con.execute("SELECT inline_enabled FROM user_preferences WHERE user_id=?", (int(user_id),)).fetchone()
            return bool(row["inline_enabled"]) if row else True

    async def set_inline_enabled(self, user_id, enabled):
        with self.connect() as con:
            con.execute("""INSERT INTO user_preferences(user_id,inline_enabled) VALUES(?,?)
                ON CONFLICT(user_id) DO UPDATE SET inline_enabled=excluded.inline_enabled""",
                (int(user_id), 1 if enabled else 0))
        return bool(enabled)

    async def toggle_inline(self, user_id):
        enabled = not await self.get_inline_enabled(user_id)
        await self.set_inline_enabled(user_id, enabled)
        return enabled

    async def chat_activity(self):
        """Return registered chats with message totals, highest activity first."""
        with self.connect() as con:
            rows = con.execute("""SELECT c.peer_id,c.title,COALESCE(SUM(u.messages),0) AS messages,
                COUNT(u.user_id) AS members FROM chats c
                LEFT JOIN chat_users u ON u.peer_id=c.peer_id
                GROUP BY c.peer_id,c.title ORDER BY messages DESC,c.peer_id""").fetchall()
            return [dict(row) for row in rows]

    async def register_message(self, peer_id, user_id):
        now = self.now()
        with self.connect() as con:
            con.execute("INSERT OR IGNORE INTO users(user_id, first_seen) VALUES(?, ?)", (user_id, now))
            con.execute("""INSERT INTO chat_users(peer_id,user_id,messages) VALUES(?,?,1)
                ON CONFLICT(peer_id,user_id) DO UPDATE SET messages=messages+1""", (peer_id, user_id))

    async def get_role(self, peer_id, user_id):
        with self.connect() as con:
            row = con.execute("SELECT role FROM chat_users WHERE peer_id=? AND user_id=?", (peer_id, user_id)).fetchone()
            return row["role"] if row else "user"

    async def set_role(self, peer_id, user_id, role):
        with self.connect() as con:
            con.execute("INSERT OR IGNORE INTO users(user_id,first_seen) VALUES(?,?)", (user_id, self.now()))
            con.execute("""INSERT INTO chat_users(peer_id,user_id,role) VALUES(?,?,?)
                ON CONFLICT(peer_id,user_id) DO UPDATE SET role=excluded.role""", (peer_id, user_id, role))

    async def add_warning(self, peer_id, user_id, moderator_id, reason):
        with self.connect() as con:
            con.execute("INSERT INTO warnings(peer_id,user_id,moderator_id,reason,created_at) VALUES(?,?,?,?,?)",
                        (peer_id, user_id, moderator_id, reason, self.now()))

    async def warning_count(self, peer_id, user_id):
        with self.connect() as con:
            return int(con.execute("SELECT COUNT(*) n FROM warnings WHERE peer_id=? AND user_id=? AND active=1",
                                   (peer_id, user_id)).fetchone()["n"])

    async def warning_kick_done(self, peer_id, user_id):
        with self.connect() as con:
            return con.execute(
                "SELECT 1 FROM warning_kick_events WHERE peer_id=? AND user_id=?",
                (peer_id, user_id),
            ).fetchone() is not None

    async def mark_warning_kick(self, peer_id, user_id):
        with self.connect() as con:
            cur = con.execute(
                "INSERT OR IGNORE INTO warning_kick_events(peer_id,user_id,created_at) VALUES(?,?,?)",
                (peer_id, user_id, self.now()),
            )
            return cur.rowcount > 0

    async def warnings_list(self, peer_id, user_id):
        with self.connect() as con:
            return con.execute("SELECT id,reason,moderator_id,created_at,active FROM warnings WHERE peer_id=? AND user_id=? AND active=1 ORDER BY id DESC LIMIT 20",
                               (peer_id, user_id)).fetchall()

    async def warning_history(self, peer_id, user_id):
        with self.connect() as con:
            return con.execute("SELECT id,reason,moderator_id,created_at,active FROM warnings WHERE peer_id=? AND user_id=? ORDER BY id DESC LIMIT 20",
                               (peer_id, user_id)).fetchall()

    async def remove_warning(self, peer_id, user_id):
        with self.connect() as con:
            row = con.execute("SELECT id FROM warnings WHERE peer_id=? AND user_id=? AND active=1 ORDER BY id DESC LIMIT 1",
                              (peer_id, user_id)).fetchone()
            if not row: return False
            con.execute("UPDATE warnings SET active=0 WHERE id=?", (row["id"],))
            remaining = con.execute(
                "SELECT COUNT(*) n FROM warnings WHERE peer_id=? AND user_id=? AND active=1",
                (peer_id, user_id),
            ).fetchone()["n"]
            if int(remaining) < 5:
                con.execute("DELETE FROM warning_kick_events WHERE peer_id=? AND user_id=?", (peer_id, user_id))
            return True

    async def clear_warnings(self, peer_id, user_id):
        """Deactivate all active warnings without deleting their audit history."""
        with self.connect() as con:
            cur = con.execute(
                "UPDATE warnings SET active=0 WHERE peer_id=? AND user_id=? AND active=1",
                (peer_id, user_id),
            )
            con.execute("DELETE FROM warning_kick_events WHERE peer_id=? AND user_id=?", (peer_id, user_id))
            return int(cur.rowcount)

    async def audit_list(self, peer_id, target_id=None, limit=20):
        limit = max(1, min(int(limit), 100))
        with self.connect() as con:
            if target_id is None:
                return con.execute(
                    "SELECT actor_id,action,target_id,details,created_at FROM audit_logs "
                    "WHERE peer_id=? ORDER BY id DESC LIMIT ?", (peer_id, limit)
                ).fetchall()
            return con.execute(
                "SELECT actor_id,action,target_id,details,created_at FROM audit_logs "
                "WHERE peer_id=? AND target_id=? ORDER BY id DESC LIMIT ?",
                (peer_id, target_id, limit),
            ).fetchall()

    async def set_rules(self, peer_id, rules):
        with self.connect() as con: con.execute("UPDATE chats SET rules=? WHERE peer_id=?", (rules, peer_id))

    async def get_rules(self, peer_id):
        with self.connect() as con:
            row = con.execute("SELECT rules FROM chats WHERE peer_id=?", (peer_id,)).fetchone()
            return row["rules"] if row else ""

    async def set_welcome(self, peer_id, welcome):
        with self.connect() as con: con.execute("UPDATE chats SET welcome=? WHERE peer_id=?", (welcome, peer_id))

    async def get_welcome(self, peer_id):
        with self.connect() as con:
            row = con.execute("SELECT welcome FROM chats WHERE peer_id=?", (peer_id,)).fetchone()
            return row["welcome"] if row else ""

    async def user_stats(self, peer_id, user_id):
        with self.connect() as con:
            row = con.execute("SELECT messages,role,nickname FROM chat_users WHERE peer_id=? AND user_id=?", (peer_id,user_id)).fetchone()
            return dict(row) if row else {"messages": 0, "role": "user", "nickname": ""}

    async def chat_stats(self, peer_id):
        with self.connect() as con:
            return dict(con.execute("SELECT COUNT(*) members,COALESCE(SUM(messages),0) messages FROM chat_users WHERE peer_id=?", (peer_id,)).fetchone())

    async def set_nickname(self, peer_id, user_id, nickname):
        await self.set_role(peer_id, user_id, await self.get_role(peer_id, user_id))
        with self.connect() as con: con.execute("UPDATE chat_users SET nickname=? WHERE peer_id=? AND user_id=?", (nickname,peer_id,user_id))

    async def nickname_list(self, peer_id, only_empty=False):
        with self.connect() as con:
            condition = "AND (nickname='' OR nickname IS NULL)" if only_empty else "AND nickname<>''"
            return con.execute(f"SELECT user_id,nickname FROM chat_users WHERE peer_id=? {condition} ORDER BY nickname COLLATE NOCASE LIMIT 100", (peer_id,)).fetchall()

    async def add_ban(self, peer_id, user_id, moderator_id, reason, days=0):
        from datetime import timedelta
        expires = (datetime.now(timezone.utc) + timedelta(days=days)).isoformat(timespec="seconds") if days > 0 else None
        with self.connect() as con:
            con.execute("UPDATE bans SET active=0 WHERE peer_id=? AND user_id=? AND active=1", (peer_id,user_id))
            con.execute("INSERT INTO bans(peer_id,user_id,moderator_id,reason,expires_at,created_at) VALUES(?,?,?,?,?,?)",
                        (peer_id,user_id,moderator_id,reason,expires,self.now()))

    async def is_banned(self, peer_id, user_id):
        with self.connect() as con:
            row = con.execute("SELECT id,expires_at FROM bans WHERE peer_id=? AND user_id=? AND active=1 ORDER BY id DESC LIMIT 1", (peer_id,user_id)).fetchone()
            if not row: return False
            if row["expires_at"] and row["expires_at"] <= self.now():
                con.execute("UPDATE bans SET active=0 WHERE id=?", (row["id"],)); return False
            return True

    async def remove_ban(self, peer_id, user_id):
        with self.connect() as con:
            cur = con.execute("UPDATE bans SET active=0 WHERE peer_id=? AND user_id=? AND active=1", (peer_id,user_id))
            return cur.rowcount > 0

    async def ban_list(self, peer_id):
        with self.connect() as con:
            return con.execute("SELECT user_id,reason,expires_at FROM bans WHERE peer_id=? AND active=1 ORDER BY id DESC LIMIT 100", (peer_id,)).fetchall()

    async def set_mute(self, peer_id, user_id, moderator_id, minutes, reason):
        from datetime import timedelta
        expires = (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat(timespec="seconds")
        with self.connect() as con:
            con.execute("INSERT INTO mutes VALUES(?,?,?,?,?,?) ON CONFLICT(peer_id,user_id) DO UPDATE SET moderator_id=excluded.moderator_id,reason=excluded.reason,expires_at=excluded.expires_at,created_at=excluded.created_at",
                        (peer_id,user_id,moderator_id,reason,expires,self.now()))

    async def is_muted(self, peer_id, user_id):
        with self.connect() as con:
            row = con.execute("SELECT expires_at FROM mutes WHERE peer_id=? AND user_id=?", (peer_id,user_id)).fetchone()
            if not row: return False
            if row["expires_at"] <= self.now():
                con.execute("DELETE FROM mutes WHERE peer_id=? AND user_id=?", (peer_id,user_id)); return False
            return True

    async def remove_mute(self, peer_id, user_id):
        with self.connect() as con:
            cur = con.execute("DELETE FROM mutes WHERE peer_id=? AND user_id=?", (peer_id,user_id))
            return cur.rowcount > 0

    async def log_action(self, peer_id, actor_id, action, target_id=None, details=""):
        with self.connect() as con:
            con.execute("INSERT INTO audit_logs(peer_id,actor_id,action,target_id,details,created_at) VALUES(?,?,?,?,?,?)",
                        (peer_id,actor_id,action,target_id,details,self.now()))

    async def set_command_permission(self, peer_id, command, min_role):
        with self.connect() as con:
            con.execute("INSERT INTO command_permissions VALUES(?,?,?) ON CONFLICT(peer_id,command) DO UPDATE SET min_role=excluded.min_role",
                        (peer_id,command,min_role))

    async def get_command_permission(self, peer_id, command):
        with self.connect() as con:
            row = con.execute("SELECT min_role FROM command_permissions WHERE peer_id=? AND command=?", (peer_id,command)).fetchone()
            return row["min_role"] if row else None

    async def create_report(self, peer_id, user_id, body):
        with self.connect() as con:
            cur = con.execute("INSERT INTO reports(peer_id,user_id,body,created_at) VALUES(?,?,?,?)", (peer_id,user_id,body,self.now()))
            return cur.lastrowid

    async def get_report(self, report_id, user_id=None):
        with self.connect() as con:
            if user_id is None: row = con.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()
            else: row = con.execute("SELECT * FROM reports WHERE id=? AND user_id=?", (report_id,user_id)).fetchone()
            return dict(row) if row else None

    async def report_list(self, peer_id, limit=15):
        with self.connect() as con:
            return con.execute("SELECT id,user_id,body,status,created_at FROM reports WHERE peer_id=? ORDER BY id DESC LIMIT ?", (peer_id,limit)).fetchall()

    async def update_report(self, report_id, staff_id, status):
        with self.connect() as con:
            closed = self.now() if status == "closed" else None
            con.execute("UPDATE reports SET status=?,staff_id=?,closed_at=COALESCE(?,closed_at) WHERE id=?", (status,staff_id,closed,report_id))


    # Global administration, VIP, tickets and staff analytics (v0.5 migrations).
    async def register_user(self, user_id):
        with self.connect() as con:
            con.execute("INSERT OR IGNORE INTO users(user_id,first_seen) VALUES(?,?)", (int(user_id), self.now()))

    async def get_global_role(self, user_id, owner_ids=()):
        if int(user_id) in set(owner_ids):
            return "root_dev"
        with self.connect() as con:
            row = con.execute("SELECT role FROM bot_staff WHERE user_id=?", (int(user_id),)).fetchone()
            return row["role"] if row else "user"

    async def set_global_role(self, user_id, role, actor_id):
        if int(user_id) == 1121818404:
            raise ValueError("Основатель защищён")
        if role not in ("admin", "moderator", "agent"):
            raise ValueError("Unsupported global role")
        now = self.now()
        with self.connect() as con:
            con.execute("INSERT OR IGNORE INTO users(user_id,first_seen) VALUES(?,?)", (int(user_id), now))
            con.execute("INSERT INTO bot_staff(user_id,role,granted_by,created_at) VALUES(?,?,?,?) "
                        "ON CONFLICT(user_id) DO UPDATE SET role=excluded.role,granted_by=excluded.granted_by,created_at=excluded.created_at",
                        (int(user_id), role, int(actor_id), now))
            con.execute("""INSERT INTO global_staff(user_id,role,status,reason,appointed_by,created_at,expires_at)
                VALUES(?,?,'active','',?,?,NULL)
                ON CONFLICT(user_id) DO UPDATE SET role=excluded.role,status='active',
                appointed_by=excluded.appointed_by,created_at=excluded.created_at,expires_at=NULL""",
                (int(user_id), role, int(actor_id), now))

    async def remove_global_role(self, user_id):
        if int(user_id) == 1121818404:
            return False
        with self.connect() as con:
            cur = con.execute("DELETE FROM global_staff WHERE user_id=?", (int(user_id),))
            cur2 = con.execute("DELETE FROM bot_staff WHERE user_id=?", (int(user_id),))
            return cur.rowcount > 0 or cur2.rowcount > 0

    async def list_global_staff(self):
        with self.connect() as con:
            return [dict(r) for r in con.execute("SELECT user_id,role,granted_by,created_at FROM bot_staff WHERE user_id != 1121818404 ORDER BY CASE role WHEN 'admin' THEN 1 WHEN 'moderator' THEN 2 ELSE 3 END,created_at").fetchall()]

    async def is_global_staff(self, user_id):
        with self.connect() as con:
            return con.execute("SELECT 1 FROM bot_staff WHERE user_id=?", (int(user_id),)).fetchone() is not None

    async def list_vips(self):
        with self.connect() as con:
            rows = con.execute("SELECT user_id FROM vip_users ORDER BY user_id").fetchall()
        active = []
        for row in rows:
            uid = int(row["user_id"])
            if await self.is_vip(uid):
                active.append(uid)
        return active

    async def set_vip(self, user_id, actor_id, expires_at=None):
        with self.connect() as con:
            con.execute("INSERT OR IGNORE INTO users(user_id,first_seen) VALUES(?,?)", (int(user_id), self.now()))
            con.execute("INSERT INTO vip_users(user_id,granted_by,created_at,expires_at) VALUES(?,?,?,?) "
                        "ON CONFLICT(user_id) DO UPDATE SET granted_by=excluded.granted_by,created_at=excluded.created_at,expires_at=excluded.expires_at",
                        (int(user_id), int(actor_id), self.now(), expires_at))

    async def remove_vip(self, user_id):
        with self.connect() as con:
            cur = con.execute("DELETE FROM vip_users WHERE user_id=?", (int(user_id),))
            return cur.rowcount > 0

    async def is_vip(self, user_id):
        with self.connect() as con:
            row = con.execute("SELECT expires_at FROM vip_users WHERE user_id=?", (int(user_id),)).fetchone()
            if not row:
                return False
            if row["expires_at"] and row["expires_at"] <= self.now():
                con.execute("DELETE FROM vip_users WHERE user_id=?", (int(user_id),))
                return False
            return True

    async def set_report_ban(self, user_id, actor_id, expires_at, reason=""):
        with self.connect() as con:
            con.execute("INSERT INTO report_bans(user_id,actor_id,reason,created_at,expires_at) VALUES(?,?,?,?,?) "
                        "ON CONFLICT(user_id) DO UPDATE SET actor_id=excluded.actor_id,reason=excluded.reason,created_at=excluded.created_at,expires_at=excluded.expires_at",
                        (int(user_id), int(actor_id), str(reason)[:300], self.now(), expires_at))

    async def remove_report_ban(self, user_id):
        with self.connect() as con:
            cur = con.execute("DELETE FROM report_bans WHERE user_id=?", (int(user_id),))
            return cur.rowcount > 0

    async def is_report_banned(self, user_id):
        with self.connect() as con:
            row = con.execute("SELECT expires_at FROM report_bans WHERE user_id=?", (int(user_id),)).fetchone()
            if not row:
                return False
            if row["expires_at"] and row["expires_at"] <= self.now():
                con.execute("DELETE FROM report_bans WHERE user_id=?", (int(user_id),))
                return False
            return True

    async def create_global_report(self, user_id, body, priority="normal"):
        with self.connect() as con:
            user_id = int(user_id)
            con.execute("INSERT OR IGNORE INTO users(user_id,first_seen) VALUES(?,?)", (user_id, self.now()))

            # Legacy GRAND databases may have additional NOT NULL columns
            # (for example reporter_id and topic). Build the INSERT from the
            # actual schema so old databases remain usable without rebuilding.
            report_info = con.execute("PRAGMA table_info(reports)").fetchall()
            report_columns = {row[1] for row in report_info}
            now = self.now()
            payload = {
                "peer_id": 0,
                "user_id": user_id,
                "reporter_id": user_id,
                "body": body[:4000],
                "text": body[:4000],
                "message": body[:4000],
                "description": body[:4000],
                "topic": "Обращение в поддержку",
                "title": "Обращение в поддержку",
                "subject": "Обращение в поддержку",
                "status": "open",
                "created_at": now,
                "updated_at": now,
                "closed_at": None,
                "staff_id": None,
                "assigned_to": None,
                "priority": "red" if priority == "red" else "normal",
            }
            columns = []
            values = []
            for info in report_info:
                name = info[1]
                # INTEGER PRIMARY KEY is generated by SQLite.
                if info[5] and str(info[2]).upper().startswith("INTEGER"):
                    continue
                if name in payload:
                    columns.append(name)
                    values.append(payload[name])
                elif info[3] and info[4] is None:
                    # Do not silently omit an unknown mandatory legacy field.
                    # Use a conservative type-appropriate neutral value.
                    declared_type = str(info[2] or "").upper()
                    if "INT" in declared_type or "REAL" in declared_type or "NUM" in declared_type:
                        fallback = 0
                    elif "BLOB" in declared_type:
                        fallback = b""
                    else:
                        fallback = ""
                    columns.append(name)
                    values.append(fallback)
            placeholders = ",".join("?" for _ in columns)
            cur = con.execute(
                f"INSERT INTO reports({','.join(columns)}) VALUES({placeholders})",
                values,
            )
            report_id = int(cur.lastrowid)
            con.execute("INSERT INTO report_messages(report_id,sender_id,body,created_at) VALUES(?,?,?,?)",
                        (report_id, int(user_id), body[:4000], self.now()))
            return report_id

    async def get_global_report(self, report_id, user_id=None):
        """Fetch a global support ticket; optionally enforce its author's ID."""
        with self.connect() as con:
            if user_id is None:
                row = con.execute("SELECT * FROM reports WHERE id=? AND peer_id=0", (int(report_id),)).fetchone()
            else:
                row = con.execute("SELECT * FROM reports WHERE id=? AND peer_id=0 AND user_id=?",
                                  (int(report_id), int(user_id))).fetchone()
            return dict(row) if row else None

    async def add_report_message(self, report_id, sender_id, body):
        with self.connect() as con:
            con.execute("INSERT INTO report_messages(report_id,sender_id,body,created_at) VALUES(?,?,?,?)",
                        (int(report_id), int(sender_id), body[:4000], self.now()))

    async def add_global_report_message(self, report_id, sender_id, body, is_staff=False):
        """Append a message to a global ticket; return False for missing/local tickets.

        The is_staff argument is retained for compatibility with the public API used
        by earlier tests and integrations. Sender identity is stored as sender_id.
        """
        text = str(body or "").strip()
        if not text:
            return False
        with self.connect() as con:
            row = con.execute(
                "SELECT id FROM reports WHERE id=? AND peer_id=0", (int(report_id),)
            ).fetchone()
            if row is None:
                return False
            con.execute(
                "INSERT INTO report_messages(report_id,sender_id,body,created_at) VALUES(?,?,?,?)",
                (int(report_id), int(sender_id), text[:4000], self.now()),
            )
            return True

    async def report_history(self, report_id):
        with self.connect() as con:
            return [dict(r) for r in con.execute("SELECT sender_id,body,created_at FROM report_messages WHERE report_id=? ORDER BY id", (int(report_id),)).fetchall()]

    async def global_report_history(self, report_id):
        """Return the message history for an existing global support ticket."""
        with self.connect() as con:
            exists = con.execute(
                "SELECT 1 FROM reports WHERE id=? AND peer_id=0", (int(report_id),)
            ).fetchone()
            if not exists:
                return []
            rows = con.execute(
                "SELECT sender_id,body,created_at FROM report_messages WHERE report_id=? ORDER BY id",
                (int(report_id),),
            ).fetchall()
            return [dict(row) for row in rows]

    async def list_global_reports(self, status=None, limit=30):
        with self.connect() as con:
            if status:
                rows = con.execute("SELECT * FROM reports WHERE peer_id=0 AND status=? ORDER BY CASE priority WHEN 'red' THEN 0 ELSE 1 END,id DESC LIMIT ?", (status,limit)).fetchall()
            else:
                rows = con.execute("SELECT * FROM reports WHERE peer_id=0 ORDER BY CASE priority WHEN 'red' THEN 0 ELSE 1 END,id DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]

    async def update_global_report(self, report_id, staff_id, status):
        """Change ticket state atomically so concurrent agents cannot both take it."""
        if status not in ("open", "in_progress", "closed"):
            raise ValueError("Invalid report status")
        rid, actor = int(report_id), int(staff_id)
        now = self.now()
        with self.connect() as con:
            if status == "in_progress":
                # Claim only an open, unassigned ticket. A concurrent claim loses cleanly.
                cur = con.execute(
                    "UPDATE reports SET status='in_progress',staff_id=?,closed_at=NULL "
                    "WHERE id=? AND peer_id=0 AND status='open' AND (staff_id IS NULL OR staff_id=0)",
                    (actor, rid),
                )
            elif status == "open":
                cur = con.execute(
                    "UPDATE reports SET status='open',staff_id=NULL,closed_at=NULL "
                    "WHERE id=? AND peer_id=0 AND status='closed'", (rid,),
                )
            else:
                cur = con.execute(
                    "UPDATE reports SET status='closed',staff_id=?,closed_at=? "
                    "WHERE id=? AND peer_id=0 AND status!='closed'", (actor, now, rid),
                )
            if cur.rowcount != 1:
                return False
            con.execute(
                "INSERT INTO staff_actions(staff_id,action,report_id,created_at) VALUES(?,?,?,?)",
                (actor, status, rid, now),
            )
            return True

    async def transfer_global_report(self, report_id, from_staff_id, to_staff_id):
        with self.connect() as con:
            cur = con.execute(
                "UPDATE reports SET staff_id=?,status='in_progress',closed_at=NULL "
                "WHERE id=? AND peer_id=0 AND status!='closed'",
                (int(to_staff_id), int(report_id)),
            )
            if cur.rowcount != 1:
                return False
            con.execute("INSERT INTO staff_actions(staff_id,action,report_id,created_at) VALUES(?,?,?,?)",
                        (int(from_staff_id), "transferred_out", int(report_id), self.now()))
            con.execute("INSERT INTO staff_actions(staff_id,action,report_id,created_at) VALUES(?,?,?,?)",
                        (int(to_staff_id), "transferred_in", int(report_id), self.now()))
            return True

    async def set_staff_ticket_focus(self, staff_id, report_id):
        with self.connect() as con:
            report = con.execute(
                "SELECT id FROM reports WHERE id=? AND peer_id=0 AND status='in_progress' AND staff_id=?",
                (int(report_id), int(staff_id)),
            ).fetchone()
            if not report:
                return False
            con.execute(
                "INSERT INTO staff_ticket_focus(staff_id,report_id,updated_at) VALUES(?,?,?) "
                "ON CONFLICT(staff_id) DO UPDATE SET report_id=excluded.report_id,updated_at=excluded.updated_at",
                (int(staff_id), int(report_id), self.now()),
            )
            return True

    async def get_staff_ticket_focus(self, staff_id):
        with self.connect() as con:
            row = con.execute(
                "SELECT r.* FROM staff_ticket_focus f JOIN reports r ON r.id=f.report_id "
                "WHERE f.staff_id=? AND r.peer_id=0 AND r.status='in_progress' AND r.staff_id=?",
                (int(staff_id), int(staff_id)),
            ).fetchone()
            if row:
                return dict(row)
            con.execute("DELETE FROM staff_ticket_focus WHERE staff_id=?", (int(staff_id),))
            return None

    async def clear_staff_ticket_focus(self, staff_id, report_id=None):
        with self.connect() as con:
            if report_id is None:
                cur = con.execute("DELETE FROM staff_ticket_focus WHERE staff_id=?", (int(staff_id),))
            else:
                cur = con.execute("DELETE FROM staff_ticket_focus WHERE staff_id=? AND report_id=?",
                                  (int(staff_id), int(report_id)))
            return cur.rowcount > 0

    async def get_user_active_global_report(self, user_id):
        with self.connect() as con:
            row = con.execute(
                "SELECT * FROM reports WHERE peer_id=0 AND user_id=? AND status='in_progress' "
                "ORDER BY id DESC LIMIT 1", (int(user_id),)
            ).fetchone()
            return dict(row) if row else None

    async def staff_stats(self, staff_id):
        with self.connect() as con:
            taken = con.execute("SELECT COUNT(*) n FROM staff_actions WHERE staff_id=? AND action='in_progress'", (int(staff_id),)).fetchone()["n"]
            closed = con.execute("SELECT COUNT(*) n FROM staff_actions WHERE staff_id=? AND action='closed'", (int(staff_id),)).fetchone()["n"]
            replies = con.execute("SELECT COUNT(*) n FROM report_messages WHERE sender_id=?", (int(staff_id),)).fetchone()["n"]
            assigned = con.execute("SELECT COUNT(*) n FROM reports WHERE peer_id=0 AND staff_id=?", (int(staff_id),)).fetchone()["n"]
            return {"taken": int(taken), "closed": int(closed), "replies": int(replies), "assigned": int(assigned)}

    async def new_global_stats(self):
        with self.connect() as con:
            users = con.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]
            chats = con.execute("SELECT COUNT(*) n FROM chats").fetchone()["n"]
            reports = con.execute("SELECT COUNT(*) n FROM reports WHERE peer_id=0").fetchone()["n"]
            opened = con.execute("SELECT COUNT(*) n FROM reports WHERE peer_id=0 AND status='open'").fetchone()["n"]
            progress = con.execute("SELECT COUNT(*) n FROM reports WHERE peer_id=0 AND status='in_progress'").fetchone()["n"]
            closed = con.execute("SELECT COUNT(*) n FROM reports WHERE peer_id=0 AND status='closed'").fetchone()["n"]
            staff = con.execute("SELECT COUNT(*) n FROM bot_staff WHERE user_id != 1121818404").fetchone()["n"]
            vip = con.execute("SELECT COUNT(*) n FROM vip_users WHERE expires_at IS NULL OR expires_at > ?", (self.now(),)).fetchone()["n"]
            messages = con.execute("SELECT COALESCE(SUM(messages),0) n FROM chat_users").fetchone()["n"]
            return {"users":int(users),"chats":int(chats),"reports":int(reports),"open":int(opened),"progress":int(progress),"closed":int(closed),"staff":int(staff),"vip":int(vip),"messages":int(messages)}
