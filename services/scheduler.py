"""Плановые задачи очистки просроченных ограничений."""
import asyncio
import logging

log = logging.getLogger("prime_manager.scheduler")

async def expiry_worker(db, interval=60):
    """Периодически удаляет истёкшие муты и деактивирует истёкшие баны."""
    while True:
        try:
            now = db.now()
            with db.connect() as con:
                con.execute("DELETE FROM mutes WHERE expires_at<=?", (now,))
                con.execute("UPDATE bans SET active=0 WHERE active=1 AND expires_at IS NOT NULL AND expires_at<=?", (now,))
        except Exception:
            log.exception("Ошибка очистки временных ограничений")
        await asyncio.sleep(max(10, int(interval)))
