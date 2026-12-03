import argparse
import json
import os
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from digital_life.ops.backup import BackupError, create_backup, inspect_archive, restore_isolated


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Back up and verify an isolated Digital Life database."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("backup").add_argument("archive", type=Path)
    commands.add_parser("inspect").add_argument("archive", type=Path)
    restore = commands.add_parser("restore")
    restore.add_argument("archive", type=Path)
    restore.add_argument("--target-name", required=True)
    args = parser.parse_args()
    try:
        if args.command == "backup":
            result = create_backup(os.getenv("DL_DATABASE_URL", ""), args.archive)
        elif args.command == "inspect":
            result = inspect_archive(args.archive)
        else:
            result = restore_isolated(
                os.getenv("DL_RESTORE_DATABASE_URL", ""), args.target_name, args.archive
            )
    except BackupError as error:
        parser.exit(1, f"{error}\n")
    except (OSError, SQLAlchemyError):
        parser.exit(
            1, "Database or file operation failed. Check the PostgreSQL and filesystem logs.\n"
        )
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
