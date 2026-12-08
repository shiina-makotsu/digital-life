from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Literal
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import text

from digital_life.adapters.storage.personas import preferred_game_side
from digital_life.adapters.storage.repository import utc_text
from digital_life.cognition.policy import Affect
from digital_life.runtime.store import RuntimeTransaction, json_value, read_alarm
from digital_life.world.care import CARE_ACTIONS, EXERTION, HYGIENE_ACTIONS, care_effect, clean_body
from digital_life.world.diary import DIARY_ACTIVITIES, recall_reference, write_diary_revision
from digital_life.world.domestic import (
    assemble,
    care_for_cat,
    expand_noodle_stock,
    finish_device,
    finish_noodles,
    maintain_server,
    start_device,
    start_noodles,
)
from digital_life.world.game import FRAME_PERIOD, TOTAL_FRAMES, game_view, new_game, progress_game
from digital_life.world.locations import COFFEE_ACTIVITIES, DESKTOP_LOCATION, Locations
from digital_life.world.policy import (
    ACTIVITIES,
    DAILY_ROUTINES,
    DRAFT_NOTES,
    INITIAL_BODY,
    INITIAL_INVENTORY,
    INITIAL_OBJECTS,
    INITIAL_PROJECT,
    LEISURE,
    NIGHT_BATHROOM_PREFIX,
    choose_background,
    choose_primary,
    has_materials,
    sleep_period,
)
from digital_life.world.reading import BOOKS, bookshelf_entry


@dataclass(frozen=True)
class ActivityIntent:
    kind: str
    key: str = ""
    resume: dict | None = None
    interrupt: dict | None = None
    content: dict | None = None


