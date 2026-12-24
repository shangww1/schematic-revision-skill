# -*- coding: utf-8 -*-
"""类型化动作登记表加载 / 参数校验 / 统一调用入口（阶段 3）。

设计：
- 登记表：`rules/action-registry.json`（schema=action-registry/1）。每个动作登记
  `name / script / params_schema / preconditions / postconditions / failure_semantics /
  retryable / access`，外加 `transport`（script | bridge_method | local）、`requires_session`、
  `timeout_ms`。
- 真实桥（`CLIBridge`）新增 `invoke_action(name, params)`：强制查表 + 参数校验 + 写
  `steps/<ts>/<seq>_<action>.json`；旧 `invoke` 保留但标 deprecated。
- `call_action(bridge, ...)` 是业务代码统一入口：真实桥走 `invoke_action`；只实现 `invoke`
  的测试替身 / 旧式桥走兼容层（仍先查表校验再调用，仅此 1 处保留旧调用）。

原因码：
- `ACTION_REGISTRY_INVALID`：登记表结构非法
- `ACTION_SCRIPT_MISSING`：script 动作指向的 scripts/<x>.js 不存在
- `UNKNOWN_ACTION`：未登记动作
- `ACTION_PARAM_INVALID`：缺必填参数 / 类型不符 / enum 不符 / 未声明额外参数
- `ACTION_NO_SESSION`：需要会话的动作未提供 session
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = ROOT / "rules" / "action-registry.json"
SCHEMA = "action-registry/1"

REQUIRED_FIELDS = (
    "name", "script", "params_schema", "preconditions", "postconditions",
    "failure_semantics", "retryable", "access", "transport", "requires_session",
)
ACCESS_CHOICES = ("read", "write")
TRANSPORT_CHOICES = ("script", "bridge_method", "local")
PARAM_TYPES = ("string", "number", "integer", "boolean", "object", "array")


class ActionError(RuntimeError):
    """带原因码的动作层错误。"""


def _fail(code: str, detail: str) -> "ActionError":
    return ActionError("%s: %s" % (code, detail))


def validate_registry(doc: Any, *, check_scripts: bool = True) -> dict[str, Any]:
    """校验登记表结构；非法则抛 ACTION_REGISTRY_INVALID / ACTION_SCRIPT_MISSING。"""
    if not isinstance(doc, dict):
        raise _fail("ACTION_REGISTRY_INVALID", "top level must be an object")
    if doc.get("schema") != SCHEMA:
        raise _fail("ACTION_REGISTRY_INVALID", "schema must be %r" % SCHEMA)
    actions = doc.get("actions")
    if not isinstance(actions, dict) or not actions:
        raise _fail("ACTION_REGISTRY_INVALID", "actions must be a non-empty object")
    for key, entry in actions.items():
        if not isinstance(entry, dict):
            raise _fail("ACTION_REGISTRY_INVALID", "%s: entry must be an object" % key)
        for field in REQUIRED_FIELDS:
            if field not in entry:
                raise _fail("ACTION_REGISTRY_INVALID", "%s: missing field %s" % (key, field))
        if str(entry.get("name")) != key:
            raise _fail("ACTION_REGISTRY_INVALID", "%s: name field must equal key" % key)
        if entry.get("access") not in ACCESS_CHOICES:
            raise _fail("ACTION_REGISTRY_INVALID", "%s: bad access %r" % (key, entry.get("access")))
        transport = entry.get("transport")
        if transport not in TRANSPORT_CHOICES:
            raise _fail("ACTION_REGISTRY_INVALID", "%s: bad transport %r" % (key, transport))
        if not isinstance(entry.get("params_schema"), dict):
            raise _fail("ACTION_REGISTRY_INVALID", "%s: params_schema must be object" % key)
        if not isinstance(entry.get("preconditions"), list):
            raise _fail("ACTION_REGISTRY_INVALID", "%s: preconditions must be list" % key)
        if "readback" not in (entry.get("postconditions") or {}):
            raise _fail("ACTION_REGISTRY_INVALID", "%s: postconditions.readback missing" % key)
        if not isinstance(entry.get("retryable"), bool):
            raise _fail("ACTION_REGISTRY_INVALID", "%s: retryable must be bool" % key)
        if not isinstance(entry.get("requires_session"), bool):
            raise _fail("ACTION_REGISTRY_INVALID", "%s: requires_session must be bool" % key)
        if transport == "script":
            script = entry.get("script")
            if not isinstance(script, str) or not script:
                raise _fail("ACTION_REGISTRY_INVALID", "%s: script transport needs script" % key)
            if check_scripts and not (ROOT / "scripts" / script).is_file():
                raise _fail("ACTION_SCRIPT_MISSING", "%s: scripts/%s not found" % (key, script))
        if transport == "bridge_method":
            if not isinstance(entry.get("method"), str) or not entry.get("method"):
                raise _fail("ACTION_REGISTRY_INVALID", "%s: bridge_method needs method" % key)
        if transport == "local":
            if not isinstance(entry.get("handler"), str) or not entry.get("handler"):
                raise _fail("ACTION_REGISTRY_INVALID", "%s: local transport needs handler" % key)
        for pname, spec in entry["params_schema"].items():
            if not isinstance(spec, dict):
                raise _fail("ACTION_REGISTRY_INVALID", "%s: param %s spec must be object" % (key, pname))
            ptype = spec.get("type")
            if ptype not in PARAM_TYPES:
                raise _fail("ACTION_REGISTRY_INVALID", "%s: param %s bad type %r" % (key, pname, ptype))
    return doc


def load_registry(path: str | Path | None = None, *, check_scripts: bool = True) -> dict[str, Any]:
    p = Path(path) if path else REGISTRY_PATH
    if not p.is_file():
        raise _fail("ACTION_REGISTRY_INVALID", "registry file not found: %s" % p)
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise _fail("ACTION_REGISTRY_INVALID", "cannot parse registry: %s" % exc) from exc
    return validate_registry(doc, check_scripts=check_scripts)


def get_action(name: str, registry: dict[str, Any] | None = None) -> dict[str, Any]:
    reg = registry if registry is not None else load_registry()
    entry = (reg.get("actions") or {}).get(str(name))
    if entry is None:
        raise _fail("UNKNOWN_ACTION", "%s（未在 rules/action-registry.json 登记）" % name)
    return entry


def _type_ok(value: Any, ptype: str) -> bool:
    if ptype == "string":
        return isinstance(value, str)
    if ptype == "boolean":
        return isinstance(value, bool)
    if ptype == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if ptype == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if ptype == "object":
        return isinstance(value, dict)
    if ptype == "array":
        return isinstance(value, list)
    return False


def validate_params(entry: dict[str, Any], params: dict[str, Any] | None) -> dict[str, Any]:
    """按 params_schema 校验入参；返回规范化后的 dict。非法抛 ACTION_PARAM_INVALID。"""
    name = str(entry.get("name"))
    p = {} if params is None else params
    if not isinstance(p, dict):
        raise _fail("ACTION_PARAM_INVALID", "%s: params must be an object" % name)
    schema = entry.get("params_schema") or {}
    additional = bool(entry.get("additionalProperties"))
    for pname, spec in schema.items():
        if pname not in p:
            if spec.get("required"):
                raise _fail("ACTION_PARAM_INVALID", "%s: missing required param %r" % (name, pname))
            continue
        val = p[pname]
        ptype = spec.get("type")
        if not _type_ok(val, ptype):
            raise _fail("ACTION_PARAM_INVALID",
                        "%s: param %r must be %s, got %s" % (name, pname, ptype, type(val).__name__))
        enum = spec.get("enum")
        if enum is not None and val not in enum:
            raise _fail("ACTION_PARAM_INVALID", "%s: param %r must be one of %r" % (name, pname, enum))
        if "min" in spec and isinstance(val, (int, float)) and val < spec["min"]:
            raise _fail("ACTION_PARAM_INVALID", "%s: param %r must be >= %s" % (name, pname, spec["min"]))
        if "minLength" in spec and isinstance(val, str) and len(val) < spec["minLength"]:
            raise _fail("ACTION_PARAM_INVALID", "%s: param %r too short" % (name, pname))
    if not additional:
        unknown = sorted(set(p) - set(schema))
        if unknown:
            raise _fail("ACTION_PARAM_INVALID", "%s: unexpected param(s) %s" % (name, unknown))
    return dict(p)


def build_payload(entry: dict[str, Any], params: dict[str, Any] | None) -> dict[str, Any]:
    """脚本动作实际发送的 args：fixed_args 打底（如 pcb_mfg_invoke 的 action），再叠加调用方参数。"""
    payload: dict[str, Any] = {}
    fixed = entry.get("fixed_args") or {}
    if isinstance(fixed, dict):
        payload.update(fixed)
    payload.update(params or {})
    return payload


def _call_local(entry: dict[str, Any], params: dict[str, Any]) -> Any:
    handler = str(entry.get("handler"))
    if handler == "workspace.reset_workspace":
        import workspace as ws

        return ws.reset_workspace(params["pristine"], params["workspace"])
    raise _fail("ACTION_REGISTRY_INVALID", "%s: unknown local handler %r" % (entry.get("name"), handler))


def _call_bridge_method(bridge: Any, entry: dict[str, Any], params: dict[str, Any],
                        session: str | None) -> Any:
    method = str(entry.get("method"))
    if method == "open_project":
        return bridge.open_project(params["project_path"])
    if method == "close_session":
        return bridge.close_session(session)
    if method == "abort_session":
        abort_fn = getattr(bridge, "abort_session", None)
        if callable(abort_fn):
            return abort_fn(session)
        return bridge.close_session(session)
    raise _fail("ACTION_REGISTRY_INVALID", "%s: unknown bridge method %r" % (entry.get("name"), method))


def call_action(
    bridge: Any,
    name: str,
    params: dict[str, Any] | None = None,
    *,
    session: str | None = None,
    out: str | Path | None = None,
    log_name: str | None = None,
    timeout_ms: int | None = None,
    registry: dict[str, Any] | None = None,
) -> Any:
    """业务代码统一入口：查表 → 校验 → 调用（真实桥走 invoke_action；测试替身走兼容层）。"""
    entry = get_action(name, registry=registry)
    p = validate_params(entry, params)
    if entry.get("requires_session") and not session:
        raise _fail("ACTION_NO_SESSION", "%s requires a session id" % name)

    invoke_fn = getattr(bridge, "invoke_action", None)
    if callable(invoke_fn):
        return invoke_fn(name, p, session=session, out=out, log_name=log_name, timeout_ms=timeout_ms)

    transport = entry.get("transport")
    if transport == "local":
        return _call_local(entry, p)
    if transport == "bridge_method":
        return _call_bridge_method(bridge, entry, p, session)
    if transport == "script":
        payload = build_payload(entry, p)
        kwargs: dict[str, Any] = {"args": payload, "log_name": log_name, "out": out}
        if timeout_ms is not None:
            kwargs["timeout_ms"] = timeout_ms
        # 兼容层（deprecated）：只实现 invoke 的测试替身 / 旧式桥走这里；真实 CLIBridge 一律走 invoke_action。
        return bridge.invoke(session, entry["script"], **kwargs)
    raise _fail("ACTION_REGISTRY_INVALID", "%s: unknown transport %r" % (name, transport))
