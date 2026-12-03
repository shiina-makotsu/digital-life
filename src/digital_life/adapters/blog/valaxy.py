import json
import re
from collections.abc import Callable
from pathlib import Path

from digital_life.adapters.blog.delivery import BlogReceipt
from digital_life.adapters.blog.draft import (
    BlogConflictError,
    BlogDraft,
    matches_markdown,
    write_markdown,
)


class ValaxyDirectoryBackend:
    """Stage approved sources in a local Valaxy installation."""

    def __init__(
        self,
        root: Path,
        articles: Path = Path("pages/posts"),
        *,
        site: str,
        reviewed_draft: BlogDraft | None = None,
        deployment_receipt: Callable[[str], BlogReceipt | None] | None = None,
    ):
        if not re.fullmatch(r"(?:[a-z0-9]+(?:-[a-z0-9]+)*\.)+[a-z0-9]+", site):
            raise ValueError("site must be a hostname")
        if articles.anchor or not articles.parts or ".." in articles.parts:
            raise ValueError("articles must be a relative directory within the Valaxy root")
        self.root = root.resolve(strict=True)
        self._articles = (self.root / articles).resolve(strict=True)
        if not self._articles.is_relative_to(self.root) or not self._articles.is_dir():
            raise ValueError("articles must be an existing directory within the Valaxy root")
        manifest = self.root / "package.json"
        if manifest.is_symlink() or not manifest.is_file():
            raise ValueError("Valaxy root must contain a local package.json")
        package = json.loads(manifest.read_text(encoding="utf-8"))
        if not isinstance(package, dict) or not any(
            isinstance(package.get(field), dict) and "valaxy" in package[field]
            for field in ("dependencies", "devDependencies")
        ):
            raise ValueError("package.json must declare Valaxy")
        self._site = site
        self._reviewed_draft = reviewed_draft
        self._deployment_receipt = deployment_receipt

    @property
    def site(self) -> str:
        return self._site

    def _path(self, draft: BlogDraft) -> Path:
        return self._articles / f"{draft.slug}.md"

    def submit(self, draft: BlogDraft, idempotency_key: str) -> BlogReceipt:
        if draft.revision != idempotency_key:
            raise ValueError("the idempotency key must match the reviewed draft")
        try:
            write_markdown(self._path(draft), draft.markdown(draft=False))
        except BlogConflictError:
            return BlogReceipt("failed", idempotency_key)
        return BlogReceipt("source_ready", idempotency_key)

    def lookup(self, idempotency_key: str, remote_id: str | None) -> BlogReceipt | None:
        if remote_id is not None and remote_id != idempotency_key:
            raise ValueError("receipt identity does not match the reviewed draft")
        if self._deployment_receipt is not None:
            receipt = self._deployment_receipt(idempotency_key)
            if receipt is not None:
                if receipt.remote_id != idempotency_key:
                    raise ValueError("deployment receipt belongs to another revision")
                return receipt
        draft = self._reviewed_draft
        if (
            draft is not None
            and draft.revision == idempotency_key
            and matches_markdown(self._path(draft), draft.markdown(draft=False))
        ):
            return BlogReceipt("source_ready", idempotency_key)
        return None
