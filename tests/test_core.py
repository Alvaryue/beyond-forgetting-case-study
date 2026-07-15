from __future__ import annotations

import base64
import sys
from io import BytesIO
from pathlib import Path

import pytest
from reportlab.pdfgen import canvas


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from core import Repository, extract_uploaded_text  # noqa: E402


@pytest.fixture()
def repository(tmp_path: Path) -> Repository:
    return Repository(tmp_path / "test.db")


def demo_text() -> str:
    return (ROOT / "examples" / "synthetic-student.md").read_text(encoding="utf-8")


def test_text_and_markdown_uploads_are_decoded_locally() -> None:
    encoded = base64.b64encode("[2026-07][事实] 测试内容保存在本地。".encode()).decode()
    assert "保存在本地" in extract_uploaded_text("note.md", encoded)


def test_pdf_upload_extracts_text() -> None:
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer)
    pdf.drawString(72, 720, "Local PDF evidence")
    pdf.save()
    encoded = base64.b64encode(buffer.getvalue()).decode()
    assert "Local PDF evidence" in extract_uploaded_text("evidence.pdf", encoded)


def test_duplicate_source_is_idempotent(repository: Repository) -> None:
    first = repository.add_source(title="demo", text=demo_text(), source_type="md", captured_at="2026-07")
    second = repository.add_source(title="demo", text=demo_text(), source_type="md", captured_at="2026-07")
    assert first["duplicate"] is False
    assert second["duplicate"] is True
    assert len(repository.list_sources()) == 1


def test_analysis_surfaces_conflicts_without_confirming_facts(repository: Repository) -> None:
    repository.add_source(title="demo", text=demo_text(), source_type="md", captured_at="2026-07")
    result = repository.analyze()
    assert result["claims"] >= 8
    assert result["conflicts"] >= 3
    assert {claim["status"] for claim in repository.list_claims()} == {"pending"}


def test_user_resolution_controls_fact_status(repository: Repository) -> None:
    repository.add_source(title="demo", text=demo_text(), source_type="md", captured_at="2026-07")
    repository.analyze()
    conflict = repository.list_conflicts()[0]
    selected = conflict["claims"][0]["id"]
    repository.resolve_conflict(
        conflict["id"],
        {"action": "confirm_claim", "claim_id": selected, "evidence_note": "用户根据记录确认"},
    )
    claims = {claim["id"]: claim for claim in repository.list_claims()}
    assert claims[selected]["status"] == "confirmed"
    assert repository.build_brief()["progress"]["resolved_conflicts"] == 1


def test_corrected_fact_enters_brief(repository: Repository) -> None:
    repository.add_source(title="demo", text=demo_text(), source_type="md", captured_at="2026-07")
    repository.analyze()
    conflict = repository.list_conflicts()[0]
    repository.resolve_conflict(
        conflict["id"],
        {
            "action": "correct",
            "corrected_fact": "当前仍考虑考研，但尚未形成稳定学习行为。",
            "evidence_note": "以最近七天记录为准",
        },
    )
    assert "当前仍考虑考研" in " ".join(repository.build_brief()["confirmed_facts"])


def test_clear_removes_all_local_records(repository: Repository) -> None:
    repository.add_source(title="demo", text=demo_text(), source_type="md", captured_at="2026-07")
    repository.analyze()
    repository.clear()
    assert repository.list_sources() == []
    assert repository.list_claims() == []
    assert repository.list_conflicts() == []

