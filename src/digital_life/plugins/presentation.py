from dataclasses import dataclass

LIFE_READ = "world.read_life"
LIFE_PERMISSION = "life.read"
DESKTOP_PET = "builtin.desktop-pet"
SCENES = "builtin.life-scenes"


@dataclass(frozen=True)
class PresentationPlugin:
    plugin_id: str
    name: str
    subject: str
    token_variable: str

    def manifest(self) -> dict:
        return {
            "manifest_version": 1,
            "plugin_id": self.plugin_id,
            "name": self.name,
            "plugin_version": "1.0.0",
            "protocol": {"major": 1, "min_core_minor": 1},
            "capabilities": [LIFE_READ],
            "permissions": [LIFE_PERMISSION],
            "connection": {"mode": "core_api"},
        }


PRESENTATION_PLUGINS = (
    PresentationPlugin(DESKTOP_PET, "桌面宠物", "presentation-pet", "DL_DESKTOP_PET_TOKEN"),
    PresentationPlugin(
        "builtin.life-wallpaper", "生活壁纸", "presentation-wallpaper", "DL_LIFE_WALLPAPER_TOKEN"
    ),
)
