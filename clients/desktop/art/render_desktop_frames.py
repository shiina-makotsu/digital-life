"""Export transparent desktop sprites from Makotsu's room renderer."""

import argparse
from base64 import b64decode
from io import BytesIO
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

ROOM = Path(__file__).resolve().parents[1] / "room"
CELL = 256
FLOOR = 211
CHARACTER_SCALE = 0.285

SAMPLE = """async ({outfit, motion, frame}) => {
  let state;
  let at = frame * 80;
  if (motion === 'walk') {
    const plan = planRoomWalk({x:12,y:84},[{x:88,y:84}],1.777,'full');
    plan.steps = 8;
    const ramp = Math.min(.12, .48 / plan.steps);
    const first = (2 * (1 - ramp) + ramp * plan.steps / 2) * roomStepDuration;
    at = first + frame * 40 * (1 - ramp);
    state = {...roomWalkActor(sampleRoomWalk(plan,at,1)),camera:'full'};
  } else if (motion === 'rest') {
    const roll = .14 * Math.sin(frame / 12 * Math.PI * 2);
    state = bedRestPosition(outfit,true,{roll});
  } else if (motion === 'idle') {
    state = bedExitAction(bedExitDuration,outfit);
    state.posture.spine += [0,.013,.014,-.008][frame];
    state.eyesClosed = Number(frame === 2);
  } else {
    at = frame * bedExitDuration / (desktopNightFrames - 1);
    state = bedExitAction(at,outfit);
  }
  return roomSet.renderActorFrame(state,at);
}"""


def save_sheet(page, name, outfit, motions, grid):
    sheet = Image.new("RGBA", (grid[0] * CELL, grid[1] * CELL))
    index = 0
    for motion, frames in motions:
        for frame in range(frames):
            sample = page.evaluate(SAMPLE, {"outfit": outfit, "motion": motion, "frame": frame})
            full = Image.open(BytesIO(b64decode(sample["image"].split(",", 1)[1]))).convert("RGBA")
            bounds = full.getchannel("A").getbbox()
            if not bounds:
                raise RuntimeError(f"Empty {outfit} {motion} frame {frame}")
            actor = full.crop(bounds)
            scale = CHARACTER_SCALE / sample["scale"]
            actor = actor.resize(
                (round(actor.width * scale), round(actor.height * scale)), Image.Resampling.LANCZOS
            )
            left = round(CELL / 2 + (bounds[0] - sample["point"]["x"]) * scale)
            if left < 0 or left + actor.width > CELL or actor.height > FLOOR:
                raise RuntimeError(f"Clipped {outfit} {motion} frame {frame}")
            x, y = index % grid[0] * CELL, index // grid[0] * CELL
            sheet.paste(actor, (x + left, y + FLOOR - actor.height))
            index += 1
    sheet.save(ROOM / "assets" / "makotsu" / name, quality=94, alpha_quality=100, method=6)
    print(f"{name}: {index} frames")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium", type=Path, help="Chromium executable for the frame render")
    args = parser.parse_args()
    with sync_playwright() as automation:
        browser = automation.chromium.launch(
            executable_path=str(args.chromium) if args.chromium else None,
            args=["--allow-file-access-from-files"],
        )
        page = browser.new_page()
        page.goto((ROOM / "index.html").as_uri())
        count = page.evaluate("desktopNightFrames")
        for outfit in ("pajamas", "underwear"):
            save_sheet(
                page,
                f"pet-nightwear-{outfit}.webp",
                outfit,
                [("idle", 4), ("rest", 12), ("rise", count)],
                (8, 10),
            )
        save_sheet(page, "pet-walk.webp", None, [("walk", 22)], (8, 3))
        browser.close()


if __name__ == "__main__":
    main()
