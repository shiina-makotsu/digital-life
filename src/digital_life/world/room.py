from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import text

from digital_life.adapters.storage.repository import utc_text
from digital_life.runtime.store import RuntimeTransaction, json_value
from digital_life.world.policy import (
    ACTIVITIES,
    DRAFT_NOTES,
    INITIAL_BODY,
    INITIAL_INVENTORY,
    INITIAL_OBJECTS,
    INITIAL_PROJECT,
    choose_background,
    choose_primary,
    has_materials,
    sleep_period,
)


@dataclass
class Room:
    tx: RuntimeTransaction
    inventory: dict
    body: dict
    project: dict
    objects: dict
    last_meter_at: datetime

    @classmethod
    def load(cls, tx: RuntimeTransaction) -> "Room":
        row = (
            tx.connection.execute(
                text("SELECT * FROM room_states WHERE character_id = :character"),
                {"character": tx.character},
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            row = (
                tx.connection.execute(
                    text("""
                INSERT INTO room_states (
                    character_id, room_id, inventory, body, project, objects, last_meter_at
                ) VALUES (
                    :character, :room, CAST(:inventory AS jsonb), CAST(:body AS jsonb),
                    CAST(:project AS jsonb), CAST(:objects AS jsonb), :now
                ) RETURNING *
                """),
                    {
                        "character": tx.character,
                        "room": f"room:{tx.character}",
                        "inventory": json_value(INITIAL_INVENTORY),
                        "body": json_value(INITIAL_BODY),
                        "project": json_value(INITIAL_PROJECT),
                        "objects": json_value(INITIAL_OBJECTS),
                        "now": tx.now,
                    },
                )
                .mappings()
                .one()
            )
        return cls(
            tx, row["inventory"], row["body"], row["project"], row["objects"], row["last_meter_at"]
        )

    def save(self) -> None:
        self.tx.connection.execute(
            text("""
            UPDATE room_states SET inventory = CAST(:inventory AS jsonb), body = CAST(:body AS jsonb),
                project = CAST(:project AS jsonb), objects = CAST(:objects AS jsonb),
                last_meter_at = :last_meter_at
            WHERE character_id = :character
            """),
            {
                "character": self.tx.character,
                "inventory": json_value(self.inventory),
                "body": json_value(self.body),
                "project": json_value(self.project),
                "objects": json_value(self.objects),
                "last_meter_at": self.last_meter_at,
            },
        )

    def meter(self) -> None:
        elapsed = self.tx.now.astimezone(UTC) - self.last_meter_at.astimezone(UTC)
        intervals = int(elapsed.total_seconds()) // 600
        if intervals <= 0:
            return
        end = self.last_meter_at.astimezone(UTC) + timedelta(minutes=10 * intervals)
        asleep = self.tx.connection.execute(
            text("""
            SELECT COALESCE(SUM(EXTRACT(EPOCH FROM
                (LEAST(ended_at, :till) - GREATEST(started_at, :since)))), 0)
            FROM sleep_settlements
            WHERE character_id = :character AND ended_at > :since AND started_at < :till
            """),
            {"character": self.tx.character, "since": self.last_meter_at, "till": end},
        ).scalar_one()
        if self.tx.state["sleep_phase"] != "awake":
            since = max(self.last_meter_at, self.tx.state["sleep_since"])
            asleep += max(0, int((end - since).total_seconds()))
        slept = min(intervals, int(asleep) // 600)
        self.body["hunger"] = min(100, self.body["hunger"] + intervals)
        self.body["energy"] = min(
            100, max(0, self.body["energy"] + 3 * slept - (intervals - slept))
        )
        self.body["bathroom_need"] = min(100, self.body["bathroom_need"] + 2 * (intervals - slept))
        self.last_meter_at = end

    def recently_woke(self) -> bool:
        # A successful wake must remain observable, including during nominal bedtime.
        recent = self.tx.connection.execute(
            text("""
            SELECT 1 FROM sleep_settlements
            WHERE character_id = :character AND ended_at > :threshold LIMIT 1
            """),
            {"character": self.tx.character, "threshold": self.tx.now - timedelta(minutes=30)},
        ).scalar_one_or_none()
        return recent is not None

    def meal_in_progress(self) -> bool:
        # 开工和开吃都会先扣库存。一餐还在制作、配送或食用时，库存为零也不能触发下一餐。
        return self.tx.connection.execute(
            text("""
            SELECT EXISTS (
                SELECT 1 FROM room_activities
                WHERE character_id = :character AND status IN ('running', 'paused')
                  AND kind IN ('cook', 'prepare_noodles', 'order_food', 'eat_noodles', 'eat_meal')
            )
            """),
            {"character": self.tx.character},
        ).scalar_one()

    def activities(self, lane: str, status: str = "running") -> list[dict]:
        rows = self.tx.connection.execute(
            text("""
            SELECT * FROM room_activities
            WHERE character_id = :character AND lane = :lane AND status = :status
            ORDER BY started_at, activity_id
            """),
            {"character": self.tx.character, "lane": lane, "status": status},
        ).mappings()
        return [dict(row) for row in rows]

    def available(self, kind: str) -> bool:
        resources = list(ACTIVITIES[kind].resources)
        return not self.tx.connection.execute(
            text("""
            SELECT 1 FROM room_resource_claims
            WHERE character_id = :character AND resource = ANY(CAST(:resources AS text[]))
            LIMIT 1
            """),
            {"character": self.tx.character, "resources": resources},
        ).scalar_one_or_none()

    def claim(self, activity: dict) -> None:
        for resource in ACTIVITIES[activity["kind"]].resources:
            self.tx.connection.execute(
                text("""
                INSERT INTO room_resource_claims (character_id, resource, activity_id)
                VALUES (:character, :resource, :activity)
                """),
                {
                    "character": self.tx.character,
                    "resource": resource,
                    "activity": activity["activity_id"],
                },
            )

    def release(self, activity: dict) -> None:
        self.tx.connection.execute(
            text("""
            DELETE FROM room_resource_claims WHERE character_id = :character AND activity_id = :activity
            """),
            {"character": self.tx.character, "activity": activity["activity_id"]},
        )

    def view(self, activity: dict) -> dict:
        result = {
            "activity_id": activity["activity_id"],
            "kind": activity["kind"],
            "status": activity["status"],
            "started_at": utc_text(activity["started_at"]),
        }
        if activity["kind"] == "draft":
            result["progress"] = {
                "current": len(self.project["checkpoints"]),
                "total": len(DRAFT_NOTES),
                "unit": "checkpoints",
            }
        if activity["result_summary"]:
            result["result_summary"] = activity["result_summary"]
        return result

    def publish(self, activity: dict) -> None:
        view = self.view(activity)
        if activity["lane"] == "primary":
            if view != self.tx.state["activity"]:
                revision = self.tx.change(activity=view)
                self.tx.emit("activity.changed", view, revision)
        else:
            self.tx.emit("room.background_changed", view, self.tx.change())

    def start(self, kind: str, key: str) -> bool:
        spec = ACTIVITIES[kind]
        if not self.available(kind) or not has_materials(self.inventory, kind):
            return False
        activity = (
            self.tx.connection.execute(
                text("""
            INSERT INTO room_activities (
                character_id, activity_id, action_key, kind, lane, status, started_at, due_at
            ) VALUES (:character, :activity, :key, :kind, :lane, 'running', :now, :due)
            ON CONFLICT (character_id, action_key) DO NOTHING RETURNING *
            """),
                {
                    "character": self.tx.character,
                    "activity": uuid4().hex,
                    "key": key,
                    "kind": kind,
                    "lane": spec.lane,
                    "now": self.tx.now,
                    "due": self.tx.now + timedelta(seconds=spec.duration),
                },
            )
            .mappings()
            .one_or_none()
        )
        if activity is None:
            return False
        self.claim(activity)
        if spec.materials:
            self.change_inventory({item: -count for item, count in spec.materials}, activity)
        if kind == "draft" and not self.project["checkpoints"]:
            self.tx.emit(
                "room.goal_selected",
                {
                    "project_id": self.project["id"],
                    "title": self.project["title"],
                    "activity_id": activity["activity_id"],
                },
            )
        self.publish(activity)
        return True

    def pause(self, activity: dict) -> None:
        self.tx.connection.execute(
            text("""
            UPDATE room_activities SET status = 'paused'
            WHERE character_id = :character AND activity_id = :activity AND status = 'running'
            """),
            {"character": self.tx.character, "activity": activity["activity_id"]},
        )
        self.release(activity)
        activity["status"] = "paused"
        self.publish(activity)

    def resume(self, activity: dict) -> bool:
        spec = ACTIVITIES[activity["kind"]]
        if not self.available(activity["kind"]):
            return False
        self.tx.connection.execute(
            text("""
            UPDATE room_activities SET status = 'running', due_at = :due
            WHERE character_id = :character AND activity_id = :activity AND status = 'paused'
            """),
            {
                "character": self.tx.character,
                "activity": activity["activity_id"],
                "due": self.tx.now + timedelta(seconds=spec.duration),
            },
        )
        self.claim(activity)
        activity["status"] = "running"
        self.publish(activity)
        return True

    def change_inventory(self, delta: dict, activity: dict) -> None:
        for item, change in delta.items():
            self.inventory[item] += change
            if self.inventory[item] < 0:
                raise RuntimeError("Room inventory cannot be negative")
        self.tx.emit(
            "room.inventory_changed",
            {
                "activity_id": activity["activity_id"],
                "delta": delta,
                "inventory": dict(self.inventory),
            },
        )

    def finish(self, activity: dict, day: str) -> None:
        summary = self.apply_result(activity, day)
        self.tx.connection.execute(
            text("""
            UPDATE room_activities SET status = 'completed', completed_at = :now,
                result_summary = :summary
            WHERE character_id = :character AND activity_id = :activity AND status = 'running'
            """),
            {
                "character": self.tx.character,
                "activity": activity["activity_id"],
                "now": self.tx.now,
                "summary": summary,
            },
        )
        self.release(activity)
        activity.update(status="completed", result_summary=summary)
        self.publish(activity)

    def apply_result(self, activity: dict, day: str) -> str:
        kind = activity["kind"]
        products = {
            "boil_water": ("hot_water", "烧水完成"),
            "prepare_noodles": ("ready_noodles", "泡面已做好"),
            "brew_tea": ("tea", "茶已泡好"),
            "cook": ("ready_meals", "虚拟灶台完成一份餐食"),
            "order_food": ("ready_meals", "模拟订单已送达"),
        }
        if kind in products:
            item, summary = products[kind]
            self.change_inventory({item: 1}, activity)
            return summary
        if kind == "draft":
            checks = self.project["checkpoints"]
            checkpoint = {
                "day": day,
                "revision": len(checks) + 1,
                "text": DRAFT_NOTES[len(checks)],
                "activity_id": activity["activity_id"],
            }
            checks.append(checkpoint)
            self.tx.emit("room.draft_checkpoint", {"project_id": self.project["id"], **checkpoint})
            return checkpoint["text"]
        if kind in ("eat_noodles", "eat_meal"):
            self.body["hunger"] = max(0, self.body["hunger"] - 55)
            self.objects["meal_day"] = day
            return "已用餐，饥饿下降"
        if kind == "drink_tea":
            self.objects["tea_day"] = day
            self.body["bathroom_need"] = min(100, self.body["bathroom_need"] + 8)
            return "已喝茶并收拾茶杯"
        if kind == "bathroom":
            self.body["bathroom_need"] = 0
            return "已清空当前生理需求"
        if kind == "read":
            self.objects["read_page"] += 3
            return f"虚拟书架阅读进度保存至第 {self.objects['read_page']} 页"
        if kind == "clean":
            self.objects["room_tidy"] = True
            self.objects["clean_day"] = day
            return "工作台已整理"
        if kind == "craft":
            self.objects["craft_steps"] += 1
            return f"虚拟手工活动保存检查点 {self.objects['craft_steps']}"
        device = "phone" if kind == "use_phone" else "computer"
        count = (self.objects[device] or {}).get("sessions", 0) + 1
        self.objects[device] = {"application": "room_notebook", "sessions": count}
        return "虚拟设备的本地笔记页面已记录一次浏览"


def advance_room(tx: RuntimeTransaction) -> None:
    room = Room.load(tx)
    if tx.now < room.last_meter_at:
        return
    before = json_value(
        (room.inventory, room.body, room.project, room.objects, utc_text(room.last_meter_at))
    )
    local = tx.now.astimezone(ZoneInfo(tx.state["world_timezone"]))
    day = local.date().isoformat()
    room.meter()
    running = room.activities("primary")
    active = running[0] if running else None
    public = tx.state["activity"] or {}
    if active and (
        tx.state["sleep_phase"] != "awake"
        or (public.get("activity_id") == active["activity_id"] and public.get("status") == "paused")
    ):
        room.pause(active)
        active = None
    for background in room.activities("background"):
        if background["due_at"] <= tx.now:
            room.finish(background, day)
    if tx.state["sleep_phase"] == "sleeping" and not sleep_period(local):
        tx.sleep("awake")
    elif tx.state["sleep_phase"] == "awake":
        if sleep_period(local) and not room.recently_woke():
            if active:
                room.pause(active)
            tx.sleep("sleeping")
        else:
            advance_awake(room, local, active)
    after = json_value(
        (room.inventory, room.body, room.project, room.objects, utc_text(room.last_meter_at))
    )
    if after != before:
        room.save()


def advance_awake(room: Room, local: datetime, active: dict | None) -> None:
    day = local.date().isoformat()
    background = choose_background(room, local)
    if background:
        purpose = "tea" if room.objects["meal_day"] == day else "meal"
        if purpose == "tea" or not room.meal_in_progress():
            room.start(background, f"{background}:{day}:{purpose}")
    if active and active["due_at"] <= room.tx.now:
        room.finish(active, day)
        return
    desired = choose_primary(room, local, boiling=bool(room.activities("background")))
    if active:
        if active["kind"] != "draft" or desired not in (
            "bathroom",
            "eat_noodles",
            "eat_meal",
            "prepare_noodles",
        ):
            return
        room.pause(active)
    paused = room.activities("primary", "paused")
    waiting = next((item for item in paused if item["kind"] == desired), None)
    if (
        waiting is None
        and paused
        and desired
        in (
            None,
            "read",
            "clean",
            "craft",
            "use_phone",
            "use_computer",
        )
    ):
        waiting = paused[0]
    if waiting and room.resume(waiting):
        return
    if desired is None:
        return
    if desired == "draft":
        key = f"draft:{len(room.project['checkpoints']) + 1}"
    elif desired in ("read", "craft", "use_phone", "use_computer"):
        key = f"{desired}:{day}:{local.hour // 2}"
    elif desired == "bathroom":
        key = f"bathroom:{day}:{local.hour}"
    else:
        key = f"{desired}:{day}"
    if room.start(desired, key) and desired in ("read", "craft", "use_phone", "use_computer"):
        room.objects["leisure_slot"] = f"{day}:{local.hour // 2}"
