from __future__ import annotations

import json
import os
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from core import Repository, extract_uploaded_text


ROOT = Path(__file__).resolve().parents[1]
STATIC_ROOT = ROOT / "app" / "static"
DB_PATH = Path(os.environ.get("BEYOND_DB_PATH", ROOT / ".local-data" / "beyond-forgetting.db"))
REPOSITORY = Repository(DB_PATH)

MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
}


class Handler(BaseHTTPRequestHandler):
    server_version = "BeyondForgetting/0.1"

    def log_message(self, format: str, *args: object) -> None:
        print(f"[local] {self.address_string()} - {format % args}")

    def _json(self, payload: object, status: int = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _error(self, message: str, status: int = HTTPStatus.BAD_REQUEST) -> None:
        self._json({"error": message}, status)

    def _payload(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length > 12 * 1024 * 1024:
            raise ValueError("单次导入不能超过 12MB")
        raw = self.rfile.read(length)
        if not raw:
            return {}
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("请求内容不是有效的 UTF-8 JSON") from exc

    def _static(self, path: str) -> None:
        relative = "index.html" if path == "/" else path.lstrip("/")
        candidate = (STATIC_ROOT / relative).resolve()
        if STATIC_ROOT.resolve() not in candidate.parents and candidate != STATIC_ROOT.resolve():
            self._error("路径不可访问", HTTPStatus.FORBIDDEN)
            return
        if not candidate.is_file():
            self._error("页面不存在", HTTPStatus.NOT_FOUND)
            return
        data = candidate.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", MIME_TYPES.get(candidate.suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        try:
            if path == "/api/sources":
                self._json({"sources": REPOSITORY.list_sources()})
            elif path == "/api/claims":
                self._json({"claims": REPOSITORY.list_claims()})
            elif path == "/api/conflicts":
                self._json({"conflicts": REPOSITORY.list_conflicts()})
            elif path == "/api/brief":
                self._json(REPOSITORY.build_brief())
            else:
                self._static(path)
        except ValueError as exc:
            self._error(str(exc))

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            payload = self._payload()
            if path == "/api/import":
                if payload.get("content_base64"):
                    filename = str(payload.get("filename", ""))
                    text = extract_uploaded_text(filename, str(payload["content_base64"]))
                    source_type = Path(filename).suffix.lower().lstrip(".") or "file"
                    title = str(payload.get("title") or filename)
                else:
                    text = str(payload.get("text", ""))
                    source_type = str(payload.get("source_type", "text"))
                    title = str(payload.get("title", "粘贴文本"))
                source = REPOSITORY.add_source(
                    title=title,
                    text=text,
                    source_type=source_type,
                    captured_at=str(payload.get("captured_at", "时间未知")),
                )
                self._json({"source": source}, HTTPStatus.CREATED)
            elif path == "/api/demo/load":
                demo = (ROOT / "examples" / "synthetic-student.md").read_text(encoding="utf-8")
                source = REPOSITORY.add_source(
                    title="合成学生档案：考研还是先就业",
                    text=demo,
                    source_type="md",
                    captured_at="2026-07",
                    demo_only=True,
                )
                self._json({"source": source}, HTTPStatus.OK if source["duplicate"] else HTTPStatus.CREATED)
            elif path == "/api/analyze":
                self._json(REPOSITORY.analyze(reset_resolutions=payload.get("reset_resolutions") is True))
            elif path.startswith("/api/conflicts/") and path.endswith("/resolve"):
                conflict_id = int(path.split("/")[3])
                self._json(REPOSITORY.resolve_conflict(conflict_id, payload))
            else:
                self._error("接口不存在", HTTPStatus.NOT_FOUND)
        except (ValueError, KeyError) as exc:
            self._error(str(exc))

    def do_DELETE(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/project/default":
            REPOSITORY.clear()
            self._json({"deleted": True})
        else:
            self._error("接口不存在", HTTPStatus.NOT_FOUND)


def run(host: str = "127.0.0.1", port: int = 8765) -> None:
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"遗忘之外已在 http://{host}:{port} 启动。按 Ctrl+C 停止。")
    server.serve_forever()


if __name__ == "__main__":
    run()

