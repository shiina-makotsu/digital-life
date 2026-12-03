from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from sqlite3 import Connection, connect
from typing import Literal, Protocol
from urllib.parse import urlsplit

from digital_life.adapters.blog.draft import BlogDraft

BackendState = Literal["source_ready", "build_accepted", "published", "failed"]
DeliveryState = Literal[
    "submitting", "source_ready", "build_accepted", "published", "failed", "unknown"
]


@dataclass(frozen=True)
class BlogReceipt:
    status: BackendState
    remote_id: str
    public_url: str | None = None


@dataclass(frozen=True)
class BlogDelivery:
    revision: str
    status: DeliveryState
    remote_id: str | None = None
    public_url: str | None = None


class BlogBackend(Protocol):
    """Bound by the deployer to a verified blog write transport."""

    @property
    def site(self) -> str: ...

    def submit(self, draft: BlogDraft, idempotency_key: str) -> BlogReceipt: ...

    def lookup(self, idempotency_key: str, remote_id: str | None) -> BlogReceipt | None: ...


def _public_url(value: str | None, site: str) -> bool:
    if not value:
        return False
    try:
        url = urlsplit(value)
        return (
            url.scheme == "https"
            and url.hostname == site
            and url.port in {None, 443}
            and url.username is None
            and url.password is None
        )
    except ValueError:
        return False


class BlogDeliveryLog:
    """Persist a send reservation before crossing the publication boundary."""

    def __init__(self, path: Path, site: str = "makotsu.xyz"):
        self._path = path
        self._site = site
        with self._transaction() as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS blog_delivery ("
                "site TEXT NOT NULL, revision TEXT NOT NULL, status TEXT NOT NULL, "
                "remote_id TEXT, public_url TEXT, PRIMARY KEY (site, revision))"
            )

    @contextmanager
    def _transaction(self):
        with closing(connect(self._path)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            yield connection

    def _read(self, connection: Connection, revision: str) -> BlogDelivery | None:
        row = connection.execute(
            "SELECT revision, status, remote_id, public_url FROM blog_delivery "
            "WHERE site = ? AND revision = ?",
            (self._site, revision),
        ).fetchone()
        return BlogDelivery(*row) if row else None

    def request(
        self, draft: BlogDraft, *, approved_revision: str, backend: BlogBackend
    ) -> BlogDelivery:
        if backend.site != self._site or approved_revision != draft.revision:
            raise PermissionError("the target and exact draft revision must be approved")
        revision = draft.revision
        with self._transaction() as connection:
            prior = self._read(connection, revision)
            if prior is not None:
                return prior
            connection.execute(
                "INSERT INTO blog_delivery (site, revision, status) VALUES (?, ?, 'submitting')",
                (self._site, revision),
            )
        try:
            receipt = backend.submit(draft, revision)
        except (OSError, ValueError):
            receipt = None
        return self._record(revision, receipt)

    def reconcile(self, revision: str, backend: BlogBackend) -> BlogDelivery:
        if backend.site != self._site:
            raise PermissionError("publication target does not match the journal")
        with self._transaction() as connection:
            current = self._read(connection, revision)
            if current is None:
                raise KeyError(revision)
            if current.status in {"published", "failed"}:
                return current
        try:
            receipt = backend.lookup(revision, current.remote_id)
        except (OSError, ValueError):
            receipt = None
        return self._record(revision, receipt)

    def _record(self, revision: str, receipt: BlogReceipt | None) -> BlogDelivery:
        with self._transaction() as connection:
            current = self._read(connection, revision)
            assert current is not None
            if current.status in {"published", "failed"}:
                return current
            if (
                receipt is None
                or not isinstance(receipt.remote_id, str)
                or not receipt.remote_id
                or (current.remote_id is not None and current.remote_id != receipt.remote_id)
                or receipt.status not in {"source_ready", "build_accepted", "published", "failed"}
                or (current.status == "build_accepted" and receipt.status == "source_ready")
                or (
                    receipt.status == "published"
                    and not _public_url(receipt.public_url, self._site)
                )
            ):
                result = (
                    current if current.status != "submitting" else BlogDelivery(revision, "unknown")
                )
            else:
                result = BlogDelivery(
                    revision,
                    receipt.status,
                    receipt.remote_id,
                    receipt.public_url if receipt.status == "published" else None,
                )
            connection.execute(
                "UPDATE blog_delivery SET status = ?, remote_id = ?, public_url = ? "
                "WHERE site = ? AND revision = ?",
                (
                    result.status,
                    result.remote_id,
                    result.public_url,
                    self._site,
                    revision,
                ),
            )
            return result
