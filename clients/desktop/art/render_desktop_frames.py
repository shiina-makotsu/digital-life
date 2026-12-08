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
  const style = outfit?.includes('-') ? outfit : undefined;
  const base = style ? 'underwear' : outfit;
  if (motion === 'walk') {
    const plan = planRoomWalk({x:12,y:84},[{x:88,y:84}],1.777,'full');
    plan.steps = 8;
    const ramp = Math.min(.12, .48 / plan.steps);
    const first = (2 * (1 - ramp) + ramp * plan.steps / 2) * roomStepDuration;
    at = first + frame * 40 * (1 - ramp);
    state = {...roomWalkActor(sampleRoomWalk(plan,at,1)),camera:'full',outfit:base};
  } else if (motion === 'gesture') {
    state = bedExitAction(bedExitDuration,base,false);
    state.bedSupport = undefined;
    const gestures = [
      {head:-.16}, {head:.16}, {head:.08,blink:true},
      {head:-.14,spine:-.095,hands:[[-32,59],[26,-12]]},
      {head:.07,hands:[[-45,40],[47,38]],lift:10},
      {head:-.08,hands:[[-35,94],[30,95]],lift:13},
      {spine:-.08,hands:[[-57,45],[54,38]],lift:7},
      {spine:.12,hands:[[-44,64],[52,70]],lift:18},
      {head:.14,spine:.09,hands:[[-61,108],[27,139]]},
      {head:.06,hands:[[15,47],[25,139]]},
      {head:.06,hands:['mouth',[25,139]]},
      {head:.05,blink:true,hands:[[13,62],[25,139]]},
      {hands:[[-19,138],[52,20]]},
      {head:-.05,hands:[[-25,138],[64,-57]]},
      {head:.07,hands:[[-25,138],[45,-72]]},
      {hands:[[-25,138],[47,33]]},
    ];
    gestures.push(...(outfit.startsWith('pajamas') ? [
      {head:.07,hands:[[-25,136],[38,-34]]},
      {head:.09,blink:true,hands:[[-25,136],'brow']},
      {head:-.08,hands:[[-24,137],[38,-23]]},
      {spine:.05,hands:[[-22,138],[26,32]]},
    ] : [
      {head:.12,spine:-.06,hands:[[69,52],[-70,57]]},
      {head:.10,spine:-.04,hands:[[74,48],[-70,54]]},
      {head:.13,spine:-.07,hands:[[66,52],[-66,58]]},
      {head:.10,spine:-.03,hands:[[70,54],[-72,64]]},
    ]));
    const pose = gestures[frame];
    state.posture.head = pose.head ?? 0;
    state.posture.spine = pose.spine ?? 0;
    state.eyesClosed = Number(Boolean(pose.blink));
    if (pose.lift) {
      state.soles = state.soles.map((foot,index) =>
        objectPoint(foot.x,foot.y-(pose.lift+index*3)));
      if (frame === 7) state.point = objectPoint(state.point.x,state.point.y+11);
    }
    if (pose.hands) {
      const body = roomActorPose(state,at);
      state.relaxedArms = false;
      for (const [index, side] of ['left','right'].entries()) {
        const target = pose.hands[index];
        const shoulder = body.shoulder(index);
        state[side] = target === 'mouth' ? objectPoint(body.mouth.x-4,body.mouth.y+4)
          : target === 'brow' ? objectPoint(body.eyes.x+23*body.scale,body.eyes.y-19*body.scale)
            : objectPoint(shoulder.x+target[0]*body.scale,shoulder.y+target[1]*body.scale);
      }
    }
  } else if (motion === 'rest') {
    const roll = .14 * Math.sin(frame / 12 * Math.PI * 2);
    state = bedRestPosition(base,true,{roll});
  } else if (motion === 'idle') {
    state = bedExitAction(bedExitDuration,base);
    state.posture.spine += [0,.013,.014,-.008][frame];
    state.eyesClosed = Number(frame === 2);
  } else {
    at = frame * bedExitDuration / (desktopNightFrames - 1);
    state = bedExitAction(at,base);
  }
  state.desktopWardrobe = style;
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
            height = {4: 6, 5: 10, 6: 4}.get(frame, 0) if motion == "gesture" else 0
            sheet.paste(actor, (x + left, y + FLOOR - height - actor.height))
            index += 1
    sheet.save(ROOM / "assets" / "makotsu" / name, quality=94, alpha_quality=100, method=6)
    print(f"{name}: {index} frames")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium", type=Path, help="Chromium executable for the frame render")
    parser.add_argument(
        "--interactions-only",
        action="store_true",
        help="Render the action sheets without rest and rise",
    )
    parser.add_argument("--outfits", nargs="+", help="Render only the selected outfits")
    args = parser.parse_args()
    with sync_playwright() as automation:
        browser = automation.chromium.launch(
            executable_path=str(args.chromium) if args.chromium else None,
            args=["--allow-file-access-from-files"],
        )
        page = browser.new_page()
        page.goto((ROOM / "index.html").as_uri())
        count = page.evaluate("desktopNightFrames")
        outfits = page.evaluate(
            "Object.values(desktopWardrobeGroups).flat().filter(id => id !== 'coat')"
        )
        for outfit in args.outfits or outfits:
            if outfit not in outfits:
                parser.error(f"Unknown outfit: {outfit}")
            save_sheet(
                page,
                f"pet-night-actions-{outfit}.webp",
                outfit,
                [("gesture", 20), ("walk", 22)],
                (8, 6),
            )
            if not args.interactions_only:
                save_sheet(
                    page,
                    f"pet-nightwear-{outfit}.webp",
                    outfit,
                    [("idle", 4), ("rest", 12), ("rise", count)],
                    (8, 10),
                )
        if not args.interactions_only and not args.outfits:
            save_sheet(page, "pet-walk.webp", None, [("walk", 22)], (8, 3))
        browser.close()


if __name__ == "__main__":
    main()
