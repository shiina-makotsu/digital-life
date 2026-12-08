"""The character's durable motivations and results from her own actions."""

from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timedelta
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import text

from digital_life.adapters.storage.personas import read_persona
from digital_life.adapters.storage.repository import utc_text
from digital_life.cognition.life_preferences import explicit_preferences
from digital_life.cognition.persona import Persona
from digital_life.cognition.persona_fields import DEFAULT_FIELDS
from digital_life.runtime.store import RuntimeTransaction, json_value
from digital_life.world.care import CARE_ACTIONS, HYGIENE_ACTIONS, HYGIENE_THRESHOLD
from digital_life.world.policy import DRAFT_NOTES

BASELINES = {
    "recovery": 35,
    "continuity": 42,
    "curiosity": 53,
    "creation": 55,
    "comfort": 50,
    "autonomy": 38,
}

GOAL_TITLES = {
    "coffee": "想喝一杯咖啡",
    "milk": "想喝一杯热牛奶",
    "tea": "想喝一杯茶",
    "water": "想喝水解渴",
    "meal": "想吃点东西",
    "bathroom": "想去洗手间",
    "hygiene": "想洗澡，让身上清爽些",
    "care": "想缓解身体不适",
    "rest": "想休息一会儿",
    "draft": "想接着写自己的草稿",
    "write_diary": "想把这一天写进日记",
    "read_diary": "想翻翻以前的日记",
    "read": "想接着读书",
    "craft": "想做一点手工",
    "cat": "想照料虚拟猫",
    "clean": "想整理桌面",
    "assemble_model": "想接着做模型",
    "game": "想玩一局游戏",
    "use_phone": "想看一会儿手机",
    "use_computer": "想用电脑继续手头的事",
    "maintain_server": "想检查虚拟服务器",
    "chat": "想找熟人聊一会儿",
    "wash_up": "想洗漱",
    "stretch": "想活动一下身体",
    "walk": "想出去走一走",
}
DRINK_FINISH = {"drink_coffee", "drink_milk", "drink_water", "drink_tea"}
PERSONAL_RECALL = {"draft", "read", "craft", "assemble_model", "maintain_server"}
REVIEW = timedelta(minutes=15)


def read_motivation(connection, character: str) -> dict:
    return (
        connection.execute(
            text("SELECT state FROM life_motivation WHERE character_id=:character"),
            {"character": character},
        ).scalar_one_or_none()
        or {}
    )


def public_goal(state: dict) -> dict | None:
    goals = state.get("goals", {})
    goal = goals.get(state.get("focus"))
    if goal is None or goal["status"] in ("completed", "abandoned"):
        goal = max(
            (item for item in goals.values() if item["status"] == "waiting"),
            key=lambda item: item["updated_at"],
            default=goal,
        )
    if not goal:
        return None
    return {
        "goal_id": goal["id"],
        "title": GOAL_TITLES[goal["purpose"]],
        "status": goal["status"],
        "review_at": goal["review_at"],
    }


def goal_projection(connection, character: str) -> dict | None:
    return public_goal(read_motivation(connection, character))


