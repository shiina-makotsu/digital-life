from digital_life.adapters.models.persona_recognition import parse_recognition
from digital_life.cognition.persona import Persona
from digital_life.cognition.persona_fields import recognize_locally


def test_text_recognition_keeps_markdown_and_prose_fields_separate():
    fields, unmatched = recognize_locally(
        "她名叫雾璃。性格安静，喜欢深夜读书。她曾在海边长大。\n"
        "## 说话口吻 / 语气\n短句，温和。\n"
        "**群聊：** 跟当前话题。\n- 优先方向：右\n没找到分类的细节。"
    )
    assert fields == {
        "name": "雾璃",
        "personality": "性格安静",
        "interests": "喜欢深夜读书。",
        "history": "她曾在海边长大。",
        "speech": "短句，温和。",
        "group_chat": "跟当前话题。",
        "game_direction": "right",
    }
    assert unmatched == "没找到分类的细节。"


def test_model_sorter_accepts_only_substrings_of_the_input_and_known_empty_fields():
    assert parse_recognition(
        '{"history":"她在灯塔住过", "goals":"发明飞船", "game":"她在灯塔住过"}',
        "她在灯塔住过。",
        {"history": "经历", "goals": "目标"},
    ) == {"history": "她在灯塔住过"}


def test_named_persona_uses_chat_scope_and_per_game_preference():
    persona = Persona.from_fields(
        {
            "name": "雾璃",
            "speech": "短句",
            "identity": "图书管理员",
            "private_chat": "接着没说完的话",
            "group_chat": "先看群里话题",
            "game": "偏好合作",
            "game_direction": "right",
            "writing": "写见闻",
        }
    )
    local = persona.chat_context("private", 400)
    assert persona.name == "雾璃" and persona.preferred_game_side == "right"
    assert "短句" in local and "接着没说完的话" in local
    assert "群里话题" not in local and "偏好合作" not in local and "写见闻" not in local
