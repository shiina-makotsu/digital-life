import argparse
import json
from dataclasses import asdict

from digital_life.adapters.games.replay import replay_minigame


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Replay the deterministic virtual Digital Life minigame."
    )
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--ticks", type=int, default=60)
    args = parser.parse_args()
    if not 1 <= args.ticks <= 10000:
        parser.error("--ticks must be between 1 and 10000")
    print(json.dumps(asdict(replay_minigame(args.seed, ticks=args.ticks)), indent=2))


if __name__ == "__main__":
    main()
