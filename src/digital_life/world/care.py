"""Repeatable effects for the character's simulated body."""

HYGIENE_ACTIONS = frozenset({"shower", "wipe_down"})
CARE_ACTIONS = frozenset({"care_rest", "take_remedy", "consult_clinic"})
EXERTION = {"walk": 5, "stretch": 3, "clean": 6}
HYGIENE_THRESHOLD = 18


def clean_body(body: dict, amount: int) -> None:
    body["cleanliness"] = min(100, max(0, body["cleanliness"] + amount))
    body["hygiene_discomfort"] = max(0, 75 - body["cleanliness"])


def care_effect(kind: str, body: dict) -> tuple[str, dict]:
    before = body["pain"]
    if kind == "care_rest":
        relief = 16 if before <= 35 else 5
        body["energy"] = min(100, body["energy"] + 12)
        description = "休息后复查身体状况"
    elif kind == "take_remedy":
        relief = 24
        description = "按模拟照护规则用药，已留待复查"
    else:
        relief = 55
        description = "已完成模拟就医，安排后续复查"
    body["pain"] = max(0, before - relief)
    return description, {"pain_before": before, "pain_after": body["pain"]}
