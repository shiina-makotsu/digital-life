from collections import OrderedDict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from threading import Event, Lock, Thread
from time import monotonic_ns
from typing import Literal

Key = Literal["left", "right"]
Status = Literal["succeeded", "failed", "expired"]


def monotonic_ms() -> int:
    return monotonic_ns() // 1_000_000


@dataclass(frozen=True)
class GameSession:
    session_id: str
    revision: int


@dataclass(frozen=True)
class GameObservation:
    session: GameSession
    revision: int
    observed_monotonic_ms: int
    lane: int
    blocked_lane: int
    lanes: int

    def __post_init__(self):
        if (
            self.revision < 1
            or self.observed_monotonic_ms < 0
            or not 0 <= self.lane < self.lanes
            or not 0 <= self.blocked_lane < self.lanes
        ):
            raise ValueError("Invalid structured game observation")


@dataclass(frozen=True)
class KeyAction:
    action_id: str
    session: GameSession
    observation_revision: int
    dispatch_by_monotonic_ms: int
    key: Key
    hold_ms: int
    expected_lane: int


@dataclass(frozen=True)
class HandReceipt:
    action_id: str
    status: Status
    recorded_monotonic_ms: int
    code: str | None = None


class VirtualKeyboard:
    """The fixture owns this in-memory input device."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._keys: set[Key] = set()

    @property
    def held_keys(self) -> frozenset[Key]:
        with self._lock:
            return frozenset(self._keys)

    def press(self, key: Key) -> None:
        with self._lock:
            self._keys.add(key)

    def release(self, key: Key) -> None:
        with self._lock:
            self._keys.discard(key)


class GameHand:
    """A leased virtual hand with an independent local key watchdog."""

    def __init__(
        self,
        keyboard: VirtualKeyboard,
        *,
        clock: Callable[[], int] = monotonic_ms,
        lease_ms: int = 120,
        max_hold_ms: int = 60,
        observation_max_age_ms: int = 100,
    ) -> None:
        if min(lease_ms, max_hold_ms, observation_max_age_ms) < 1:
            raise ValueError("Game time limits must be positive")
        self.keyboard = keyboard
        self.clock = clock
        self.lease_ms = lease_ms
        self.max_hold_ms = max_hold_ms
        self.observation_max_age_ms = observation_max_age_ms
        self._lock = Lock()
        self._session: GameSession | None = None
        self._session_revision = 0
        self._lease_until = 0
        self._observation: GameObservation | None = None
        self._last_applied_revision = 0
        self._holds: dict[Key, int] = {}
        self._receipts: OrderedDict[tuple[GameSession, str], tuple[KeyAction, HandReceipt]] = (
            OrderedDict()
        )
        self._watchdog_running = False
        self.execution_count = 0
        self.rejection_count = 0

    @property
    def model_calls(self) -> int:
        return 0

    def open_session(self, session_id: str) -> GameSession:
        if not session_id:
            raise ValueError("Game session identifier cannot be empty")
        with self._lock:
            self._close_locked()
            self._session_revision += 1
            self._session = GameSession(session_id, self._session_revision)
            self._lease_until = self.clock() + self.lease_ms
            self._last_applied_revision = 0
            return self._session

    def renew_lease(self, session: GameSession) -> bool:
        with self._lock:
            now = self.clock()
            self._expire_locked(now)
            if session != self._session:
                return False
            self._lease_until = now + self.lease_ms
            return True

    def accept_observation(self, observation: GameObservation) -> bool:
        with self._lock:
            now = self.clock()
            self._expire_locked(now)
            if observation.session != self._session:
                return False
            if not 0 <= now - observation.observed_monotonic_ms < self.observation_max_age_ms:
                return False
            previous = self._observation
            if previous is not None and (
                observation.revision <= previous.revision
                or observation.observed_monotonic_ms < previous.observed_monotonic_ms
            ):
                return False
            self._observation = observation
            return True

    def execute(self, action: KeyAction) -> HandReceipt:
        with self._lock:
            now = self.clock()
            self._expire_locked(now)
            key = (action.session, action.action_id)
            previous = self._receipts.get(key)
            if previous is not None:
                if previous[0] != action:
                    return self._rejected(action, "failed", now, "action_conflict")
                return previous[1]
            if action.session != self._session:
                return self._rejected(action, "expired", now, "inactive_session")
            result = self._execute_locked(action, now)
            self._receipts[key] = (action, result)
            if len(self._receipts) > 512:
                self._receipts.popitem(last=False)
            return result

    def _execute_locked(self, action: KeyAction, now: int) -> HandReceipt:
        observation = self._observation
        if observation is None or action.observation_revision != observation.revision:
            return self._rejected(action, "expired", now, "stale_observation")
        if (
            now >= action.dispatch_by_monotonic_ms
            or now - observation.observed_monotonic_ms >= self.observation_max_age_ms
        ):
            return self._rejected(action, "expired", now, "deadline_expired")
        if action.expected_lane != observation.lane:
            return self._rejected(action, "failed", now, "precondition_failed")
        if not action.action_id or action.key not in ("left", "right"):
            return self._rejected(action, "failed", now, "invalid_action")
        if not 1 <= action.hold_ms <= self.max_hold_ms:
            return self._rejected(action, "failed", now, "invalid_hold")
        if action.observation_revision <= self._last_applied_revision:
            return self._rejected(action, "failed", now, "observation_already_applied")
        for key in tuple(self._holds):
            self.keyboard.release(key)
        self._holds.clear()
        self.keyboard.press(action.key)
        self._holds[action.key] = min(
            now + action.hold_ms, action.dispatch_by_monotonic_ms, self._lease_until
        )
        self._last_applied_revision = action.observation_revision
        self.execution_count += 1
        return HandReceipt(action.action_id, "succeeded", now)

    def _rejected(self, action: KeyAction, status: Status, now: int, code: str) -> HandReceipt:
        self.rejection_count += 1
        return HandReceipt(action.action_id, status, now, code)

    def close_session(self, session: GameSession) -> None:
        """Focus loss, disconnection, sleep and completion close the session."""
        with self._lock:
            if session == self._session:
                self._close_locked()

    def _close_locked(self) -> None:
        for key in self._holds:
            self.keyboard.release(key)
        self._holds.clear()
        self._session = None
        self._observation = None

    def _expire_locked(self, now: int) -> None:
        if self._session is not None and now >= self._lease_until:
            self._close_locked()
            return
        for key, until in list(self._holds.items()):
            if now >= until:
                self.keyboard.release(key)
                del self._holds[key]

    def watchdog_tick(self) -> None:
        with self._lock:
            self._expire_locked(self.clock())

    @contextmanager
    def watchdog(self, *, poll_ms: int = 5) -> Iterator[None]:
        if poll_ms < 1:
            raise ValueError("Watchdog interval must be positive")
        with self._lock:
            if self._watchdog_running:
                raise RuntimeError("A watchdog is already running")
            self._watchdog_running = True
        stop = Event()

        def watch() -> None:
            while not stop.wait(poll_ms / 1_000):
                self.watchdog_tick()

        thread = Thread(target=watch, name="digital-life-virtual-hand", daemon=True)
        thread.start()
        try:
            yield
        finally:
            stop.set()
            thread.join()
            with self._lock:
                self._watchdog_running = False
                self._close_locked()
