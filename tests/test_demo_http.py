"""Exercise the public API against an isolated database."""
import http.client
import importlib
import json
from pathlib import Path
import threading

import pytest


@pytest.fixture
def call_api(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "app"))
    db = tmp_path / "sample.db"
    monkeypatch.setenv("BEYOND_DB_PATH", str(db))
    server = importlib.import_module("server")
    monkeypatch.setattr(server, "REPOSITORY", server.Repository(db))
    with server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler) as httpd:
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()

        def call(path, data=None):
            cn = http.client.HTTPConnection("127.0.0.1", httpd.server_port, timeout=5)
            try:
                body = None if data is None else json.dumps(data)
                cn.request("GET" if data is None else "POST", "/api/" + path, body)
                res = cn.getresponse()
                return res.status, json.loads(res.read())
            finally:
                cn.close()

        try:
            yield call
        finally:
            httpd.shutdown()
            thread.join()


def test_demo_refuses_nonempty_project(call_api):
    call = call_api
    assert call("import", {"title": "fixture", "text": "其他测试材料，只用于验证。"})[0] == 201
    before = call("sources")
    assert call("demo/load", {})[0] == 400
    assert call("sources") == before


def test_calibration_survives_repeat_demo_and_unconfirmed_analysis(call_api):
    call = call_api
    assert call("demo/load", {})[0] == 201
    assert call("analyze", {})[1] == {"claims": 10, "conflicts": 3}
    conflict = call("conflicts")[1]["conflicts"][0]
    assert call(f"conflicts/{conflict['id']}/resolve", {"action": "uncertain"})[0] == 200
    before = call("brief")
    assert before[1]["progress"]["resolved_conflicts"] == 1
    assert call("demo/load", {})[1]["source"]["duplicate"] is True
    assert call("analyze", {})[0] == 400
    assert call("analyze", {"reset_resolutions": "false"})[0] == 400
    assert call("brief") == before
    assert call("analyze", {"reset_resolutions": True})[0] == 200
    assert call("brief")[1]["progress"]["resolved_conflicts"] == 0


def test_mixed_project_never_loses_additional_source(call_api):
    call = call_api
    call("demo/load", {})
    call("import", {"title": "fixture", "text": "新增资料，内容仅供测试。"})
    before = call("sources")
    assert len(before[1]["sources"]) == 2
    assert call("demo/load", {})[0] == 400
    assert call("sources") == before