class Motivation:
    def __init__(self, tx: RuntimeTransaction, fallback: Persona | None):
        self.tx = tx
        stored = read_motivation(tx.connection, tx.character)
        self.state = deepcopy(stored)
        self.stored = stored
        self.goals = self.state.setdefault("goals", {})
        self.experiences = self.state.setdefault("experiences", {})
        self.drives = self.state.setdefault(
            "drives",
            {key: {"baseline": value, "strength": value} for key, value in BASELINES.items()},
        )
        persona = read_persona(tx.connection, tx.character)
        revision = persona["revision"] if persona is not None else 0
        source = (
            sha256(json_value(fallback.sections).encode()).hexdigest()
            if fallback and revision == 0
            else ""
        )
        if stored.get("persona_revision") != revision or stored.get("persona_source") != source:
            fields = (
                persona["fields"]
                if persona is not None
                else (
                    {"core": fallback.sections.get("core", "")}
                    if fallback and fallback.sections
                    else DEFAULT_FIELDS
                )
            )
            self.state["persona_revision"] = revision
            self.state["persona_source"] = source
            self.state["preferences"] = {
                name: asdict(rule) for name, rule in explicit_preferences(fields).items()
            }
            self.state.pop("review_at", None)
            self.state.pop("conditions", None)
            for purpose, goal in self.goals.items():
                if goal["status"] == "waiting" and self.stance(purpose) < 0:
                    self.update(goal, "abandoned")

    def stance(self, purpose: str) -> int:
        return self.state.get("preferences", {}).get(purpose, {}).get("stance", 0)

    def recalculate(self, room, affect) -> None:
        body = room.body
        shifts = {
            "recovery": max(body["pain"], body["hunger"] - 45, body["thirst"] - 40) // 2,
            "continuity": int(affect.boredom * 16) + 12 * (self.stance("chat") > 0),
            "curiosity": int(affect.boredom * 8),
            "creation": 6 if 0 < len(room.project["checkpoints"]) < len(DRAFT_NOTES) else 0,
            "comfort": body["hygiene_discomfort"] // 4,
            "autonomy": int(affect.pressure * 12),
        }
        for drive, item in self.drives.items():
            item["strength"] = min(100, item["baseline"] + shifts[drive])

    def want(self, purpose, drive, reason, *, requirements=(), completion=()) -> dict:
        goal = self.goals.get(purpose)
        if not goal or goal["status"] in {"completed", "abandoned"}:
            goal = {
                "id": uuid4().hex,
                "purpose": purpose,
                "drive": drive,
                "source": reason,
                "requirements": list(requirements),
                "completion": list(completion),
                "created_at": utc_text(self.tx.now),
                "checkpoint": None,
            }
            self.goals[purpose] = goal
            self.update(goal, "waiting")
        return goal

    def update(self, goal, status, *, review_at=None) -> None:
        goal.update(
            status=status,
            updated_at=utc_text(self.tx.now),
            review_at=utc_text(review_at or self.tx.now + REVIEW),
        )

    def focus(self, goal) -> None:
        self.state["focus"] = goal["purpose"]

    def awaiting_company(self) -> bool:
        goal = self.goals.get("chat")
        if not goal or goal["status"] != "waiting":
            return False
        delivery = (
            self.tx.connection.execute(
                text("""
                SELECT d.status, d.reconciliation_status, (
                    SELECT e.event_id FROM inbox i JOIN events e USING(event_id)
                    LEFT JOIN memory_sources m ON m.event_id=e.event_id
                    WHERE e.character_id=d.character_id AND e.channel_id=d.channel_id
                      AND e.conversation_id=d.conversation_id AND e.type='message.received'
                      AND e.data->>'kind' IN ('created','edited')
                      AND e.recorded_at>=d.created_at AND m.deleted_at IS NULL
                      AND i.payload->>'reply_to_platform_message_id'=d.accepted_platform_message_id
                    ORDER BY e.sequence DESC LIMIT 1
                ) AS response
                FROM deliveries d WHERE character_id=:character AND delivery_id=:delivery
            """),
                {"character": self.tx.character, "delivery": goal["checkpoint"]["delivery_id"]},
            )
            .mappings()
            .one_or_none()
        )
        if delivery is not None:
            # Submission, delivery and a reply are independent evidence.
            goal["checkpoint"].update(dict(delivery))
            if delivery["response"] is not None:
                self.update(goal, "completed")
                return False
            if delivery["status"] in {"failed", "expired", "revoked"}:
                self.update(goal, "abandoned")
                return False
        if self.tx.now < datetime.fromisoformat(goal["review_at"]):
            return True
        self.update(goal, "abandoned")
        return False

    def due(self, conditions: dict) -> bool:
        at = self.state.get("review_at")
        if (
            at
            and self.tx.now < datetime.fromisoformat(at)
            and self.state.get("conditions") == conditions
        ):
            return False
        self.state["conditions"] = conditions
        self.state["review_at"] = utc_text(self.tx.now + REVIEW)
        return True

    def observe(self, room, activity: dict, result: str, event_id: str) -> None:
        kind = activity["kind"]
        if result == "completed":
            entry = self.experiences.setdefault(kind, {"count": 0})
            entry.update(
                count=entry["count"] + 1,
                event=event_id,
                at=utc_text(self.tx.now),
                activity_id=activity["activity_id"],
            )
            self.state.pop("review_at", None)
        goal_id = activity.get("goal_id")
        if not goal_id:
            return
        goal = next((item for item in self.goals.values() if item["id"] == goal_id), None)
        if goal is None:
            return
        goal["checkpoint"] = {
            "activity_id": activity["activity_id"],
            "activity_kind": kind,
            "receipt": event_id,
            "result": result,
            **({"remaining_seconds": activity["remaining_seconds"]} if result == "paused" else {}),
        }
        if result in {"started", "resumed"}:
            self.update(goal, "running", review_at=activity["due_at"])
            return
        if result == "paused":
            self.update(goal, "waiting")
            return
        if goal["purpose"] == "draft":
            goal["checkpoint"]["revision"] = len(room.project["checkpoints"])
            done = len(room.project["checkpoints"]) == len(DRAFT_NOTES)
        elif kind in CARE_ACTIONS:
            done = room.body["pain"] == 0 and (
                kind == "consult_clinic" or goal["source"] != "illness"
            )
        elif kind in HYGIENE_ACTIONS:
            done = room.body["hygiene_discomfort"] < HYGIENE_THRESHOLD
        else:
            done = kind in goal["completion"]
        self.update(goal, "completed" if done else "waiting")

    def save(self) -> None:
        if self.stored == self.state:
            return
        self.tx.connection.execute(
            text("""
                INSERT INTO life_motivation(character_id, state)
                VALUES (:character, CAST(:state AS jsonb))
                ON CONFLICT(character_id) DO UPDATE SET state=EXCLUDED.state
            """),
            {"character": self.tx.character, "state": json_value(self.state)},
        )
        current = public_goal(self.state)
        if current is not None and current != public_goal(self.stored):
            self.tx.emit("life.goal_changed", current, self.tx.change())
