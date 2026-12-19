"""Inline-интерфейс PRIME Manager PRO.

Клавиатуры используют callback-кнопки VK: нажатие не отправляет лишнее
сообщение в беседу, а передаёт payload обработчику MESSAGE_EVENT.
"""

from vkbottle import Keyboard, Callback, KeyboardButtonColor


# Единая палитра PRIME — цвет влияет на кнопки VK, а не на оформление текста.
PRIMARY = KeyboardButtonColor.PRIMARY       # синий/акцентный
SECONDARY = KeyboardButtonColor.SECONDARY   # нейтральный
POSITIVE = KeyboardButtonColor.POSITIVE     # зелёный
NEGATIVE = KeyboardButtonColor.NEGATIVE     # красный


def _button(label: str, action: str, **data):
    """Создаёт безопасную callback-кнопку с компактным payload."""
    return Callback(label, payload={"prime": action, **data})


def main_menu(is_staff: bool = False, is_owner: bool = False):
    """Главное меню бота."""
    kb = Keyboard(inline=True)
    kb.add(_button("👤 Профиль", "profile"), color=PRIMARY)
    kb.add(_button("📊 Статистика", "stats"), color=SECONDARY)
    kb.row()
    kb.add(_button("📜 Правила", "rules"), color=SECONDARY)
    kb.add(_button("⚙️ Настройки", "settings"), color=SECONDARY)
    kb.row()
    kb.add(_button("❓ Помощь", "help"), color=SECONDARY)
    if is_staff:
        kb.row()
        kb.add(_button("🛡 Модерация", "moderation"), color=PRIMARY)
        kb.add(_button("📨 Обращения", "reports"), color=SECONDARY)
    if is_owner:
        kb.row()
        kb.add(_button("👑 PRIME Control", "owner"), color=POSITIVE)
    return kb


def back_menu(destination: str = "home"):
    kb = Keyboard(inline=True)
    kb.add(_button("⬅️ Назад", destination), color=SECONDARY)
    return kb


def moderation_menu():
    kb = Keyboard(inline=True)
    kb.add(_button("⚠️ Предупреждения", "mod_warns"), color=SECONDARY)
    kb.add(_button("🔇 Муты", "mod_mutes"), color=SECONDARY)
    kb.row()
    kb.add(_button("⛔ Блокировки", "mod_bans"), color=NEGATIVE)
    kb.add(_button("📋 Журнал", "audit"), color=SECONDARY)
    kb.row()
    kb.add(_button("⬅️ В главное меню", "home"), color=PRIMARY)
    return kb


def owner_menu():
    kb = Keyboard(inline=True)
    kb.add(_button("👥 Сотрудники", "staff"), color=PRIMARY)
    kb.add(_button("📈 Статистика бота", "bot_stats"), color=SECONDARY)
    kb.row()
    kb.add(_button("⚙️ Настройки", "bot_settings"), color=SECONDARY)
    kb.add(_button("🧾 Журнал", "global_audit"), color=SECONDARY)
    kb.row()
    kb.add(_button("⬅️ В главное меню", "home"), color=SECONDARY)
    return kb


def report_actions(report_id: int, can_close: bool = True):
    kb = Keyboard(inline=True)
    kb.add(_button("🙋 Взять в работу", "report_take", report_id=int(report_id)), color=POSITIVE)
    if can_close:
        kb.add(_button("✅ Закрыть", "report_close", report_id=int(report_id)), color=NEGATIVE)
    kb.row()
    kb.add(_button("🔄 Обновить", "report_refresh", report_id=int(report_id)), color=SECONDARY)
    return kb


def confirm_actions(action: str, target_id: int):
    """Универсальное подтверждение опасного действия."""
    kb = Keyboard(inline=True)
    kb.add(_button("Подтвердить", "confirm", operation=action, target_id=int(target_id)), color=NEGATIVE)
    kb.add(_button("Отмена", "cancel"), color=SECONDARY)
    return kb


def settings_menu(antiflood_enabled=True):
    kb = Keyboard(inline=True)
    kb.add(_button(f"🛡 Антифлуд: {'ВКЛ' if antiflood_enabled else 'ВЫКЛ'}", "toggle_antiflood"), color=POSITIVE if antiflood_enabled else NEGATIVE)
    kb.row()
    kb.add(_button("⬅️ В главное меню", "home"), color=SECONDARY)
    return kb
