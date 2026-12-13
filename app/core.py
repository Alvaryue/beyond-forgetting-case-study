from __future__ import annotations

import base64
import hashlib
import io
import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from pypdf import PdfReader


CLAIM_PATTERN = re.compile(
    r"^\s*\[(?P<time>[^\]]+)\]\[(?P<category>事实|推断|建议)\]\s*(?P<statement>.+?)\s*$"
)

CATEGORY_MAP = {"事实": "fact", "推断": "inference", "建议": "recommendation"}


def extract_uploaded_text(filename: str, content_base64: str) -> str:
    """Decode a locally uploaded file without sending it to an external service."""

    suffix = Path(filename).suffix.lower()
    try:
        raw = base64.b64decode(content_base64, validate=True)
    except ValueError as exc:
        raise ValueError("文件内容不是有效的 Base64 数据") from exc

    if suffix in {".txt", ".md", ".markdown"}:
        for encoding in ("utf-8-sig", "utf-8", "gb18030"):
            try:
                return raw.decode(encoding).strip()
            except UnicodeDecodeError:
                continue
        raise ValueError("文本文件编码无法识别，请转换为 UTF-8 后重试")

    if suffix == ".pdf":
        try:
            reader = PdfReader(io.BytesIO(raw))
            text = "\n".join((page.extract_text() or "") for page in reader.pages).strip()
        except Exception as exc:  # pypdf exposes several parser exceptions
            raise ValueError("PDF 无法读取或文件已经损坏") from exc
        if not text:
            raise ValueError("PDF 中没有可提取文本；扫描件需要先做 OCR")
        return text

    raise ValueError("仅支持 Markdown、TXT 和 PDF 文件")


def parse_claims(text: str, default_time: str) -> list[dict[str, str]]:
    claims: list[dict[str, str]] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith(">"):
            continue
        match = CLAIM_PATTERN.match(stripped)
        if match:
            claims.append(
                {
                    "event_time": match.group("time"),
                    "category": CATEGORY_MAP[match.group("category")],
                    "statement": match.group("statement"),
                }
            )
            continue

        statement = re.sub(r"^[-*]\s+", "", stripped)
        if len(statement) < 6:
            continue
        category = "fact"
        if any(word in statement for word in ("应该", "建议", "可以先", "最好")):
            category = "recommendation"
        elif any(word in statement for word in ("可能", "一定", "说明", "意味着", "推测")):
            category = "inference"
        claims.append(
            {"event_time": default_time or "时间未知", "category": category, "statement": statement}
        )
    return claims


