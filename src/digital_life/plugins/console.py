"""Installed optional console features and their lifecycle checks."""

from digital_life.adapters.storage.presentation import read_setting
from digital_life.errors import ApplicationError
from digital_life.plugins.scenes import SCENES, scene_enabled

SERVER = "builtin.server-management"
SKILLS = "builtin.skill-library"
ACCOUNTS = "builtin.channel-accounts"
WORKSPACE = "builtin.character-workspace"

CONSOLE_PLUGINS = {
    SERVER: ("服务器管理", "查看运行状态、控制角色进程并配置每轮模型调用上限。", "/console/server"),
    SKILLS: ("Skill 库", "管理 Markdown 技能及触发词，按对话需要提供指令。", "/console/skills"),
    ACCOUNTS: ("账号连接", "配置 Telegram、OneBot 并管理会话白名单。", "/console/accounts"),
    WORKSPACE: (
        "角色工作区",
        "将已完成的草稿检查点写成独立编号的 Markdown 文件。",
        "/console/projects",
    ),
    SCENES: (
        "场景",
        "识别或编辑场景物品，角色会到合适的地点活动。开启时自动关闭桌宠。",
        "/console/scenes",
    ),
}


def enabled(connection, character_id: str, plugin_id: str) -> bool:
    if plugin_id == SCENES:
        return scene_enabled(connection, character_id)
    return read_setting(connection, character_id, plugin_id, default_enabled=True)["enabled"]


def require_enabled(connection, character_id: str, plugin_id: str) -> None:
    if not enabled(connection, character_id, plugin_id):
        raise ApplicationError(403, "console_plugin_disabled")
