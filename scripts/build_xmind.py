#!/usr/bin/env python3
"""Build a Zentao-importable XMind 8 workbook from case JSON.

Usage:
    python3 build_xmind.py --input cases.json --output-dir ./testcases
"""
import argparse
import json
import os
import re
import sys
import uuid
import zipfile
from xml.sax.saxutils import escape

PLACEHOLDER = "[M:待填]"
PRIORITY_RE = re.compile(r"^priority-([123])$")
BAD_EXPECTED = {"通过", "正常", "无异常", "没问题", "没毛病", "pass", "ok", "无"}


def _clean_text(value):
    """Collapse whitespace/newlines into a single line and drop XML-illegal chars."""
    if not isinstance(value, str):
        return None
    value = "".join(ch for ch in value if ch >= " " or ch in "\t\n\r")
    value = re.sub(r"\s+", " ", value).strip()
    return value


def _is_single_line_text(value):
    if not isinstance(value, str):
        return False
    if "\n" in value or "\r" in value:
        return False
    return bool(value.strip())


def _xml_text(value):
    return escape(value, {'"': "&quot;", "'": "&apos;"})


def _is_bad_expected(text):
    norm = re.sub(r"[\s。.！!；;，,]+$", "", text.strip()).lower()
    return norm in BAD_EXPECTED


def _collect_errors(data):
    """Validate input JSON. Returns list of error strings."""
    errors = []
    if not isinstance(data, dict):
        return ["根节点必须是 JSON 对象"]

    title = data.get("title")
    if not _is_single_line_text(title):
        errors.append("title 必须是非空单行字符串")
    elif "[M:" in title or "[C:" in title:
        errors.append("title 不能包含 [M: 或 [C: 标记")

    ctype = data.get("type")
    if ctype != "functional":
        errors.append("type 必须是 functional（接口用例按 api-script-spec.md 生成 Python 脚本，不走 xmind）")

    output_name = data.get("output_name")
    if output_name is not None and not _is_single_line_text(output_name):
        errors.append("output_name 必须是非空单行字符串")

    modules = data.get("modules")
    if not isinstance(modules, list) or not modules:
        errors.append("modules 必须是非空数组")
        return errors

    case_count = 0
    for mi, module in enumerate(modules, 1):
        prefix = f"modules[{mi}]"
        if not isinstance(module, dict):
            errors.append(f"{prefix} 必须是对象")
            continue
        mname = module.get("module")
        if not _is_single_line_text(mname):
            errors.append(f"{prefix}.module 必须是非空单行字符串")
        cases = module.get("cases")
        if not isinstance(cases, list) or not cases:
            errors.append(f"{prefix}.cases 必须是非空数组")
            continue
        for ci, case in enumerate(cases, 1):
            cprefix = f"{prefix}.cases[{ci}]"
            case_count += 1
            if not isinstance(case, dict):
                errors.append(f"{cprefix} 必须是对象")
                continue
            ctitle = case.get("title")
            if not _is_single_line_text(ctitle):
                errors.append(f"{cprefix}.title 必须是非空单行字符串")
            elif "[C:" in ctitle or "[M:" in ctitle:
                errors.append(f"{cprefix}.title 不能包含 [C: 或 [M: 标记")

            priority = case.get("priority")
            if isinstance(priority, bool) or priority not in (1, 2, 3):
                errors.append(f"{cprefix}.priority 必须是整数 1/2/3")

            pre = case.get("preconditions", [])
            if pre is None:
                pre = []
            if not isinstance(pre, list):
                errors.append(f"{cprefix}.preconditions 必须是字符串数组")
            else:
                for pi, p in enumerate(pre, 1):
                    if not _is_single_line_text(p):
                        errors.append(f"{cprefix}.preconditions[{pi}] 必须是非空单行字符串")

            steps = case.get("steps")
            if not isinstance(steps, list) or not steps:
                errors.append(f"{cprefix}.steps 必须是非空数组")
                continue
            total_expected = 0
            for si, step in enumerate(steps, 1):
                sprefix = f"{cprefix}.steps[{si}]"
                if not isinstance(step, dict):
                    errors.append(f"{sprefix} 必须是对象")
                    continue
                action = step.get("action")
                if not _is_single_line_text(action):
                    errors.append(f"{sprefix}.action 必须是非空单行字符串")
                expected = step.get("expected")
                if expected is None:
                    expected = []
                if not isinstance(expected, list):
                    errors.append(f"{sprefix}.expected 必须是字符串数组")
                    continue
                for ei, exp in enumerate(expected, 1):
                    if not _is_single_line_text(exp):
                        errors.append(f"{sprefix}.expected[{ei}] 必须是非空单行字符串")
                    elif _is_bad_expected(exp):
                        errors.append(
                            f"{sprefix}.expected[{ei}] 过于空泛（{exp!r}），请写可观察的具体结果"
                        )
                    else:
                        total_expected += 1
            if total_expected == 0:
                errors.append(f"{cprefix} 至少需要一个非空 expected")
            elif isinstance(steps[-1], dict):
                last_expected = steps[-1].get("expected") or []
                if not last_expected:
                    errors.append(f"{cprefix} 最后一步必须有 expected")
    if case_count == 0 and modules:
        errors.append("modules 中没有任何用例")
    return errors


def _topic(tid, title, children_xml="", marker_id=None):
    parts = [f'<topic id="{tid}">']
    parts.append(f"<title>{_xml_text(title)}</title>")
    if marker_id:
        parts.append(f'<marker-refs><marker-ref marker-id="{marker_id}"/></marker-refs>')
    if children_xml:
        parts.append(f'<children><topics type="attached">{children_xml}</topics></children>')
    parts.append("</topic>")
    return "".join(parts)