class Repository:
    def __init__(self, db_path: Path | str):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _init_schema(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS sources (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    captured_at TEXT NOT NULL,
                    text_hash TEXT NOT NULL,
                    raw_text TEXT NOT NULL,
                    UNIQUE(text_hash)
                );

                CREATE TABLE IF NOT EXISTS claims (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
                    statement TEXT NOT NULL,
                    category TEXT NOT NULL CHECK(category IN ('fact','inference','recommendation')),
                    event_time TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending'
                        CHECK(status IN ('pending','confirmed','outdated','uncertain'))
                );

                CREATE TABLE IF NOT EXISTS conflicts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    claim_ids TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    calibration_question TEXT NOT NULL,
                    resolution TEXT
                );
                """
            )

    def clear(self) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM conflicts")
            connection.execute("DELETE FROM claims")
            connection.execute("DELETE FROM sources")

    def add_source(
        self, *, title: str, text: str, source_type: str = "text", captured_at: str = "时间未知",
        demo_only: bool = False,
    ) -> dict[str, Any]:
        cleaned = text.strip()
        if len(cleaned) < 6:
            raise ValueError("内容太短，至少需要 6 个字符")
        digest = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()
        with self._connect() as connection:
            if demo_only:
                # Check and write in the same transaction, including concurrent imports.
                connection.execute("BEGIN IMMEDIATE")
                if connection.execute(
                    "SELECT 1 FROM sources WHERE text_hash <> ? LIMIT 1", (digest,)
                ).fetchone():
                    raise ValueError("已有资料，未载入案例。请按 README 使用独立的测试库。")
            existing = connection.execute(
                "SELECT * FROM sources WHERE text_hash = ?", (digest,)
            ).fetchone()
            if existing:
                return {**dict(existing), "duplicate": True}
            cursor = connection.execute(
                """
                INSERT INTO sources(source_type,title,captured_at,text_hash,raw_text)
                VALUES(?,?,?,?,?)
                """,
                (source_type, title.strip() or "未命名来源", captured_at or "时间未知", digest, cleaned),
            )
            row = connection.execute("SELECT * FROM sources WHERE id = ?", (cursor.lastrowid,)).fetchone()
            return {**dict(row), "duplicate": False}

    def list_sources(self) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT id,source_type,title,captured_at,text_hash,length(raw_text) AS char_count "
                "FROM sources ORDER BY id"
            ).fetchall()
            return [dict(row) for row in rows]

    def _insert_conflict(
        self, connection: sqlite3.Connection, claim_ids: list[int], reason: str, question: str
    ) -> None:
        connection.execute(
            "INSERT INTO conflicts(claim_ids,reason,calibration_question) VALUES(?,?,?)",
            (json.dumps(claim_ids, ensure_ascii=False), reason, question),
        )

    def analyze(self, *, reset_resolutions: bool = False) -> dict[str, int]:
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if not reset_resolutions and connection.execute(
                "SELECT 1 FROM conflicts WHERE resolution IS NOT NULL AND resolution <> '' LIMIT 1"
            ).fetchone():
                raise ValueError("已有校准记录，本次未重新分析。刷新页面后可确认是否重做。")
            connection.execute("DELETE FROM conflicts")
            connection.execute("DELETE FROM claims")
            sources = connection.execute("SELECT * FROM sources ORDER BY id").fetchall()
            if not sources:
                raise ValueError("请先导入至少一个来源")

            for source in sources:
                for claim in parse_claims(source["raw_text"], source["captured_at"]):
                    connection.execute(
                        """
                        INSERT INTO claims(source_id,statement,category,event_time,status)
                        VALUES(?,?,?,?, 'pending')
                        """,
                        (source["id"], claim["statement"], claim["category"], claim["event_time"]),
                    )

            claims = [dict(row) for row in connection.execute("SELECT * FROM claims ORDER BY id")]
            by_text = {claim["statement"]: claim for claim in claims}

            def find(predicate: Any) -> dict[str, Any] | None:
                return next((claim for claim in claims if predicate(claim["statement"])), None)

            planned_exam = find(lambda text: "计划参加" in text and "研究生" in text)
            no_study = find(lambda text: "学习时间" in text and "0" in text)
            if planned_exam and no_study:
                self._insert_conflict(
                    connection,
                    [planned_exam["id"], no_study["id"]],
                    "长期计划与近期行为证据不一致",
                    "“准备考研”现在仍是已确认计划，还是一条尚未落实或已经变化的旧计划？",
                )

            values_degree = find(lambda text: "仍然重视研究生学历" in text)
            no_degree_needed = find(lambda text: "没有必要继续考虑研究生学历" in text)
            if values_degree and no_degree_needed:
                self._insert_conflict(
                    connection,
                    [values_degree["id"], no_degree_needed["id"]],
                    "当前价值取向与绝对化推断冲突",
                    "找到 AI 相关工作是否真的会改变对学历的重视？需要什么证据才能确认？",
                )

            certain_failure = find(lambda text: "一定会失败" in text)
            target_unknown = find(lambda text: "还没有确定目标院校和专业" in text)
            if certain_failure and target_unknown:
                self._insert_conflict(
                    connection,
                    [certain_failure["id"], target_unknown["id"]],
                    "在关键信息未确定时出现了确定性结论",
                    "目前有哪些事实支持“必然失败”？哪些信息仍未核验？",
                )

            existing_conflicts = connection.execute("SELECT COUNT(*) FROM conflicts").fetchone()[0]
            if existing_conflicts == 0:
                possible_old = [
                    claim
                    for claim in claims
                    if claim["category"] in {"fact", "inference"}
                    and any(word in claim["statement"] for word in ("计划", "决定", "一定", "必须"))
                ]
                for claim in possible_old[:3]:
                    self._insert_conflict(
                        connection,
                        [claim["id"]],
                        "这条陈述可能随时间变化或需要证据支持",
                        "这条陈述现在仍然成立吗？可以用什么来源确认？",
                    )

            claim_count = connection.execute("SELECT COUNT(*) FROM claims").fetchone()[0]
            conflict_count = connection.execute("SELECT COUNT(*) FROM conflicts").fetchone()[0]
            return {"claims": claim_count, "conflicts": conflict_count}

    def list_claims(self) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT claims.*, sources.title AS source_title, sources.captured_at AS source_captured_at
                FROM claims JOIN sources ON sources.id = claims.source_id
                ORDER BY claims.id
                """
            ).fetchall()
            return [dict(row) for row in rows]

    def list_conflicts(self) -> list[dict[str, Any]]:
        claims = {claim["id"]: claim for claim in self.list_claims()}
        with self._connect() as connection:
            rows = connection.execute("SELECT * FROM conflicts ORDER BY id").fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["claim_ids"] = json.loads(item["claim_ids"])
            item["claims"] = [claims[claim_id] for claim_id in item["claim_ids"] if claim_id in claims]
            item["resolution"] = json.loads(item["resolution"]) if item["resolution"] else None
            result.append(item)
        return result

    def resolve_conflict(self, conflict_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        action = payload.get("action")
        if action not in {"confirm_claim", "mark_outdated", "uncertain", "correct"}:
            raise ValueError("未知的校准操作")

        with self._connect() as connection:
            row = connection.execute("SELECT * FROM conflicts WHERE id = ?", (conflict_id,)).fetchone()
            if not row:
                raise ValueError("冲突不存在")
            claim_ids = json.loads(row["claim_ids"])
            selected = payload.get("claim_id")

            if action in {"confirm_claim", "mark_outdated"}:
                if selected not in claim_ids:
                    raise ValueError("请选择当前冲突中的陈述")
                status = "confirmed" if action == "confirm_claim" else "outdated"
                connection.execute("UPDATE claims SET status = ? WHERE id = ?", (status, selected))
                for claim_id in claim_ids:
                    if claim_id != selected:
                        connection.execute("UPDATE claims SET status = 'uncertain' WHERE id = ?", (claim_id,))
            elif action == "uncertain":
                for claim_id in claim_ids:
                    connection.execute("UPDATE claims SET status = 'uncertain' WHERE id = ?", (claim_id,))
            else:
                corrected = str(payload.get("corrected_fact", "")).strip()
                if len(corrected) < 6:
                    raise ValueError("修正事实至少需要 6 个字符")
                for claim_id in claim_ids:
                    connection.execute("UPDATE claims SET status = 'uncertain' WHERE id = ?", (claim_id,))

            resolution = {
                "action": action,
                "claim_id": selected,
                "corrected_fact": str(payload.get("corrected_fact", "")).strip(),
                "evidence_note": str(payload.get("evidence_note", "")).strip(),
            }
            connection.execute(
                "UPDATE conflicts SET resolution = ? WHERE id = ?",
                (json.dumps(resolution, ensure_ascii=False), conflict_id),
            )
        return next(item for item in self.list_conflicts() if item["id"] == conflict_id)

    def build_brief(self) -> dict[str, Any]:
        claims = self.list_claims()
        conflicts = self.list_conflicts()
        corrected = [
            conflict["resolution"]["corrected_fact"]
            for conflict in conflicts
            if conflict["resolution"] and conflict["resolution"].get("corrected_fact")
        ]
        unresolved = [conflict for conflict in conflicts if not conflict["resolution"]]
        uncertain = [claim for claim in claims if claim["status"] in {"pending", "uncertain"}]
        outdated = [claim for claim in claims if claim["status"] == "outdated"]
        confirmed = [claim for claim in claims if claim["status"] == "confirmed"]

        next_actions = []
        if unresolved:
            next_actions.append(f"完成剩余 {len(unresolved)} 处冲突校准")
        if any("学习时间" in claim["statement"] for claim in claims):
            next_actions.append("连续七天记录真实学习时间，而不是沿用计划值")
        if any("岗位" in claim["statement"] or "工作" in claim["statement"] for claim in claims):
            next_actions.append("访谈三名相关岗位从业者，记录进入门槛与日常工作")
        if not next_actions:
            next_actions.append("为仍然不确定的陈述补充来源、时间和可核验证据")

        return {
            "decision": "考研还是先就业",
            "confirmed_facts": [claim["statement"] for claim in confirmed] + corrected,
            "open_questions": [conflict["calibration_question"] for conflict in unresolved]
            + [claim["statement"] for claim in uncertain[:5]],
            "outdated_items": [claim["statement"] for claim in outdated],
            "next_verification_actions": list(dict.fromkeys(next_actions)),
            "progress": {
                "total_conflicts": len(conflicts),
                "resolved_conflicts": len(conflicts) - len(unresolved),
            },
        }