@dataclass
class Room:
    tx: RuntimeTransaction
    inventory: dict
    body: dict
    project: dict
    objects: dict
    last_meter_at: datetime
    game_side: Literal["left", "right"] = "left"
    locations: Locations | None = None
    observe: Callable[[Room, dict, str, str], None] | None = None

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
        room = cls(
            tx,
            {**INITIAL_INVENTORY, **row["inventory"]},
            {**INITIAL_BODY, **row["body"]},
            row["project"],
            {**INITIAL_OBJECTS, **row["objects"]},
            row["last_meter_at"],
        )
        if "unopened" not in (row["objects"].get("noodles") or {}):
            room.objects["noodles"] = row["objects"].get("noodles")
            expand_noodle_stock(room.inventory, room.objects)
        if (
            room.inventory != row["inventory"]
            or room.body != row["body"]
            or room.objects != row["objects"]
        ):
            room.save()
        return room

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

    def meter(self, *, cat_enabled=False) -> None:
        if cat_enabled and self.objects["cat"] is None:
            self.objects["cat"] = {"hunger": 40, "play_need": 25, "litter_need": 0}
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
        self.body["thirst"] = min(100, self.body["thirst"] + 2 * intervals - slept)
        clean_body(self.body, slept - intervals)
        if cat_enabled:
            cat = self.objects["cat"]
            cat["hunger"] = min(100, cat["hunger"] + intervals)
            cat["play_need"] = min(100, cat["play_need"] + 2 * (intervals - slept))
            cat["litter_need"] = min(100, cat.get("litter_need", 0) + intervals - slept)
        self.last_meter_at = end

    def affect(self) -> Affect | None:
        value = self.tx.connection.execute(
            text("SELECT state FROM cognition_state WHERE character_id = :character"),
            {"character": self.tx.character},
        ).scalar_one_or_none()
        return Affect(**value) if value else None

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

    def drink(self, volume_ml: int) -> None:
        self.body["thirst"] = max(0, self.body["thirst"] - volume_ml // 5)
        self.objects["drinks"] = [
            *self.objects["drinks"][-7:],
            {"at": utc_text(self.tx.now), "ml": volume_ml},
        ]

    def set_pain(self, amount: int) -> None:
        if amount == self.body["pain"]:
            return
        if not self.body["pain"] or amount > self.body["pain"]:
            self.objects["symptom_since"] = utc_text(self.tx.now)
        if not amount:
            self.objects["symptom_since"] = None
        self.body["pain"] = amount

    def bedtime_water_volume(self) -> int:
        drinks = self.objects["drinks"]
        # 晚上隔了较久没喝东西时，角色会倒一大杯。
        last_drink = datetime.fromisoformat(drinks[-1]["at"]) if drinks else None
        return 420 if last_drink is None or self.tx.now - last_drink >= timedelta(hours=7) else 240

    def wake_for_bathroom(self) -> None:
        since = self.tx.state["sleep_since"]
        minutes_asleep = (self.tx.now - since) // timedelta(minutes=1)
        if minutes_asleep < 40:
            return
        earliest = since - timedelta(minutes=90)
        last_bathroom = self.objects["last_bathroom_at"]
        if last_bathroom:
            earliest = max(earliest, datetime.fromisoformat(last_bathroom))
        volume = sum(
            drink["ml"]
            for drink in self.objects["drinks"]
            if earliest < datetime.fromisoformat(drink["at"]) <= since
        )
        # 只有入睡前积累的饮水参与夜间判断，醒来后不会反复结算同一杯水。
        pressure = (
            self.body["bathroom_need"] + volume // 10 + min(24, (minutes_asleep - 40) // 5 * 2)
        )
        if (
            volume < 400
            or pressure < 85
            or not self.allows("bathroom")
            or not self.available("bathroom")
        ):
            return
        key = NIGHT_BATHROOM_PREFIX + self.tx.state["sleep_cycle"]
        self.tx.sleep("awake")
        self.body["bathroom_need"] = min(100, pressure)
        if not self.start("bathroom", key):
            raise RuntimeError("Natural sleep cycle already has a bathroom visit")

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

    def activity_location(self, kind: str) -> str | None:
        if self.locations is None:
            return None
        coffee = self.objects.get("coffee") or {}
        if kind in ("brew_coffee", "drink_coffee"):
            expected = "grounds" if kind == "brew_coffee" else "cup"
            day = (
                self.tx.now.astimezone(ZoneInfo(self.tx.state["world_timezone"])).date().isoformat()
            )
            if coffee.get("stage") != expected or coffee.get("day") != day:
                return None
            return self.locations.choose(kind, coffee["location_id"])
        return self.locations.choose(kind)

    def allows(self, kind: str) -> bool:
        return (
            kind not in COFFEE_ACTIVITIES and kind != "drink_water"
            if self.locations is None
            else self.activity_location(kind) is not None
        )

    def can_continue(self, activity: dict) -> bool:
        kind, location = activity["kind"], activity.get("location_id")
        if self.locations is None:
            return location is None and self.allows(kind)
        if location is None:
            return self.allows(kind)
        if not self.locations.supports(location, kind):
            return False
        # 已磨的咖啡豆和已冲好的咖啡留在原地点。
        return (
            kind not in COFFEE_ACTIVITIES
            or self.activity_location(kind) == location
            or kind == "grind_coffee"
        )

    def bind_legacy_location(self, activity: dict) -> None:
        if activity["location_id"] is not None:
            return
        location = self.activity_location(activity["kind"])
        if location is None:
            return
        # 升级前已开始的任务接续原进度，补齐地点时保留所占资源和结束时间。
        self.tx.connection.execute(
            text("""
                UPDATE room_activities SET location_id=:location
                WHERE character_id=:character AND activity_id=:activity AND status='running'
            """),
            {
                "character": self.tx.character,
                "activity": activity["activity_id"],
                "location": location,
            },
        )
        activity["location_id"] = location
        self.publish(activity)

    def available(self, kind: str, *, releasing: str | None = None) -> bool:
        resources = list(ACTIVITIES[kind].resources)
        return not self.tx.connection.execute(
            text("""
            SELECT 1 FROM room_resource_claims
            WHERE character_id = :character AND resource = ANY(CAST(:resources AS text[]))
              AND activity_id IS DISTINCT FROM :releasing
            LIMIT 1
            """),
            {"character": self.tx.character, "resources": resources, "releasing": releasing},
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
        if activity["location_id"] is not None:
            result["location_id"] = activity["location_id"]
        if activity["kind"] == "draft":
            result["progress"] = {
                "current": len(self.project["checkpoints"]),
                "total": len(DRAFT_NOTES),
                "unit": "checkpoints",
            }
        if activity["kind"] in DIARY_ACTIVITIES:
            result["progress"] = {
                "current": int(activity["status"] == "completed"),
                "total": 1,
                "unit": "pages",
            }
        if activity["kind"] == "game" and self.objects["game"]:
            match = game_view(self.objects["game"])
            result["game"] = match
            result["progress"] = {
                "current": match["frame"],
                "total": match["total"],
                "unit": "frames",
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

    def can_execute(self, intent: ActivityIntent) -> bool:
        kind = intent.kind
        releasing = intent.interrupt["activity_id"] if intent.interrupt else None
        if (
            self.tx.state["sleep_phase"] != "awake"
            or not self.allows(kind)
            or not self.available(kind, releasing=releasing)
            or (kind in DIARY_ACTIVITIES and intent.resume is None and intent.content is None)
        ):
            return False
        if intent.resume is not None:
            return intent.resume["status"] == "paused"
        if not has_materials(self.inventory, kind) or (
            kind == "assemble_model"
            and self.objects["model_kit"] is None
            and not self.inventory["model_kits"]
        ):
            return False
        return (
            self.tx.connection.execute(
                text("""
                SELECT 1 FROM room_activities WHERE character_id=:character AND action_key=:key
            """),
                {"character": self.tx.character, "key": intent.key},
            ).scalar_one_or_none()
            is None
        )

    def execute(
        self, intent: ActivityIntent, decision_id: str | None = None, goal_id: str | None = None
    ) -> bool:
        if not self.can_execute(intent):
            return False
        if intent.interrupt is not None:
            self.pause(intent.interrupt)
        if intent.resume is not None:
            return self.resume(intent.resume, decision_id=decision_id, goal_id=goal_id)
        started = self.start(
            intent.kind,
            intent.key,
            decision_id=decision_id,
            goal_id=goal_id,
            content=intent.content,
        )
        if started and intent.kind in LEISURE:
            local = self.tx.now.astimezone(ZoneInfo(self.tx.state["world_timezone"]))
            self.objects["leisure_slot"] = f"{local.date().isoformat()}:{local.hour // 2}"
        return started

    def start(
        self,
        kind: str,
        key: str,
        *,
        decision_id: str | None = None,
        goal_id: str | None = None,
        content: dict | None = None,
    ) -> bool:
        spec = ACTIVITIES[kind]
        first_assembly = kind == "assemble_model" and self.objects["model_kit"] is None
        if (
            not self.allows(kind)
            or not self.available(kind)
            or not has_materials(self.inventory, kind)
            or (first_assembly and self.inventory["model_kits"] == 0)
            or (kind in DIARY_ACTIVITIES and content is None)
        ):
            return False
        activity = (
            self.tx.connection.execute(
                text("""
            INSERT INTO room_activities (
                character_id, activity_id, action_key, kind, lane, status, started_at,
                due_at, location_id, decision_id, goal_id, content
            ) VALUES (:character, :activity, :key, :kind, :lane, 'running', :now, :due,
                :location, :decision, :goal, CAST(:content AS jsonb))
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
                    "location": self.activity_location(kind),
                    "decision": decision_id,
                    "goal": goal_id,
                    "content": json_value(content),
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
        if kind in ("prepare_noodles", "eat_noodles"):
            start_noodles(self.objects, activity)
        if first_assembly:
            self.change_inventory({"model_kits": -1}, activity)
            self.objects["model_kit"] = []
        if kind == "game":
            side = preferred_game_side(self.tx.connection, self.tx.character, self.game_side)
            self.objects["game"] = new_game(activity, self.tx.now, side)
        if kind in ("use_phone", "use_computer"):
            details = start_device(self.objects, activity)
            self.record_operation(activity, "opened", details)
            self.save_activity_content(activity, self.open_device_content(details["application"]))
        if kind == "read":
            self.save_activity_content(activity, bookshelf_entry(self.objects["read_page"]))
        if kind == "write_diary":
            page = write_diary_revision(
                self.tx,
                date.fromisoformat(content["diary_day"]),
                ZoneInfo(content["timezone"]),
                finalized=False,
            )
            self.save_activity_content(activity, {**content, **page})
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
        self.record_action_result(activity, "started")
        return True

    def pause(self, activity: dict) -> None:
        paused_at = activity["paused_at"] or self.tx.now
        remaining = max(0, (activity["due_at"] - paused_at).total_seconds())
        self.tx.connection.execute(
            text("""
            UPDATE room_activities SET status = 'paused', paused_at=:paused, remaining_seconds=:remaining
            WHERE character_id = :character AND activity_id = :activity AND status = 'running'
            """),
            {
                "character": self.tx.character,
                "activity": activity["activity_id"],
                "paused": paused_at,
                "remaining": remaining,
            },
        )
        self.release(activity)
        activity.update(status="paused", paused_at=paused_at, remaining_seconds=remaining)
        self.publish(activity)
        self.record_action_result(activity, "paused")

    def resume(
        self, activity: dict, *, decision_id: str | None = None, goal_id: str | None = None
    ) -> bool:
        spec = ACTIVITIES[activity["kind"]]
        kind = activity["kind"]
        if not self.allows(kind) or not self.available(kind):
            return False
        location = activity["location_id"]
        if location is None or not self.can_continue(activity):
            location = self.activity_location(kind)
        remaining = activity["remaining_seconds"] if goal_id or activity.get("goal_id") else None
        duration = timedelta(seconds=remaining if remaining is not None else spec.duration)
        if activity["kind"] == "game":
            game = self.objects["game"]
            game["settled_at"] = utc_text(self.tx.now)
            duration = (TOTAL_FRAMES - game["frame"]) * FRAME_PERIOD
        self.tx.connection.execute(
            text("""
            UPDATE room_activities SET status = 'running', due_at = :due, location_id = :location,
                decision_id=COALESCE(:decision, decision_id), goal_id=COALESCE(:goal, goal_id),
                remaining_seconds=NULL, paused_at=NULL
            WHERE character_id = :character AND activity_id = :activity AND status = 'paused'
            """),
            {
                "character": self.tx.character,
                "activity": activity["activity_id"],
                "due": self.tx.now + duration,
                "location": location,
                "decision": decision_id,
                "goal": goal_id,
            },
        )
        self.claim(activity)
        activity.update(status="running", location_id=location, due_at=self.tx.now + duration)
        if decision_id is not None:
            activity["decision_id"] = decision_id
        if goal_id is not None:
            activity["goal_id"] = goal_id
        self.publish(activity)
        self.record_action_result(activity, "resumed")
        return True

    def record_action_result(
        self, activity: dict, result: str, body_change: dict | None = None
    ) -> None:
        if activity.get("decision_id"):
            event = self.tx.emit(
                "room.action_result",
                {
                    "decision_id": activity["decision_id"],
                    "activity_id": activity["activity_id"],
                    "activity_kind": activity["kind"],
                    "result": result,
                    "summary": activity["result_summary"],
                    **({"goal_id": activity["goal_id"]} if activity.get("goal_id") else {}),
                    **({"body_change": body_change} if body_change else {}),
                },
                self.tx.state["state_revision"],
            )
            if self.observe is not None:
                self.observe(self, activity, result, event)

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
        completed = self.tx.connection.execute(
            text("""
            UPDATE room_activities SET status = 'completed', completed_at = :now
            WHERE character_id = :character AND activity_id = :activity AND status = 'running'
            RETURNING activity_id
            """),
            {
                "character": self.tx.character,
                "activity": activity["activity_id"],
                "now": self.tx.now,
            },
        ).scalar_one_or_none()
        if completed is None:
            return
        # 只允许仍在运行的活动结算。同一事务保存库存、结果和回执，重复完成不再产生副作用。
        before = dict(self.body)
        summary = self.apply_result(activity, day)
        self.tx.connection.execute(
            text("""
            UPDATE room_activities SET result_summary=:summary
            WHERE character_id=:character AND activity_id=:activity
            """),
            {"character": self.tx.character, "activity": completed, "summary": summary},
        )
        self.release(activity)
        activity.update(status="completed", result_summary=summary)
        self.publish(activity)
        changed = (
            {
                name: {"before": before[name], "after": value}
                for name, value in self.body.items()
                if before[name] != value
            }
            if activity.get("goal_id")
            else None
        )
        self.record_action_result(activity, "completed", changed)

    def record_operation(self, activity: dict, phase: str, result: dict) -> None:
        location = activity["location_id"]
        name = self.locations.names.get(location) if self.locations is not None else None
        self.tx.emit(
            "room.operation_recorded",
            {
                "activity_id": activity["activity_id"],
                "activity_kind": activity["kind"],
                **({"decision_id": activity["decision_id"]} if activity.get("decision_id") else {}),
                "environment": "virtual_desktop"
                if location == DESKTOP_LOCATION
                else "virtual_room",
                **({"location_id": location} if location else {}),
                **({"location_name": name} if name else {}),
                "phase": phase,
                "result": result,
            },
        )

    def save_activity_content(self, activity: dict, content: dict) -> None:
        self.tx.connection.execute(
            text("""
            UPDATE room_activities SET content=CAST(:content AS jsonb)
            WHERE character_id=:character AND activity_id=:activity
            """),
            {
                "character": self.tx.character,
                "activity": activity["activity_id"],
                "content": json_value(content),
            },
        )

    def open_device_content(self, application: str) -> dict:
        if application == "reading_list":
            return {"title": "虚拟书架阅读清单", "sections": [title for title, _ in BOOKS]}
        if application == "calendar":
            local = self.tx.now.astimezone(ZoneInfo(self.tx.state["world_timezone"]))
            alarm = read_alarm(self.tx.connection, self.tx.character)
            sections = [f"{local:%Y-%m-%d} · {local.tzname()}"]
            if alarm and alarm["status"] == "armed":
                wake = alarm["wake_at"].astimezone(local.tzinfo)
                sections.append(f"已设闹钟 {wake:%Y-%m-%d %H:%M}")
            else:
                sections.append("今天没有已启用的闹钟。")
            return {"title": "作息日历", "sections": sections}
        checks = self.project["checkpoints"]
        sections = [item["text"] for item in checks if isinstance(item.get("text"), str)]
        return {"title": self.project["title"], "sections": sections or ["项目还没有草稿正文。"]}

    def apply_result(self, activity: dict, day: str) -> str:
        kind = activity["kind"]
        if kind in EXERTION:
            clean_body(self.body, -EXERTION[kind])
        if kind in HYGIENE_ACTIONS:
            before = self.body["cleanliness"]
            clean_body(self.body, 100 if kind == "shower" else 32)
            if kind == "shower":
                self.objects["last_shower_at"] = utc_text(self.tx.now)
            self.record_operation(
                activity,
                "completed",
                {"cleanliness_before": before, "cleanliness_after": self.body["cleanliness"]},
            )
            return "已洗澡，身体清爽了些" if kind == "shower" else "已简单清洁"
        if kind in CARE_ACTIONS:
            summary, outcome = care_effect(kind, self.body)
            if kind == "consult_clinic":
                self.tx.connection.execute(
                    text("""
                        UPDATE body_conditions SET unwell=false, temperature_tenths=LEAST(370, temperature_tenths)
                        WHERE character_id=:character
                    """),
                    {"character": self.tx.character},
                )
            if not self.body["pain"]:
                self.objects["symptom_since"] = None
            self.objects["last_care"] = {
                "at": utc_text(self.tx.now),
                "kind": kind,
                "pain": self.body["pain"],
            }
            self.record_operation(activity, "completed", outcome)
            return summary
        if kind == "drink_milk":
            self.drink(240)
            self.record_operation(
                activity, "completed", {"object": "milk_cup", "result": "drank", "volume_ml": 240}
            )
            return "热牛奶已喝完"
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
            if kind == "prepare_noodles":
                product = finish_noodles(self.objects, activity)
                self.record_operation(
                    activity,
                    "completed",
                    {
                        "object": "noodle_bowl",
                        "result": "drained" if product["drain"] else "broth_kept",
                        "product_id": product["id"],
                    },
                )
                return "干捞面已沥水拌好" if product["drain"] else "汤面已泡好，保留汤底"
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
            self.save_activity_content(
                activity, {"title": self.project["title"], "sections": [checkpoint["text"]]}
            )
            self.tx.emit("room.draft_checkpoint", {"project_id": self.project["id"], **checkpoint})
            return checkpoint["text"]
        if kind == "write_diary":
            content = activity["content"]
            page = write_diary_revision(
                self.tx,
                date.fromisoformat(content["diary_day"]),
                ZoneInfo(content["timezone"]),
                finalized=content["finalize"],
            )
            self.save_activity_content(activity, {**content, **page})
            return f"保存了 {page['diary_day']} 的日记"
        if kind == "read_diary":
            content = activity["content"]
            self.objects["diary_recall"] = recall_reference(
                content, activity["activity_id"], self.tx.now
            )
            return f"翻看了 {content['diary_day']} 的日记"
        if kind in ("eat_noodles", "eat_meal"):
            self.body["hunger"] = max(0, self.body["hunger"] - 55)
            self.objects["meal_day"] = day
            if kind == "eat_noodles":
                product = finish_noodles(self.objects, activity)
                self.record_operation(
                    activity,
                    "completed",
                    {
                        "object": "noodle_wrapper",
                        "result": "discarded",
                        "destination": "trash_bin",
                        "product_id": product["id"],
                    },
                )
                return "已吃完泡面，包装已丢入垃圾桶"
            return "已用餐，饥饿下降"
        if kind == "drink_water":
            self.objects["last_water_day"] = day
            local = self.tx.now.astimezone(ZoneInfo(self.tx.state["world_timezone"]))
            volume = 240
            if local.hour == 22:
                volume = self.bedtime_water_volume()
                self.objects["last_bedtime_water_day"] = day
            self.drink(volume)
            self.record_operation(
                activity,
                "completed",
                {"object": "water_cup", "result": "drank", "volume_ml": volume},
            )
            return "在桌边喝了水"
        if kind in COFFEE_ACTIVITIES:
            stage, summary = {
                "grind_coffee": ("grounds", "咖啡豆已磨好"),
                "brew_coffee": ("cup", "咖啡已冲煮"),
                "drink_coffee": ("finished", "已喝完咖啡"),
            }[kind]
            self.objects["coffee"] = {
                "day": day,
                "stage": stage,
                "location_id": activity["location_id"],
            }
            if kind == "drink_coffee":
                self.body["energy"] = min(100, self.body["energy"] + 8)
                self.body["bathroom_need"] = min(100, self.body["bathroom_need"] + 5)
                self.drink(180)
            self.record_operation(activity, "completed", {"coffee_stage": stage})
            return summary
        if kind == "drink_tea":
            self.objects["tea_day"] = day
            self.body["bathroom_need"] = min(100, self.body["bathroom_need"] + 8)
            self.drink(210)
            return "已喝茶并收拾茶杯"
        if kind == "walk":
            self.objects["walk_day"] = day
            return "完成了一次短途散步"
        if kind == "bathroom":
            self.body["bathroom_need"] = 0
            self.objects["last_bathroom_at"] = utc_text(self.tx.now)
            if activity["action_key"].startswith(NIGHT_BATHROOM_PREFIX):
                self.record_operation(
                    activity, "completed", {"object": "toilet", "result": "night_trip"}
                )
            return "已清空当前生理需求"
        if kind in DAILY_ROUTINES:
            days = self.objects["daily_routines"] or {}
            self.objects["daily_routines"] = {**days, kind: day}
            before = self.body["energy"]
            if kind == "short_rest":
                self.body["energy"] = min(100, before + 15)
            self.record_operation(
                activity,
                "completed",
                {
                    "day": day,
                    "energy_before": before,
                    "energy_after": self.body["energy"],
                },
            )
            return DAILY_ROUTINES[kind]
        if kind == "read":
            entry = activity.get("content") or bookshelf_entry(self.objects["read_page"])
            if not activity.get("content"):
                self.save_activity_content(activity, entry)
            self.objects["read_page"] += 3
            return f"已读完《{entry['title']}》的 3 页短篇"
        if kind == "clean":
            self.objects["room_tidy"] = True
            self.objects["clean_day"] = day
            return "工作台已整理"
        if kind == "craft":
            self.objects["craft_steps"] += 1
            return f"虚拟手工活动保存检查点 {self.objects['craft_steps']}"
        if kind == "game":
            game = game_view(self.objects["game"])
            summary = f"本局完成 · {game['frame']} 帧，执行 {game['hand_inputs']} 次方向输入"
            outcome = game
        elif kind == "assemble_model":
            summary, outcome = assemble(self.objects)
        elif kind == "maintain_server":
            summary, outcome = maintain_server(self.objects)
        elif kind in ("feed_cat", "play_with_cat", "clean_litter"):
            summary, outcome = care_for_cat(self.objects["cat"], kind)
        elif kind in ("use_phone", "use_computer"):
            summary, outcome = finish_device(self.objects, self.project, activity)
        else:
            raise ValueError(f"Unsupported room activity: {kind}")
        self.record_operation(activity, "completed", outcome)
        return summary


def execute_first(room: Room, choices: tuple[ActivityIntent, ...]) -> bool:
    return any(room.execute(choice) for choice in choices)


def advance_room(
    tx: RuntimeTransaction,
    *,
    cat_enabled=False,
    game_side: Literal["left", "right"] = "left",
    locations: Locations | None = None,
    dispatch: Callable[[Room, tuple[ActivityIntent, ...]], bool] = execute_first,
    plan: Callable[[Room, datetime, dict | None], None] | None = None,
    observe: Callable[[Room, dict, str, str], None] | None = None,
) -> None:
    room = Room.load(tx)
    room.game_side = game_side
    room.locations = locations
    room.observe = observe
    if tx.now < room.last_meter_at:
        return
    before = json_value(
        (room.inventory, room.body, room.project, room.objects, utc_text(room.last_meter_at))
    )
    local = tx.now.astimezone(ZoneInfo(tx.state["world_timezone"]))
    day = local.date().isoformat()
    if plan is not None:
        room.objects["diary_first_day"] = min(room.objects.get("diary_first_day", day), day)
    room.meter(cat_enabled=cat_enabled)
    running = room.activities("primary")
    active = running[0] if running else None
    public = tx.state["activity"] or {}
    if active and (
        tx.state["sleep_phase"] != "awake"
        or not room.can_continue(active)
        or (tx.state["mode"] == "brain_only" and active["kind"] == "game")
        or (not cat_enabled and active["kind"] in ("feed_cat", "play_with_cat", "clean_litter"))
        or (public.get("activity_id") == active["activity_id"] and public.get("status") == "paused")
    ):
        room.pause(active)
        active = None
    if active:
        room.bind_legacy_location(active)
    for background in room.activities("background"):
        if not room.can_continue(background):
            room.pause(background)
            continue
        room.bind_legacy_location(background)
        if background["due_at"] <= tx.now:
            room.finish(background, day)
    if tx.state["sleep_phase"] == "sleeping":
        if sleep_period(local):
            if plan is not None and room.body["pain"] >= 75:
                tx.sleep("awake")
            else:
                room.wake_for_bathroom()
        else:
            tx.sleep("awake")
    elif tx.state["sleep_phase"] == "awake":
        if active and active["action_key"].startswith(NIGHT_BATHROOM_PREFIX):
            if active["due_at"] <= tx.now:
                room.finish(active, day)
                alarm = read_alarm(tx.connection, tx.character) if sleep_period(local) else None
                woke_by_alarm = (
                    alarm
                    and alarm["status"] == "fired"
                    and alarm["resolved_at"] >= active["started_at"]
                )
                if sleep_period(local) and not woke_by_alarm:
                    tx.sleep("sleeping")
        else:
            finish_checkpoint = bool(
                plan is not None
                and local.hour == 23
                and local.minute < 15
                and active
                and active["kind"] in ("draft", "write_diary")
                and room.body["energy"] >= 45
                and active["due_at"] <= local.replace(minute=15, second=0, microsecond=0)
            )
            if sleep_period(local) and not finish_checkpoint and not room.recently_woke():
                if active:
                    if plan is not None and active["kind"] != "game" and active["due_at"] <= tx.now:
                        room.finish(active, day)
                    else:
                        room.pause(active)
                if plan is not None and local.hour == 23:
                    write_diary_revision(tx, local.date(), local.tzinfo, finalized=False)
                tx.sleep("sleeping")
            else:
                advance_awake(
                    room, local, active, cat_enabled=cat_enabled, dispatch=dispatch, plan=plan
                )
    after = json_value(
        (room.inventory, room.body, room.project, room.objects, utc_text(room.last_meter_at))
    )
    if after != before:
        room.save()


def advance_awake(
    room: Room,
    local: datetime,
    active: dict | None,
    *,
    cat_enabled=False,
    dispatch=execute_first,
    plan: Callable[[Room, datetime, dict | None], None] | None = None,
) -> None:
    day = local.date().isoformat()
    game_enabled = room.tx.state["mode"] != "brain_only"
    background_choices = tuple(
        ActivityIntent(item["kind"], resume=item)
        for item in room.activities("background", "paused")
        if room.allows(item["kind"])
    )
    resumed_background = bool(background_choices) and dispatch(room, background_choices)
    urgent_meal = plan is not None and room.body["hunger"] > 70
    background = (
        None
        if resumed_background
        else choose_background(room, local, allows=room.allows, urgent_meal=urgent_meal)
    )
    if background:
        purpose = "tea" if room.objects["meal_day"] == day and not urgent_meal else "meal"
        if purpose == "tea" or not room.meal_in_progress():
            key = f"{background}:{day}:{purpose}"
            if urgent_meal:
                key += f":{local.hour // 2}"
            dispatch(room, (ActivityIntent(background, key),))
    if active and active["kind"] == "game":
        game = room.objects["game"]
        changed = progress_game(game, room.tx.now)
        if game["frame"] == TOTAL_FRAMES:
            room.finish(active, day)
        elif changed:
            room.publish(active)
        if plan is not None and game["frame"] != TOTAL_FRAMES:
            plan(room, local, active)
        return
    if active and active["due_at"] <= room.tx.now:
        room.finish(active, day)
        return
    if plan is not None:
        plan(room, local, active)
        return
    desired = choose_primary(
        room,
        local,
        boiling=bool(room.activities("background")),
        cat_enabled=cat_enabled,
        game_enabled=game_enabled,
        affect=room.affect() if active is None else None,
        allows=room.allows,
    )
    if active:
        if active["kind"] != "draft" or desired not in (
            "bathroom",
            "eat_noodles",
            "eat_meal",
            "prepare_noodles",
            "feed_cat",
        ):
            return
    paused = [
        item
        for item in room.activities("primary", "paused")
        if (cat_enabled or item["kind"] not in ("feed_cat", "play_with_cat", "clean_litter"))
        and not item["action_key"].startswith(NIGHT_BATHROOM_PREFIX)
        and (game_enabled or item["kind"] != "game")
        and room.allows(item["kind"])
        and (item["kind"] not in COFFEE_ACTIVITIES or item["kind"] == desired)
    ]
    waiting = next((item for item in paused if item["kind"] == desired), None)
    if waiting is None and paused and (desired is None or desired == "clean" or desired in LEISURE):
        waiting = paused[0]
    choices = [ActivityIntent(waiting["kind"], resume=waiting, interrupt=active)] if waiting else []
    if desired == "draft":
        key = f"draft:{len(room.project['checkpoints']) + 1}"
    elif desired in COFFEE_ACTIVITIES:
        key = f"{desired}:{day}:{room.activity_location(desired)}"
    elif desired in LEISURE:
        key = f"{desired}:{day}:{local.hour // 2}"
    elif desired in ("bathroom", "feed_cat"):
        key = f"{desired}:{day}:{local.hour}"
    elif desired == "drink_water" and local.hour == 22:
        key = f"{desired}:{day}:bedtime"
    else:
        key = f"{desired}:{day}"
    if desired is not None:
        choices.append(ActivityIntent(desired, key, interrupt=active))
    if choices:
        dispatch(room, tuple(choices))
