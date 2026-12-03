import hashlib
import json
import os
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile


class BlogConflictError(ValueError):
    """A destination already contains a different revision."""


def _valid_label(value: str, limit: int) -> bool:
    return (
        bool(value.strip())
        and len(value) <= limit
        and not any(unicodedata.category(char) in {"Cc", "Cs"} for char in value)
    )


@dataclass(frozen=True)
class BlogDraft:
    slug: str
    title: str
    body: str
    date: datetime
    tags: tuple[str, ...] = ()
    categories: tuple[str, ...] = ()

    def __post_init__(self):
        slug = unicodedata.normalize("NFC", self.slug)
        if not (
            slug
            and len(slug) <= 80
            and slug[0].isalnum()
            and all(char.isalnum() or char in {"-", "_"} for char in slug)
        ):
            raise ValueError("slug must contain letters, numbers, hyphens or underscores")
        stem = slug.casefold()
        if stem in {"con", "prn", "aux", "nul"} or (
            len(stem) == 4 and stem[:3] in {"com", "lpt"} and stem[-1] in "123456789¹²³"
        ):
            raise ValueError("slug is reserved on Windows")
        if not _valid_label(self.title, 200) or not self.body.strip() or "\x00" in self.body:
            raise ValueError("title and Markdown body are required")
        if len(self.body.encode("utf-8")) > 256_000 or self.date.utcoffset() is None:
            raise ValueError("Markdown is too large or the date lacks an explicit timezone")
        for values, limit in ((self.tags, 10), (self.categories, 5)):
            if len(values) > limit or not all(_valid_label(value, 60) for value in values):
                raise ValueError("invalid tags or categories")
        object.__setattr__(self, "slug", slug)

    def markdown(self, *, draft: bool = True) -> str:
        title = json.dumps(self.title.strip(), ensure_ascii=False)
        tags = json.dumps(self.tags, ensure_ascii=False)
        categories = json.dumps(self.categories, ensure_ascii=False)
        draft_line = "draft: true\n" if draft else ""
        return (
            f"---\ntitle: {title}\ndate: {self.date.isoformat()}\n"
            f"tags: {tags}\ncategories: {categories}\n{draft_line}"
            f"---\n\n{self.body.strip()}\n"
        )

    @property
    def revision(self) -> str:
        return hashlib.sha256(f"{self.slug}\n{self.markdown()}".encode()).hexdigest()


def export_draft(draft: BlogDraft, directory: Path) -> Path:
    """Write a draft to an explicitly chosen staging directory."""
    return write_markdown(directory / f"{draft.slug}.md", draft.markdown())


def matches_markdown(path: Path, markdown: str) -> bool:
    expected = markdown.encode()
    return (
        not path.is_symlink()
        and path.is_file()
        and path.stat().st_size == len(expected)
        and path.read_bytes() == expected
    )


def write_markdown(path: Path, markdown: str) -> Path:
    """Create a complete Markdown file or reuse an exact existing copy."""
    with NamedTemporaryFile(dir=path.parent, prefix=".draft-", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(markdown.encode())
        except BaseException:
            stream.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        try:
            os.link(temporary, path)
        except FileExistsError:
            if not matches_markdown(path, markdown):
                raise BlogConflictError(
                    "existing draft differs from the requested revision"
                ) from None
    finally:
        temporary.unlink(missing_ok=True)
    return path