def _build_content_xml(data):
    modules_xml = []
    for module in data["modules"]:
        cases_xml = []
        for case in module["cases"]:
            priority = case["priority"]
            case_title = f'{_clean_text(case["title"])}[C:0,P:{priority}]'
            nodes = []
            for pre in case.get("preconditions") or []:
                nodes.append(_topic(uuid.uuid4().hex, _clean_text(pre)))
            for step in case["steps"]:
                expected = step.get("expected") or []
                exp_nodes = "".join(
                    _topic(uuid.uuid4().hex, _clean_text(exp)) for exp in expected
                )
                nodes.append(
                    _topic(uuid.uuid4().hex, _clean_text(step["action"]), children_xml=exp_nodes)
                )
            cases_xml.append(
                _topic(
                    uuid.uuid4().hex,
                    case_title,
                    children_xml="".join(nodes),
                    marker_id=f"priority-{priority}",
                )
            )
        module_xml = _topic(uuid.uuid4().hex, PLACEHOLDER, children_xml="".join(cases_xml))
        modules_xml.append(module_xml)

    root_xml = _topic(uuid.uuid4().hex, _clean_text(data["title"]), children_xml="".join(modules_xml))
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="no"?>'
        '<xmap-content xmlns="urn:xmind:xmap:xmlns:content:2.0" '
        'xmlns:fo="http://www.w3.org/1999/XSL/Format" '
        'xmlns:svg="http://www.w3.org/2000/svg" '
        'xmlns:xhtml="http://www.w3.org/1999/xhtml" '
        'xmlns:xlink="http://www.w3.org/1999/xlink" version="2.0">'
        f'<sheet id="{uuid.uuid4().hex}">{root_xml}</sheet>'
        "</xmap-content>"
    )


def _meta_xml():
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="no"?>'
        '<meta xmlns="urn:xmind:xmap:xmlns:meta:2.0" version="2.0">'
        "<Creator><Name>XMind</Name><Version>R3.7.4.201709040350</Version></Creator>"
        "</meta>"
    )


def _styles_xml():
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="no"?>'
        '<xmap-styles xmlns="urn:xmind:xmap:xmlns:style:2.0" '
        'xmlns:fo="http://www.w3.org/1999/XSL/Format" '
        'xmlns:svg="http://www.w3.org/2000/svg" version="2.0">'
        "<automatic-styles/><named-styles/><map-styles/>"
        "</xmap-styles>"
    )


def _manifest_xml():
    entries = [
        ("META-INF/", ""),
        ("META-INF/manifest.xml", "text/xml"),
        ("content.xml", "text/xml"),
        ("meta.xml", "text/xml"),
        ("styles.xml", "text/xml"),
    ]
    body = "".join(
        f'<file-entry full-path="{p}" media-type="{m}"/>' for p, m in entries
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="no"?>'
        '<manifest xmlns="urn:xmind:xmap:xmlns:manifest:1.0" password-hint="">'
        f"{body}</manifest>"
    )


def _safe_name(name):
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "-", name)
    name = re.sub(r"\s+", " ", name).strip(" .-")
    return name or "testcase"


def _write_xmind(path, data):
    content = _build_content_xml(data)
    tmp_path = path + ".tmp"
    try:
        with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("content.xml", content)
            zf.writestr("meta.xml", _meta_xml())
            zf.writestr("styles.xml", _styles_xml())
            zf.writestr("META-INF/manifest.xml", _manifest_xml())
        os.replace(tmp_path, path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def _summary(data, out_path):
    modules_info = []
    case_count = 0
    step_count = 0
    expected_count = 0
    for idx, module in enumerate(data["modules"], 1):
        cases = module["cases"]
        modules_info.append(
            {
                "index": idx,
                "module": _clean_text(module["module"]),
                "placeholder": PLACEHOLDER,
                "cases": len(cases),
            }
        )
        case_count += len(cases)
        for case in cases:
            steps = case["steps"]
            step_count += len(steps)
            for step in steps:
                expected_count += len(step.get("expected") or [])
    warnings = []
    if len(data["modules"]) > 1:
        warnings.append(
            f"共 {len(data['modules'])} 个模块节点均为 {PLACEHOLDER}，导入前请按 modules 清单顺序替换"
        )
    return {
        "ok": True,
        "file": os.path.abspath(out_path),
        "type": data["type"],
        "title": _clean_text(data["title"]),
        "modules": modules_info,
        "case_count": case_count,
        "step_count": step_count,
        "expected_count": expected_count,
        "warnings": warnings,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate Zentao-importable xmind8 test case file.")
    parser.add_argument("--input", required=True, help="Input case JSON path")
    parser.add_argument("--output-dir", default="testcases", help="Output directory (default: ./testcases)")
    args = parser.parse_args(argv)

    try:
        with open(args.input, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as exc:
        print(json.dumps({"ok": False, "errors": [f"读取 JSON 失败: {exc}"]}, ensure_ascii=False))
        return 1

    errors = _collect_errors(data)
    if errors:
        print(json.dumps({"ok": False, "errors": errors}, ensure_ascii=False))
        return 1

    stem = data.get("output_name") or data["title"]
    filename = f"{_safe_name(stem)}-功能测试用例.xmind"
    os.makedirs(args.output_dir, exist_ok=True)
    out_path = os.path.join(args.output_dir, filename)
    try:
        _write_xmind(out_path, data)
    except Exception as exc:
        print(json.dumps({"ok": False, "errors": [f"生成 xmind 失败: {exc}"]}, ensure_ascii=False))
        return 1

    print(json.dumps(_summary(data, out_path), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
