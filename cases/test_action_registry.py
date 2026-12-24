# -*- coding: utf-8 -*-
"""阶段 3：类型化动作登记表（rules/action-registry.json）与统一调用入口测试。

覆盖：
1. 登记表结构完整、首批动作齐全、script 文件存在、与 revision_spec.KNOWN_ACTIONS 对齐；
2. 每个动作 ≥1 正例 + ≥1 负例（参数缺失/类型错/enum 错/额外参数 → ACTION_PARAM_INVALID）；
3. 未登记动作 → UNKNOWN_ACTION；需要会话但缺 session → ACTION_NO_SESSION；
4. 真实 CLIBridge.invoke_action 在调用 CLI 之前就拒绝非法请求；
5. steps/<ts>/<seq>_<action>.json：入参、返回摘要、判据、耗时、ok/error；
6. 旧 invoke 兼容层：只实现 invoke 的测试替身仍能工作（call_action fallback）。
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import action_registry as ar  # noqa: E402
import revision_spec as rs  # noqa: E402

REG = ar.load_registry()

BATCH_ACTIONS = [
    "open_project", "reset_workspace", "export_netlist", "mutate_layout",
    "export_gerber", "run_drc", "save", "close_session", "abort",
]

VALID_PARAMS = {
    "open_project": {"project_path": "demo.eprj3"},
    "reset_workspace": {"pristine": "", "workspace": ""},  # 运行时替换为 tmp 路径
    "export_netlist": {"requirePageCount": 1},
    "mutate_layout": {"ref": "U2", "dx": -80, "dy": 0},
    "mutate_designator_probe": {"ref": "U2", "newRef": "U2_PROBE"},
    "run_drc": {},
    "save": {"diskFile": "demo.eprj3"},
    "close_session": {},
    "abort": {},
    "export_gerber": {},
    "export_bom": {},
    "export_pnp": {},
    "export_vias": {},
    "export_layers": {},
    "export_mfg_netlist": {},
    "apply_eco": {"contract": {"schema": "eco/1"}},
    "probe_component": {"ref": "U2"},
    "pcb_route_invoke": {"action": "status"},
}


class _FakeBridge:
    """只实现旧式方法（无 invoke_action）的替身：验证兼容层 fallback。"""

    def __init__(self):
        self.calls = []

    def invoke(self, session, js, *, args=None, timeout_ms=None, log_name=None, out=None):
        self.calls.append(("script", js, dict(args or {}), session))
        return {"ok": True, "script": js, "args": dict(args or {})}

    def open_project(self, path):
        self.calls.append(("open_project", str(path)))
        return "sid-fake"

    def close_session(self, session):
        self.calls.append(("close_session", session))
        return {"closed": session}

    def abort_session(self, session):
        self.calls.append(("abort", session))
        return {"aborted": session}


def test_registry_structure_and_first_batch():
    assert REG["schema"] == "action-registry/1"
    actions = REG["actions"]
    for name, entry in actions.items():
        assert entry["name"] == name
        for field in ar.REQUIRED_FIELDS:
            assert field in entry, (name, field)
        assert entry["access"] in ("read", "write"), name
        assert entry["transport"] in ("script", "bridge_method", "local"), name
        assert entry["postconditions"].get("readback"), name
        assert entry["failure_semantics"].get("on_error"), name
        if entry["transport"] == "script":
            assert (ROOT / "scripts" / entry["script"]).is_file(), (name, entry["script"])
    for name in BATCH_ACTIONS:
        assert name in actions, "首批动作缺失: %s" % name


def test_registry_aligns_with_revision_spec_known_actions():
    spec = rs.build_spec({"scope_refs": ["U2"]}, snapshot_sha256="0" * 64,
                         design_refs=["U2", "R1"], layout_mode="move+reattach")
    allowed = set(spec["allowed_actions"])
    assert allowed and allowed <= set(REG["actions"]), (
        "spec.allowed_actions 未全部登记: %s" % sorted(allowed - set(REG["actions"])))
    assert set(rs.KNOWN_ACTIONS) <= set(REG["actions"])


@pytest.mark.parametrize("name", sorted(REG["actions"]))
def test_action_positive(name, tmp_path):
    entry = REG["actions"][name]
    params = dict(VALID_PARAMS.get(name, {}))
    bridge = _FakeBridge()
    session = None
    if name == "reset_workspace":
        (tmp_path / "pristine").mkdir()
        (tmp_path / "pristine" / "demo.eprj3").write_text("x", encoding="utf-8")
        params = {"pristine": str(tmp_path / "pristine"), "workspace": str(tmp_path / "workspace")}
    if entry["requires_session"]:
        session = "sid-1"
    out = ar.call_action(bridge, name, params, session=session)
    if entry["transport"] == "script":
        assert len(bridge.calls) == 1
        kind, js, payload, sent_session = bridge.calls[0]
        assert kind == "script" and js == entry["script"]
        assert sent_session == session
        for k, v in (entry.get("fixed_args") or {}).items():
            assert payload[k] == v
        for k, v in params.items():
            assert payload[k] == v
    elif entry["transport"] == "bridge_method":
        assert bridge.calls and bridge.calls[-1][0] in ("open_project", "close_session", "abort")
    else:  # local
        assert out["workspaceManifest"] and out["workspaceManifest"]["demo.eprj3"]["sha256"]


@pytest.mark.parametrize("name", sorted(REG["actions"]))
def test_action_negative(name, tmp_path):
    entry = REG["actions"][name]
    params = dict(VALID_PARAMS.get(name, {}))
    if name == "reset_workspace":
        params = {"pristine": str(tmp_path / "p"), "workspace": str(tmp_path / "w")}
    bridge = _FakeBridge()
    session = "sid-1" if entry["requires_session"] else None
    schema = entry.get("params_schema") or {}
    required = [k for k, spec in schema.items() if spec.get("required")]
    with pytest.raises(ar.ActionError) as ei:
        if required:
            bad = dict(params)
            bad.pop(required[0])
            ar.call_action(bridge, name, bad, session=session)
        elif "action" in schema:  # pcb_route_invoke enum 负例
            ar.call_action(bridge, name, {"action": "definitely_not_allowed"}, session=session)
        else:
            bad = dict(params)
            bad["__unexpected_param__"] = 1
            ar.call_action(bridge, name, bad, session=session)
    assert "ACTION_PARAM_INVALID" in str(ei.value)
    assert bridge.calls == [], "参数校验必须在任何实际调用之前完成"


def test_unknown_action_and_missing_session_rejected():
    bridge = _FakeBridge()
    with pytest.raises(ar.ActionError) as ei:
        ar.call_action(bridge, "rm_rf", {})
    assert "UNKNOWN_ACTION" in str(ei.value)
    with pytest.raises(ar.ActionError) as ei2:
        ar.call_action(bridge, "export_netlist", {"requirePageCount": 1}, session=None)
    assert "ACTION_NO_SESSION" in str(ei2.value)
    assert bridge.calls == []


def test_param_type_and_enum_validation():
    entry = ar.get_action("mutate_layout", REG)
    assert ar.validate_params(entry, {"ref": "U2", "dx": 1, "dy": 0})["ref"] == "U2"
    with pytest.raises(ar.ActionError) as ei:
        ar.validate_params(entry, {"ref": "U2", "dx": "left", "dy": 0})
    assert "ACTION_PARAM_INVALID" in str(ei.value)
    route = ar.get_action("pcb_route_invoke", REG)
    with pytest.raises(ar.ActionError):
        ar.validate_params(route, {"action": "hack"})
    # additionalProperties=true：作业参数（jobId 等）允许透传
    p = ar.validate_params(route, {"action": "start", "jobId": "j-1", "withLog": True})
    assert p["jobId"] == "j-1"


def test_registry_invalid_and_script_missing(tmp_path):
    bad = {"schema": "action-registry/1", "actions": {}}
    with pytest.raises(ar.ActionError) as ei:
        ar.validate_registry(bad)
    assert "ACTION_REGISTRY_INVALID" in str(ei.value)
    missing = {
        "schema": "action-registry/1",
        "actions": {"x": {
            "name": "x", "script": "no_such_script_xyz.js", "params_schema": {},
            "preconditions": [], "postconditions": {"readback": "r"},
            "failure_semantics": {"on_error": "raise"}, "retryable": False,
            "access": "read", "transport": "script", "requires_session": True,
        }},
    }
    with pytest.raises(ar.ActionError) as ei2:
        ar.validate_registry(missing)
    assert "ACTION_SCRIPT_MISSING" in str(ei2.value)


def test_cli_bridge_invoke_action_rejects_before_cli(tmp_path, monkeypatch):
    from cli_bridge import CLIBridge

    br = CLIBridge("dummy-cli", ROOT, tmp_path / "logs")

    def _boom(*a, **kw):  # noqa: ANN002
        raise AssertionError("CLI 不得被调用")

    monkeypatch.setattr(br, "_run", _boom)
    with pytest.raises(ar.ActionError) as ei:
        br.invoke_action("no_such_action", {})
    assert "UNKNOWN_ACTION" in str(ei.value)
    with pytest.raises(ar.ActionError) as ei2:
        br.invoke_action("mutate_layout", {"ref": "U2", "dx": 1}, session="sid")
    assert "ACTION_PARAM_INVALID" in str(ei2.value)
    with pytest.raises(ar.ActionError) as ei3:
        br.invoke_action("export_netlist", {"requirePageCount": 1})
    assert "ACTION_NO_SESSION" in str(ei3.value)
    assert not (tmp_path / "steps").exists(), "被拒绝的请求不应生成步骤日志"


def test_invoke_action_writes_step_log_and_truncates(tmp_path, monkeypatch):
    from cli_bridge import CLIBridge

    br = CLIBridge("dummy-cli", ROOT, tmp_path / "logs")
    monkeypatch.setattr(br, "_invoke_raw",
                        lambda *a, **kw: {"ok": True, "components": [1, 2], "blob": "x" * 5000})
    res = br.invoke_action("export_netlist", {"requirePageCount": 1},
                           session="sid-1", log_name="cli_export_x.json")
    assert res["ok"] is True
    step_files = sorted((tmp_path / "steps").rglob("*_export_netlist.json"))
    assert len(step_files) == 1
    rec = json.loads(step_files[0].read_text(encoding="utf-8"))
    assert rec["schema"] == "action-step/1" and rec["action"] == "export_netlist"
    assert rec["params"] == {"requirePageCount": 1}
    assert rec["ok"] is True and rec["verdict"] == "PASS"
    assert isinstance(rec["durationMs"], int) and rec["durationMs"] >= 0
    assert rec["resultSummary"]["resultBytes"] > 2000
    assert "resultPreview" in rec["resultSummary"]
    assert rec["postconditions"]["readback"]
    assert step_files[0].stat().st_size < 6000, "大返回必须截断后再落步骤日志"


def test_invoke_action_step_log_records_failure(tmp_path, monkeypatch):
    from cli_bridge import CLIBridge
    from cli_bridge import CLIError

    br = CLIBridge("dummy-cli", ROOT, tmp_path / "logs")

    def _fail(*a, **kw):  # noqa: ANN002
        raise CLIError("boom-123")

    monkeypatch.setattr(br, "_invoke_raw", _fail)
    with pytest.raises(CLIError):
        br.invoke_action("mutate_layout", {"ref": "U2", "dx": -80, "dy": 0}, session="sid-1")
    files = sorted((tmp_path / "steps").rglob("*_mutate_layout.json"))
    assert len(files) == 1
    rec = json.loads(files[0].read_text(encoding="utf-8"))
    assert rec["ok"] is False and rec["verdict"] == "FAIL"
    assert "boom-123" in (rec["error"] or "")


def test_invoke_action_bridge_methods_and_local(tmp_path, monkeypatch):
    from cli_bridge import CLIBridge

    br = CLIBridge("dummy-cli", ROOT, tmp_path / "logs")
    called = {}

    def _fake_open(path):
        called["open"] = path
        return "sid-x"

    def _fake_abort(sid):
        called["abort"] = sid
        return {"ok": True}

    monkeypatch.setattr(br, "open_project", _fake_open)
    monkeypatch.setattr(br, "abort_session", _fake_abort)
    assert br.invoke_action("open_project", {"project_path": "demo.eprj3"}) == "sid-x"
    assert called["open"] == "demo.eprj3"
    br.invoke_action("abort", {}, session="sid-x")
    assert called["abort"] == "sid-x"
    (tmp_path / "p").mkdir()
    (tmp_path / "p" / "demo.eprj3").write_text("1", encoding="utf-8")
    out = br.invoke_action("reset_workspace",
                           {"pristine": str(tmp_path / "p"), "workspace": str(tmp_path / "w")})
    assert out["workspaceManifest"]["demo.eprj3"]
    names = sorted(p.name.split("_", 1)[1] for p in (tmp_path / "steps").rglob("*.json"))
    assert names == ["abort.json", "open_project.json", "reset_workspace.json"]


def test_deprecated_invoke_still_works_via_raw(tmp_path, monkeypatch):
    from cli_bridge import CLIBridge

    br = CLIBridge("dummy-cli", ROOT, tmp_path / "logs")
    monkeypatch.setattr(br, "_invoke_raw", lambda *a, **kw: {"ok": True, "legacy": True})
    assert br.invoke("sid", "export_netlist.js", args={"requirePageCount": 1})["legacy"] is True
