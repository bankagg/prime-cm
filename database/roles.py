"""Работа с ролями сотрудников бота."""

class StaffRoles:
    SUPPORT = "support"
    MODERATOR = "moderator"
    ADMIN = "admin"
    LEVELS = {SUPPORT: 10, MODERATOR: 20, ADMIN: 30}
    NAMES = {SUPPORT: "Агент поддержки", MODERATOR: "Модератор бота", ADMIN: "Администратор бота"}
