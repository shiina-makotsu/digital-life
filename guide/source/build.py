"""Build the offline guide from tracked documents and verified GitHub release metadata."""

import argparse
import base64
import io
import json
import re
import subprocess
import tomllib
from pathlib import Path
from urllib.request import Request, urlopen

from content import GRAPH, GROUPS, PICTURES, REFS, TOPICS
from PIL import Image

WORK = Path(__file__).resolve().parent
REPO = WORK.parents[1]
REMOTE = "https://github.com/shiina-makotsu/digital-life"
RELEASE_API = "https://api.github.com/repos/shiina-makotsu/digital-life/releases?per_page=60"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=REPO, text=True).strip()


revision = git("rev-parse", "HEAD")
version = tomllib.loads((REPO / "pyproject.toml").read_text())["project"]["version"]
baseline = json.loads((REPO / "schemas/project-baseline.v1.json").read_text(encoding="utf-8"))
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument(
    "--releases", type=Path, help="saved JSON response from the GitHub releases API"
)
parser.add_argument("--published-version", default=version, help="verified download version")
args = parser.parse_args()
published_version = args.published_version
if args.releases:
    releases = json.loads(args.releases.read_text(encoding="utf-8"))
else:
    request = Request(RELEASE_API, headers={"Accept": "application/vnd.github+json"})
    with urlopen(request, timeout=15) as response:
        releases = json.load(response)
tags = [release["tag_name"] for release in releases if not release["draft"]]
assets = {
    asset["name"]
    for release in releases
    if release["tag_name"] == f"v{published_version}" and not release["draft"]
    for asset in release["assets"]
}
for suffix in (
    "windows-x86_64-portable.exe",
    "windows-x86_64.zip",
    "linux-x86_64.zip",
    "macos-arm64.zip",
    "macos-x86_64.zip",
):
    filename = f"digital-life-{published_version}-{suffix}"
    assert {filename, filename + ".sha256"} <= assets
documents = set(git("ls-files", "*.md").splitlines())
covered = {topic["source"] for topic in TOPICS}
assert documents == covered, (sorted(documents - covered), sorted(covered - documents))
keys = [topic["id"] for topic in TOPICS]
assert len(set(keys)) == len(keys)
assert f"release-v{version.replace('.', '-')}" in keys
category_ids = {group[0] for group in GROUPS}
order = {}
for topic in TOPICS:
    assert topic["group"] in category_ids and re.fullmatch(r"[a-z0-9-]+", topic["id"])
    assert 2 <= len(topic["steps"]) <= 5
    assert all(related in keys or related in category_ids for related in topic["related"])
    assert all(len(step) == 2 or (len(step) == 3 and step[2] in keys) for step in topic["steps"])
    assert all((REPO / path).exists() for _, path in topic.get("outputs", []))
    assert not topic.get("picture") or topic["picture"] in PICTURES
    paragraphs = [step[1] for step in topic["steps"]] + topic.get("notes", [])
    references = list(dict.fromkeys(re.findall(r"\{ref:([a-z0-9-]+)\}", "\n".join(paragraphs))))
    assert all(ref in REFS for ref in references)
    topic["references"] = references
    for key in references:
        order[key] = True

map_keys = [node[0] for node in GRAPH["nodes"]]
assert all(key in keys for key in map_keys)
assert all(edge[0] in map_keys and edge[1] in map_keys for edge in GRAPH["edges"])

images = {}
for key, (path, name, caption) in PICTURES.items():
    image = Image.open(REPO / path).convert("RGB")
    image.thumbnail((1050, 735))
    buffer = io.BytesIO()
    image.save(buffer, format="WEBP", quality=82, method=6)
    content = base64.b64encode(buffer.getvalue()).decode("ascii")
    link = (
        f"{REMOTE}/releases/download/v0.12.2/windows-portable-storage.png"
        if key == "storage"
        else f"{REMOTE}/blob/{revision}/{path}"
    )
    images[key] = dict(
        src="data:image/webp;base64," + content,
        title=name,
        credit=caption,
        width=image.width,
        height=image.height,
        link=link,
    )
    print(f"{key:10} {image.width:4}×{image.height:<4} {len(buffer.getvalue()):7,} bytes")

for mode in baseline["core_replay"]["modes"]:
    values = [
        mode["label"],
        *(
            baseline["core_replay"][key]
            for key in ("sleep_cycles", "project_checkpoints", "inbound_messages")
        ),
        *(
            mode[key]
            for key in ("human_calls", "background_calls", "input_tokens", "output_tokens")
        ),
    ]
    assert "| " + " | ".join(map(str, values)) + " |" in (REPO / "docs/core-replay.md").read_text()

payload = dict(
    repo=REMOTE,
    revision=revision,
    version=version,
    publishedVersion=published_version,
    replayModes=baseline["core_replay"]["modes"],
    documentCount=len(documents),
    releaseTags=tags,
    groups=GROUPS,
    topics=TOPICS,
    graph=GRAPH,
    refs=REFS,
    referenceOrder=list(order),
    images=images,
)
serialized = json.dumps(payload, ensure_ascii=False, indent=2).replace("<", "\\u003c")
template = (WORK / "template.html").read_text(encoding="utf-8")
script = (WORK / "runtime.js").read_text(encoding="utf-8")
output = REPO / "guide" / "index.html"
output.write_text(
    template.replace("@@DATA@@", serialized).replace("@@APP@@", script.rstrip()), encoding="utf-8"
)
print(
    f"{output}: {len(TOPICS)} visual topics, {len(documents)} source documents, {len(order)} references, {output.stat().st_size:,} bytes"
)
