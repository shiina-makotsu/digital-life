from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from threading import Event

import pytest

from digital_life.adapters.blog.delivery import BlogDeliveryLog, BlogReceipt
from digital_life.adapters.blog.draft import BlogConflictError, BlogDraft, export_draft
from digital_life.adapters.blog.valaxy import ValaxyDirectoryBackend


def example():
    return BlogDraft(
        "深夜笔记",
        '标题: "引用"',
        "一份 Markdown 草稿。",
        datetime(2026, 1, 1, tzinfo=UTC),
        ("日常",),
        ("记录",),
    )


class MockBackend:
    site = "makotsu.xyz"

    def __init__(self, submission=None):
        self.calls = 0
        self.submission = submission or BlogReceipt("build_accepted", "build-1")
        self.lookup_reply = None

    def submit(self, draft, key):
        assert key == draft.revision
        self.calls += 1
        return self.submission

    def lookup(self, key, remote_id):
        return self.lookup_reply


def test_valaxy_stage_preserves_content_and_rejects_collision(tmp_path):
    draft = example()
    path = export_draft(draft, tmp_path)
    text = path.read_text()
    assert path.name == "深夜笔记.md"
    assert 'title: "标题: \\"引用\\""' in text
    assert "draft: true" in text and "一份 Markdown 草稿。" in text
    assert export_draft(draft, tmp_path) == path
    with pytest.raises(BlogConflictError):
        export_draft(replace(draft, body="更改稿件"), tmp_path)
    with pytest.raises(ValueError):
        replace(draft, slug="../outside")
    with pytest.raises(ValueError):
        replace(draft, slug="CON")


def test_publish_requires_the_revision_and_keeps_build_distinct(tmp_path):
    draft = example()
    journal = BlogDeliveryLog(tmp_path / "blog.sqlite")
    backend = MockBackend()
    with pytest.raises(PermissionError):
        journal.request(draft, approved_revision="different", backend=backend)
    result = journal.request(draft, approved_revision=draft.revision, backend=backend)
    assert result.status == "build_accepted" and result.public_url is None
    restarted = BlogDeliveryLog(tmp_path / "blog.sqlite")
    assert restarted.request(draft, approved_revision=draft.revision, backend=backend) == result
    assert backend.calls == 1

    backend.lookup_reply = BlogReceipt("published", "build-1", "https://other.example/post/")
    assert restarted.reconcile(draft.revision, backend).status == "build_accepted"
    backend.lookup_reply = BlogReceipt("published", "different", "https://makotsu.xyz/post/")
    assert restarted.reconcile(draft.revision, backend).status == "build_accepted"
    backend.lookup_reply = BlogReceipt("published", "build-1", "https://makotsu.xyz/post/")
    assert restarted.reconcile(draft.revision, backend).status == "published"


def test_unknown_delivery_is_reconciled_without_resubmitting(tmp_path):
    draft = example()
    journal = BlogDeliveryLog(tmp_path / "blog.sqlite")

    class TimeoutBackend(MockBackend):
        def submit(self, draft, key):
            self.calls += 1
            raise TimeoutError

    backend = TimeoutBackend()
    assert (
        journal.request(draft, approved_revision=draft.revision, backend=backend).status
        == "unknown"
    )
    assert (
        journal.request(draft, approved_revision=draft.revision, backend=backend).status
        == "unknown"
    )
    assert backend.calls == 1
    backend.lookup_reply = BlogReceipt("published", "build-1", "https://makotsu.xyz/post/")
    assert journal.reconcile(draft.revision, backend).status == "published"


def test_two_callers_share_one_dispatch_reservation(tmp_path):
    draft = example()
    journal = BlogDeliveryLog(tmp_path / "blog.sqlite")
    dispatching, finish = Event(), Event()

    class PausedBackend(MockBackend):
        def submit(self, draft, key):
            dispatching.set()
            assert finish.wait(timeout=3)
            return super().submit(draft, key)

    backend = PausedBackend()
    with ThreadPoolExecutor(max_workers=1) as pool:
        work = pool.submit(
            journal.request, draft, approved_revision=draft.revision, backend=backend
        )
        assert dispatching.wait(timeout=3)
        assert (
            journal.request(draft, approved_revision=draft.revision, backend=backend).status
            == "submitting"
        )
        finish.set()
        assert work.result(timeout=3).status == "build_accepted"
        assert backend.calls == 1


def _valaxy_root(tmp_path):
    root = tmp_path / "site"
    articles = root / "pages" / "posts"
    articles.mkdir(parents=True)
    (root / "package.json").write_text('{"dependencies":{"valaxy":"1.0.0"}}')
    return root, articles


def test_valaxy_source_requires_approval_and_real_deployment_receipt(tmp_path):
    draft = example()
    root, articles = _valaxy_root(tmp_path)
    log = BlogDeliveryLog(tmp_path / "blog.sqlite")

    receipt = None

    def observe(revision):
        assert revision == draft.revision
        return receipt

    backend = ValaxyDirectoryBackend(
        root, site="makotsu.xyz", reviewed_draft=draft, deployment_receipt=observe
    )
    path = articles / f"{draft.slug}.md"
    with pytest.raises(PermissionError):
        log.request(draft, approved_revision=replace(draft, body="新稿").revision, backend=backend)
    assert not path.exists()
    result = log.request(draft, approved_revision=draft.revision, backend=backend)
    assert result.status == "source_ready" and result.public_url is None
    assert path.read_bytes() == draft.markdown(draft=False).encode()
    assert log.request(draft, approved_revision=draft.revision, backend=backend) == result
    assert log.reconcile(draft.revision, backend) == result

    receipt = BlogReceipt("published", "wrong-revision", "https://makotsu.xyz/posts/post")
    assert log.reconcile(draft.revision, backend) == result
    receipt = BlogReceipt("published", draft.revision, "https://other.example/posts/post")
    assert log.reconcile(draft.revision, backend) == result
    receipt = BlogReceipt("published", draft.revision, "https://makotsu.xyz/posts/post")
    assert log.reconcile(draft.revision, backend).status == "published"


def test_valaxy_rejects_external_directory_or_existing_different_post(tmp_path):
    draft = example()
    root, articles = _valaxy_root(tmp_path)
    with pytest.raises(ValueError):
        ValaxyDirectoryBackend(root, tmp_path, site="makotsu.xyz")
    backend = ValaxyDirectoryBackend(root, site="makotsu.xyz")
    log = BlogDeliveryLog(tmp_path / "blog.sqlite")
    path = articles / f"{draft.slug}.md"
    path.write_text("原有文章", encoding="utf-8")
    result = log.request(draft, approved_revision=draft.revision, backend=backend)
    assert result.status == "failed"
    assert path.read_text(encoding="utf-8") == "原有文章"


def test_valaxy_reconciles_exact_source_after_lost_receipt(tmp_path):
    draft = example()
    root, articles = _valaxy_root(tmp_path)
    log = BlogDeliveryLog(tmp_path / "blog.sqlite")

    class InterruptedWrite(ValaxyDirectoryBackend):
        def submit(self, draft, idempotency_key):
            super().submit(draft, idempotency_key)
            raise OSError("interrupted after source write")

    backend = InterruptedWrite(root, site="makotsu.xyz", reviewed_draft=draft)
    assert log.request(draft, approved_revision=draft.revision, backend=backend).status == "unknown"
    assert (articles / f"{draft.slug}.md").is_file()
    assert log.reconcile(draft.revision, backend).status == "source_ready"
