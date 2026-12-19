"""Menu entry points; both /menu and inline navigation are supported."""
from handlers.ui import PAGE_TEXT, build_keyboard

MENU_TEXT = PAGE_TEXT["home"] + "\n\nТекстовые команды по-прежнему доступны: /help"


class MenuController:
    def __init__(self, bot, db, settings):
        self.bot = bot
        self.db = db
        self.settings = settings

    async def handle_message(self, message):
        text = (message.text or "").strip().lower()
        if text in ("/start", "start", "/menu", "меню", "!menu", "+menu", "-menu"):
            await message.answer(MENU_TEXT, keyboard=build_keyboard("home"))
            return True
        return False
