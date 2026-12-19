"""Репозиторий обращений и истории переписки."""
class ReportsRepository:
    def __init__(self, db): self.db = db
    async def add_message(self, report_id, sender_id, body, is_staff=False):
        with self.db.connect() as con:
            cur = con.execute("SELECT id FROM reports WHERE id=?", (int(report_id),)).fetchone()
            if not cur: return False
            con.execute("INSERT INTO report_messages(report_id,sender_id,body,is_staff,created_at) VALUES(?,?,?,?,?)",
                        (int(report_id), int(sender_id), body[:4000], int(is_staff), self.db.now()))
            return True
    async def history(self, report_id):
        with self.db.connect() as con:
            return con.execute("SELECT sender_id,body,is_staff,created_at FROM report_messages WHERE report_id=? ORDER BY id", (int(report_id),)).fetchall()
