"""Compare feasible room activities and voluntary conversation in one turn."""

from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from sqlalchemy import text

from digital_life.cognition.motivation import REVIEW, Motivation
from digital_life.cognition.policy import Affect
from digital_life.cognition.runtime import record_decision
from digital_life.world.care import CARE_ACTIONS, HYGIENE_ACTIONS, HYGIENE_THRESHOLD
from digital_life.world.diary import (
    DIARY_ACTIVITIES,
    RECALL_TOPICS,
    WRITING_TOPICS,
    diary_page,
    next_diary_write,
    remember_page,
)
from digital_life.world.locations import COFFEE_ACTIVITIES
from digital_life.world.policy import (
    ACTIVITIES,
    LEISURE,
    LEISURE_BY_HOUR,
    choose_primary,
    draft_due,
)
from digital_life.world.room import ActivityIntent, Room

POLICY_VERSION = "desire-life-v1"
MEALS = {"prepare_noodles", "eat_noodles", "cook", "eat_meal"}
SAFE_TO_PAUSE = LEISURE | DIARY_ACTIVITIES | {"draft", "short_rest", "walk", "clean", "stretch"}
DRINK_ACTIONS = COFFEE_ACTIVITIES | {"drink_milk", "drink_water", "drink_tea", "brew_tea"}
TERMINALS = {
    "coffee": ("drink_coffee",),
    "milk": ("drink_milk",),
    "tea": ("drink_tea",),
    "water": ("drink_water",),
    "meal": ("eat_meal", "eat_noodles"),
    "hygiene": ("shower", "wipe_down"),
    "care": tuple(sorted(CARE_ACTIONS)),
    "cat": ("feed_cat", "play_with_cat", "clean_litter"),
    "rest": ("short_rest",),
}


@dataclass(frozen=True)
class Option:
    intent: ActivityIntent
    purpose: str
    drive: str
    priority: int = 0
    weight: int = 0
    reason: str = "desired_activity"


