import argparse
import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from sqlite3 import Error as SQLiteError

from digital_life.adapters.blog.delivery import BlogDeliveryLog
from digital_life.adapters.blog.draft import BlogDraft, export_draft
from digital_life.adapters.blog.valaxy import ValaxyDirectoryBackend


def _write_source(args: argparse.Namespace, draft: BlogDraft) -> dict[str, object]:
    if not args.journal:
        raise ValueError("local publication requires an explicit --journal database path")
    if not args.reconcile and args.publish_approved_revision != draft.revision:
        raise PermissionError("local publication requires approval of the exact draft revision")
    backend = ValaxyDirectoryBackend(
        args.site_root,
        args.articles,
        site=args.site,
        reviewed_draft=draft,
    )
    if args.journal.resolve().is_relative_to(backend.root):
        raise ValueError("publication journal must be outside the Valaxy root")
    log = BlogDeliveryLog(args.journal, site=backend.site)
    if args.reconcile:
        return asdict(log.reconcile(draft.revision, backend))
    return asdict(
        log.request(draft, approved_revision=args.publish_approved_revision, backend=backend)
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Preview, stage or release Valaxy Markdown")
    parser.add_argument("--slug", required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--body-file", required=True, type=Path)
    parser.add_argument("--date", required=True, help="ISO 8601 date and time with timezone")
    parser.add_argument("--tag", action="append", default=[])
    parser.add_argument("--category", action="append", default=[])
    destination = parser.add_mutually_exclusive_group()
    destination.add_argument("--stage", type=Path, help="existing local draft directory")
    destination.add_argument("--site-root", type=Path, help="existing local Valaxy root")
    parser.add_argument("--articles", type=Path, default=Path("pages/posts"))
    parser.add_argument("--site", default="makotsu.xyz")
    parser.add_argument("--journal", type=Path, help="SQLite journal outside the Valaxy root")
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument("--publish-approved-revision")
    operation.add_argument(
        "--reconcile", action="store_true", help="check a previously written source"
    )
    args = parser.parse_args()
    try:
        if args.body_file.stat().st_size > 256_000:
            raise ValueError("Markdown exceeds 256000 bytes")
        draft = BlogDraft(
            slug=args.slug,
            title=args.title,
            body=args.body_file.read_text(encoding="utf-8"),
            date=datetime.fromisoformat(args.date),
            tags=tuple(args.tag),
            categories=tuple(args.category),
        )
        if args.site_root:
            output = _write_source(args, draft)
        elif args.publish_approved_revision or args.reconcile or args.journal:
            raise ValueError("publication options require --site-root")
        elif args.stage:
            output = {
                "revision": draft.revision,
                "status": "staged",
                "path": str(export_draft(draft, args.stage)),
            }
        else:
            output = {"revision": draft.revision, "status": "preview", "markdown": draft.markdown()}
    except (KeyError, OSError, SQLiteError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
