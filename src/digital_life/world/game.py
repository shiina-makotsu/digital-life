"""把本地游戏实际执行的帧写入房间状态。"""

from datetime import datetime, timedelta
from hashlib import sha256
from typing import Literal

from digital_life.adapters.games.replay import play_frames
from digital_life.adapters.storage.repository import utc_text

TOTAL_FRAMES = 48
FRAME_PERIOD = timedelta(seconds=5)


def new_game(activity: dict, now: datetime, preferred_side: Literal["left", "right"]) -> dict:
    seed = int.from_bytes(sha256(activity["action_key"].encode()).digest()[:4])
    game = {
        "activity_id": activity["activity_id"],
        "seed": seed,
        "preferred_side": preferred_side,
        "frame": 0,
        "lane": 1,
        "blocked_lane": 0,
        "collisions": 0,
        "hand_inputs": 0,
        "settled_at": utc_text(now - FRAME_PERIOD),
    }
    progress_game(game, now)
    return game


def progress_game(game: dict, now: datetime) -> bool:
    settled = datetime.fromisoformat(game["settled_at"])
    count = min(TOTAL_FRAMES - game["frame"], (now - settled) // FRAME_PERIOD)
    if count <= 0:
        return False
    window = play_frames(
        game["seed"],
        ticks=count,
        start=game["frame"],
        lane=game["lane"],
        preferred_side=game.get("preferred_side", "left"),
    )
    game.update(
        frame=game["frame"] + count,
        lane=window.lane,
        blocked_lane=window.blocked_lane,
        collisions=game["collisions"] + window.report.collisions,
        hand_inputs=game["hand_inputs"] + window.report.hand_executions,
        settled_at=utc_text(settled + FRAME_PERIOD * count),
    )
    return True


def game_view(game: dict) -> dict:
    return {
        "app": "lane_dodge",
        "frame": game["frame"],
        "total": TOTAL_FRAMES,
        "lane": game["lane"],
        "blocked_lane": game["blocked_lane"],
        "collisions": game["collisions"],
        "hand_inputs": game["hand_inputs"],
    }