class LifeActions:
    def __init__(self, motivation: Motivation, *, cat_enabled: bool, offer_chat, incoming: bool):
        self.motivation = motivation
        self.cat_enabled = cat_enabled
        self.offer_chat = offer_chat
        self.incoming = incoming
        self.drink_considered = []

    def plan(self, room: Room, local: datetime, active: dict | None) -> None:
        if active and active["kind"] not in SAFE_TO_PAUSE:
            return
        tx, body = room.tx, room.body
        affect = room.affect() or Affect()
        unwell = bool(
            tx.connection.execute(
                text("""
                SELECT unwell OR temperature_tenths >= 380
                FROM body_conditions WHERE character_id=:character
            """),
                {"character": tx.character},
            ).scalar_one_or_none()
        )
        conditions = {
            "body": dict(body),
            "unwell": unwell,
            "active": active["activity_id"] if active else None,
            "inventory": dict(room.inventory),
            "mode": tx.state["mode"],
            "places": {place: sorted(items) for place, items in room.locations.inventories.items()}
            if room.locations
            else {},
            "incoming": self.incoming,
        }
        if not self.motivation.due(conditions):
            return
        self.motivation.recalculate(room, affect)
        options = self._options(room, local, active, affect, unwell)
        ordered = sorted(options, key=self._rank, reverse=True)
        urgent = ordered and ordered[0].priority >= 2
        chat = self.motivation.stance("chat")
        seeks_company = chat >= 0 and (
            (chat > 0 and affect.boredom >= 0.48)
            or (affect.boredom >= 0.62 and self.motivation.drives["continuity"]["strength"] >= 57)
        )
        if not active and not urgent and not self.incoming:
            delivery = (
                None
                if self.motivation.awaiting_company()
                else self.offer_chat(seeks_company and chat > 0, not seeks_company)
            )
            if delivery:
                goal = self.motivation.want("chat", "continuity", "boredom")
                goal["checkpoint"] = {"delivery_id": delivery}
                self.motivation.update(goal, "waiting", review_at=tx.now + timedelta(hours=1))
                self.motivation.focus(goal)
                record_decision(
                    tx,
                    "social",
                    "seek_company",
                    POLICY_VERSION,
                    {
                        "goal_id": goal["id"],
                        "executor": "rules",
                        "persona_revision": self.motivation.state["persona_revision"],
                        "candidate_activities": [item.intent.kind for item in ordered],
                    },
                    tx.now,
                )
                return
        if not ordered:
            return
        selected = ordered[0]
        remembered = None
        if (
            not active
            and not urgent
            and not self.incoming
            and selected.intent.kind not in DIARY_ACTIVITIES
        ):
            alternate, remembered = self._consult_diary(room, local, selected, affect)
            if alternate:
                selected = alternate
                ordered.insert(0, alternate)
        self._execute(
            room,
            selected,
            ordered,
            chat > 0 and affect.boredom >= 0.48 and not active,
            remembered=remembered,
        )

    def _rank(self, option: Option) -> tuple[int, int, bool]:
        desire = self.motivation.drives[option.drive]["strength"]
        learned = self.motivation.experiences.get(option.intent.kind, {}).get("count", 0)
        learned_weight = min(6, learned // 2) if self.motivation.stance(option.purpose) == 0 else 0
        return (
            option.priority,
            desire + option.weight + learned_weight,
            option.intent.resume is not None,
        )

    def _options(self, room, local, active, affect, unwell) -> list[Option]:
        day = local.date().isoformat()
        mode = room.tx.state["mode"]
        game_enabled = mode != "brain_only"
        slot = local.hour // 2
        occupied_slot = room.objects["leisure_slot"] == f"{day}:{slot}"
        paused = {
            item["kind"]: item
            for item in room.activities("primary", "paused")
            if not item["action_key"].startswith("bathroom:night:")
        }
        options: list[Option] = []

        def add(kind, purpose, drive, priority=0, weight=0, reason="desired_activity"):
            if self.motivation.stance(purpose) <= -2 or (
                active and (priority < 3 or kind == active["kind"])
            ):
                return
            if kind == "game" and not game_enabled:
                return
            if kind in LEISURE and occupied_slot and kind not in paused:
                return
            if kind in ("feed_cat", "play_with_cat", "clean_litter") and not self.cat_enabled:
                return
            if kind == "draft":
                key = f"draft:{len(room.project['checkpoints']) + 1}"
            elif kind in ("wash_up", "stretch", "walk", "short_rest", "clean"):
                key = f"{kind}:{day}"
            else:
                key = f"{kind}:{day}:{local.hour}:{local.minute // 15}"
            intent = ActivityIntent(kind, key, resume=paused.get(kind), interrupt=active)
            if room.can_execute(intent) and all(item.intent.kind != kind for item in options):
                options.append(Option(intent, purpose, drive, priority, weight, reason))

        body = room.body
        if body["bathroom_need"] >= 85:
            add("bathroom", "bathroom", "recovery", 3, 18, "body_need")
        last_care = room.objects["last_care"]
        pain = body["pain"]
        if pain > 0 or unwell:
            since = room.objects["symptom_since"]
            elapsed = room.tx.now - datetime.fromisoformat(since) if since else timedelta()
            recheck = datetime.fromisoformat(last_care["at"]) + 2 * REVIEW if last_care else None
            priority = 3 if pain >= 75 else 2
            worsening = last_care and pain > last_care["pain"]
            if not recheck or room.tx.now >= recheck or worsening:
                persistent = elapsed >= timedelta(hours=1) or (unwell and last_care is not None)
                reason = "illness" if unwell else "pain"
                if priority == 3 or persistent:
                    add("consult_clinic", "care", "recovery", priority, 65, reason)
                if pain >= 35:
                    add("take_remedy", "care", "recovery", priority, 44, reason)
                add("care_rest", "care", "recovery", priority, 28, reason)
                if not any(item.purpose == "care" for item in options):
                    self.motivation.want(
                        "care", "recovery", reason, requirements=("可用的照护地点",)
                    )
        if body["hygiene_discomfort"] >= HYGIENE_THRESHOLD:
            if self.motivation.stance("shower") > -2:
                add("shower", "hygiene", "recovery", 2, 30, "hygiene_discomfort")
            add("wipe_down", "hygiene", "recovery", 2, 8, "hygiene_discomfort")
            if not any(item.purpose == "hygiene" for item in options):
                self.motivation.want(
                    "hygiene", "recovery", "hygiene_discomfort", requirements=("清洁设施",)
                )
        meal_priority = 3 if body["hunger"] >= 85 else 2 if body["hunger"] > 70 else 1
        for kind in ("eat_noodles", "eat_meal"):
            add(kind, "meal", "recovery", meal_priority, 14, "hunger")
        if body["hunger"] > 70:
            add("prepare_noodles", "meal", "recovery", meal_priority, 12, "hunger")
            if "boil_water" not in {item["kind"] for item in room.activities("background")}:
                add("cook", "meal", "recovery", meal_priority, 10, "hunger")
        self._offer_drinks(room, local, add, options)
        cat = room.objects["cat"] if self.cat_enabled else None
        if cat:
            if cat["hunger"] >= 65:
                add("feed_cat", "cat", "continuity", 1, 25, "cat_hungry")
            if cat.get("litter_need", 0) >= 55:
                add("clean_litter", "cat", "continuity", 1, 20, "cat_litter")

        routine = choose_primary(
            room,
            local,
            boiling=bool(room.activities("background")),
            cat_enabled=self.cat_enabled,
            affect=affect,
            game_enabled=game_enabled,
            allows=lambda kind: kind not in DRINK_ACTIONS and room.allows(kind),
        )
        if routine:
            purpose, drive = self._activity_goal(routine)
            add(routine, purpose, drive, 0, 8, "familiar_routine")
        if not active:
            for kind in paused:
                if kind not in DRINK_ACTIONS | HYGIENE_ACTIONS | CARE_ACTIONS:
                    purpose, drive = self._activity_goal(kind)
                    add(kind, purpose, drive, 1, 18, "resume_checkpoint")
            if draft_due(room.project, day):
                add("draft", "draft", "creation", 0, 7)
            reading_time = 8 <= local.hour < 23
            if reading_time:
                add("read", "read", "curiosity")
            if local.hour >= 10:
                kind = LEISURE_BY_HOUR.get(slot * 2, "read")
                purpose, drive = self._activity_goal(kind)
                add(kind, purpose, drive, 0, 10)
            if body["energy"] <= 23:
                add("short_rest", "rest", "recovery", 2, 12, "fatigue")
            if "write_diary" not in paused:
                self._offer_diary_write(room, local, options)
        return [
            replace(item, weight=item.weight + 12 * self.motivation.stance(item.purpose))
            for item in options
            if self.motivation.stance(item.purpose) >= 0 or item.intent.kind in DRINK_ACTIONS
        ]

    @staticmethod
    def _offer_diary_write(room: Room, local: datetime, options: list[Option]) -> None:
        first = date.fromisoformat(room.objects["diary_first_day"])
        due = next_diary_write(room.tx, local, first)
        if due is None:
            return
        day, finalize = due
        key = f"diary:write:{day}:{'close' if finalize else 'draft'}"
        intent = ActivityIntent(
            "write_diary",
            key,
            content={
                "diary_day": day.isoformat(),
                "timezone": local.tzinfo.key,
                "finalize": finalize,
            },
        )
        if room.can_execute(intent):
            reason = "diary_backfill" if day < local.date() else "diary_reflection"
            options.append(
                Option(
                    intent,
                    "write_diary",
                    "continuity",
                    int(finalize),
                    58 if finalize else 20,
                    reason,
                )
            )

    def _consult_diary(
        self, room: Room, local: datetime, selected: Option, affect: Affect
    ) -> tuple[Option | None, dict | None]:
        kind = selected.intent.kind
        today = local.date()
        recalled = room.objects.get("diary_recall")
        if recalled and recalled["cue"] == kind:
            age = room.tx.now - datetime.fromisoformat(recalled["at"])
            if age < timedelta(hours=1):
                rest = ActivityIntent("short_rest", f"short_rest:{today}")
                if (
                    recalled["learned_rest"]
                    and kind in WRITING_TOPICS
                    and room.body["energy"] <= 42
                    and room.can_execute(rest)
                ):
                    return Option(rest, "rest", "recovery", reason="diary_recalled_rest"), recalled
                return None, None
        before = today - timedelta(days=1)
        event = self.motivation.experiences.get(kind)
        cue = (
            kind
            if kind in RECALL_TOPICS
            and (
                event is None
                or datetime.fromisoformat(event["at"]).astimezone(local.tzinfo).date() < before
            )
            else None
        )
        quiet_reread = (
            affect.boredom >= 0.65
            and local.hour == 15
            and today.toordinal() % 3 == 0
            and selected.priority == 0
        )
        if cue is None and not quiet_reread:
            return None, None
        if not room.allows("read_diary"):
            return None, None
        page = diary_page(room.tx.connection, room.tx.character, before=before, topic=cue)
        if page is None and quiet_reread and cue:
            page = diary_page(room.tx.connection, room.tx.character, before=before)
            cue = None
        if page is None:
            return None, None
        intent = ActivityIntent(
            "read_diary", f"diary:read:{today}", content=remember_page(page, cue)
        )
        if not room.can_execute(intent):
            return None, None
        reason = "diary_forgotten_detail" if cue else "diary_quiet_reread"
        return Option(intent, "read_diary", "continuity", reason=reason), None

    def _offer_drinks(self, room, local, add, options) -> None:
        body = room.body
        thirsty = body["thirst"] >= 48
        urgent = body["thirst"] >= 82
        ready_for_taste = not room.objects["drinks"] or room.tx.now - datetime.fromisoformat(
            room.objects["drinks"][-1]["at"]
        ) >= timedelta(hours=3)
        late_water = (
            local.hour == 22
            and 20 <= local.minute < 56
            and (room.objects["last_bedtime_water_day"] != local.date().isoformat())
        )
        coffee_goal = self.motivation.goals.get("coffee")
        pending_coffee = (
            coffee_goal
            and coffee_goal["status"] == "waiting"
            and self.motivation.stance("coffee") >= 0
        )
        if not (thirsty or ready_for_taste or late_water or pending_coffee):
            return
        coffee = room.objects["coffee"] or {}
        coffee_step = {"grounds": "brew_coffee", "cup": "drink_coffee"}.get(coffee.get("stage"))
        if coffee.get("day") != local.date().isoformat() or coffee_step is None:
            coffee_step = "grind_coffee"
        tea_step = "drink_tea" if room.inventory["tea"] else "brew_tea"
        drink_options = []
        begin = len(options)
        priority = 3 if urgent else 2 if thirsty else 1 if late_water else 0
        drive = "recovery" if thirsty or late_water else "comfort"
        for kind, purpose in (
            ("drink_milk", "milk"),
            (coffee_step, "coffee"),
            (tea_step, "tea"),
            ("drink_water", "water"),
        ):
            add(kind, purpose, drive, priority, 6)
        drink_options.extend(options[begin:])
        del options[begin:]
        self.drink_considered = [
            {"kind": item.intent.kind, "preference": self.motivation.stance(item.purpose)}
            for item in drink_options
        ]
        acceptable = [item for item in drink_options if self.motivation.stance(item.purpose) >= 0]
        if acceptable:
            available = {item.purpose for item in acceptable}
            coffee_desired = self.motivation.stance("coffee") > 0 or (
                self.motivation.stance("coffee") == 0
                and self.motivation.drives["comfort"]["strength"] >= 65
            )
            if coffee_desired and "coffee" not in available and not room.inventory["coffee_beans"]:
                self.motivation.want(
                    "coffee",
                    "comfort",
                    "preferred_drink",
                    requirements=("咖啡豆",),
                    completion=("drink_coffee",),
                )
            options.append(
                max(
                    acceptable,
                    key=lambda item: (
                        self.motivation.stance(item.purpose),
                        int(
                            bool(coffee.get("stage") in {"grounds", "cup"})
                            and item.purpose == "coffee"
                        ),
                        int((thirsty or late_water) and item.purpose == "water"),
                        int(item.purpose == "coffee"),
                    ),
                )
            )
        elif thirsty and len(drink_options) == 1:
            options.append(replace(drink_options[0], reason="only_available_drink", weight=14))

    @staticmethod
    def _activity_goal(kind: str) -> tuple[str, str]:
        if kind in DIARY_ACTIVITIES:
            return kind, "continuity"
        if kind in MEALS:
            return "meal", "recovery"
        if kind in ("feed_cat", "play_with_cat", "clean_litter"):
            return "cat", "continuity"
        if kind in ("draft", "craft", "assemble_model", "maintain_server"):
            return kind, "creation"
        if kind in ("read", "use_computer"):
            return kind, "curiosity"
        if kind in ("clean", "walk", "use_phone"):
            return kind, "autonomy"
        if kind == "short_rest":
            return "rest", "recovery"
        return kind, "comfort"

    def _execute(self, room, selected, ordered, tried_chat: bool, *, remembered=None) -> None:
        intent = selected.intent
        goal = self.motivation.want(
            selected.purpose,
            selected.drive,
            selected.reason,
            requirements=(
                *ACTIVITIES[intent.kind].resources,
                *(name for name, _ in ACTIVITIES[intent.kind].materials),
            ),
            completion=TERMINALS.get(selected.purpose, (intent.kind,)),
        )
        reason = (
            "no_suitable_contact"
            if tried_chat
            and not self.incoming
            and selected.priority < 2
            and not selected.reason.startswith("diary_")
            else selected.reason
        )
        decision_id = record_decision(
            room.tx,
            intent.kind,
            reason,
            POLICY_VERSION,
            {
                "goal_id": goal["id"],
                "drive": selected.drive,
                "candidate_activities": [item.intent.kind for item in ordered],
                "considered_drinks": self.drink_considered,
                "persona_revision": self.motivation.state["persona_revision"],
                "state_revision": room.tx.state["state_revision"],
                "drives": {key: item["strength"] for key, item in self.motivation.drives.items()},
                "body": dict(room.body),
                "executor": "rules",
                **({"diary_recall": remembered} if remembered else {}),
            },
            room.tx.now,
        )
        if room.execute(intent, decision_id, goal["id"]):
            self.motivation.focus(goal)
