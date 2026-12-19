"""Единая иерархия ролей PRIME Manager GRAND."""
ROLE_LEVELS = {
    "user": 0,
    "vip": 5,
    "agent": 20,
    "helper": 20,
    "moderator": 40,
    "admin": 60,
    "main_admin": 80,
    "root_dev": 120,
    # Compatibility aliases for old database/code paths.
    "owner": 120,
    "developer": 120,
}
ROLE_NAMES = {
    "user": "Пользователь", "vip": "VIP", "agent": "Агент поддержки",
    "helper": "Помощник", "moderator": "Модератор бота",
    "admin": "Администратор бота", "main_admin": "Главный администратор беседы",
    "root_dev": "Основатель", "owner": "Основатель",
    "developer": "Основатель",
}
def level(role: str) -> int:
    return ROLE_LEVELS.get(role, 0)
def can_moderate(role: str) -> bool:
    return level(role) >= ROLE_LEVELS["moderator"]
def can_manage_roles(role: str) -> bool:
    return level(role) >= ROLE_LEVELS["admin"]
def can_assign(actor_role: str, target_role: str) -> bool:
    return level(actor_role) > level(target_role)
