from dataclasses import replace
from threading import Event, Thread
from time import monotonic, sleep

from digital_life.adapters.games.hand import GameHand, GameObservation, VirtualKeyboard
from digital_life.adapters.games.replay import FastBrain, GameStrategy, replay_minigame


def test_seeded_game_is_replayable_and_has_no_hand_model_calls():
    first = replay_minigame(40, ticks=100)
    second = replay_minigame(40, ticks=100)

    assert (first.hand_executions, first.rejected_actions, first.collisions) == (
        second.hand_executions,
        second.rejected_actions,
        second.collisions,
    )
    assert first.hand_executions > 0 and first.collisions == 0
    assert first.rejected_actions == first.hand_model_calls == 0
    assert first.released_all_keys
    assert 0 <= first.p50_latency_ms <= first.p95_latency_ms


def test_stale_observation_duplicate_action_and_reconnect_are_fenced():
    now = 1
    keyboard = VirtualKeyboard()
    hand = GameHand(keyboard, clock=lambda: now)
    session = hand.open_session("fixture")
    first = GameObservation(session, 1, now, 1, 1, 3)
    brain = FastBrain(GameStrategy(1))
    assert hand.accept_observation(first)
    action = brain.react(first)
    assert action is not None

    receipt = hand.execute(action)
    assert receipt.status == "succeeded"
    assert hand.execute(action) == receipt
    assert hand.execute(replace(action, hold_ms=13)).code == "action_conflict"
    assert hand.execution_count == 1
    assert (
        hand.execute(replace(action, action_id="different")).code == "observation_already_applied"
    )

    assert hand.accept_observation(replace(first, revision=2))
    assert hand.execute(replace(action, action_id="stale")).code == "stale_observation"
    assert not hand.accept_observation(first)

    hand.close_session(session)
    assert keyboard.held_keys == frozenset()
    new = hand.open_session("fixture")
    assert new.revision > session.revision
    assert not hand.accept_observation(first)
    assert hand.execute(action) == receipt
    assert hand.execute(replace(action, action_id="late")).code == "inactive_session"
    assert hand.execution_count == 1


def test_local_clock_expiry_and_foreign_session_stop_do_not_leak_keys():
    now = 10
    keyboard = VirtualKeyboard()
    hand = GameHand(keyboard, clock=lambda: now, lease_ms=55)
    session = hand.open_session("demo")
    observation = GameObservation(session, 1, now, 1, 1, 3)
    assert hand.accept_observation(observation)
    action = FastBrain(GameStrategy(1)).react(observation)
    assert action is not None

    assert hand.execute(replace(action, hold_ms=65, action_id="too-long")).code == "invalid_hold"
    assert hand.execute(replace(action, expected_lane=2, action_id="different-lane")).code == (
        "precondition_failed"
    )
    assert hand.execute(action).status == "succeeded"
    hand.close_session(replace(session, revision=2))
    assert keyboard.held_keys == frozenset({"left"})

    now += action.hold_ms
    hand.watchdog_tick()
    assert not keyboard.held_keys

    now = 64
    second = replace(observation, revision=2, observed_monotonic_ms=now)
    assert hand.accept_observation(second)
    next_action = FastBrain(GameStrategy(1)).react(second)
    assert next_action is not None and hand.execute(next_action).status == "succeeded"
    now = 65
    hand.watchdog_tick()
    assert not keyboard.held_keys
    assert not hand.renew_lease(session)


def test_watchdog_releases_held_input_without_another_decision():
    clock = [20]
    keyboard = VirtualKeyboard()
    hand = GameHand(keyboard, clock=lambda: clock[0])
    entered = Event()
    allow_reply = Event()

    def mock_slow_chat():
        entered.set()
        allow_reply.wait(1)

    chat = Thread(target=mock_slow_chat)
    chat.start()
    try:
        assert entered.wait(1)
        with hand.watchdog(poll_ms=1):
            session = hand.open_session("concurrent-chat")
            observation = GameObservation(session, 1, clock[0], 1, 1, 3)
            assert hand.accept_observation(observation)
            action = FastBrain(GameStrategy(1)).react(observation)
            assert action is not None and hand.execute(action).status == "succeeded"
            assert keyboard.held_keys
            clock[0] += action.hold_ms
            deadline = monotonic() + 1
            while keyboard.held_keys and monotonic() < deadline:
                sleep(0.001)
            assert not keyboard.held_keys
            assert not allow_reply.is_set()
    finally:
        allow_reply.set()
        chat.join()


def test_new_strategy_activates_at_checkpoint_only():
    hand = GameHand(VirtualKeyboard(), clock=lambda: 1)
    session = hand.open_session("demo")
    brain = FastBrain(GameStrategy(1, "left"))
    observation = GameObservation(session, 1, 1, 1, 1, 3)

    assert brain.stage_strategy(GameStrategy(3, "right"))
    assert not brain.stage_strategy(GameStrategy(2, "right"))
    before, after = brain.react(observation), brain.react(observation, checkpoint=True)
    assert before is not None and before.key == "left"
    assert after is not None and after.key == "right"
    assert brain.strategy_revision == 3
