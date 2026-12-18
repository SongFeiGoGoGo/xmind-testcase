# 功能用例 JSON 结构与脚本契约

AI 先把**功能测试用例**写入 JSON，再由 `scripts/build_xmind.py` 校验并生成 `.xmind`。不要跳过 JSON 直接手写 xmind。接口测试用例不经过本 JSON，按 `api-script-spec.md` 直接生成 Python 脚本。

## 1. 文件组织

- 功能用例写一个 JSON 文件：`functional.json`（或输出目录内其他 `.json` 名）。
- `type` 字段固定为 `functional`。
- JSON 放在输出目录下的临时位置或直接放 `testcases/`（生成后可保留供复查）。

## 2. Schema

```json
{
  "title": "v1.2.0 订单管理",
  "type": "functional",
  "output_name": "v1.2.0-订单管理",
  "modules": [
    {
      "module": "订单列表",
      "cases": [
        {
          "title": "订单列表-按订单号搜索-精确匹配",
          "priority": 2,
          "preconditions": [
            "已登录且存在订单号为 SO001 的订单"
          ],
          "steps": [
            {
              "action": "进入订单列表页",
              "expected": []
            },
            {
              "action": "在搜索框输入 SO001 并点击搜索",
              "expected": [
                "列表仅展示订单号为 SO001 的记录，总数显示 1"
              ]
            }
          ]
        }
      ]
    }
  ]
}
```

字段说明：

| 字段 | 必填 | 说明 |
|---|---|---|
| `title` | 是 | 根节点标题（版本号/需求名），单行 |
| `type` | 是 | 固定为 `functional` |
| `output_name` | 否 | 输出文件名主干；缺省用 `title` 清理非法字符后的值 |
| `modules` | 是 | 非空数组，每个元素对应一个 `[M:待填]` 模块节点 |
| `modules[].module` | 是 | 模块中文名，仅用于交付清单与日志，不写进 xmind 节点 |
| `modules[].cases` | 是 | 非空用例数组 |
| `cases[].title` | 是 | 用例标题，不带 `[C:0,P:x]` 后缀；脚本自动追加 |
| `cases[].priority` | 是 | 整数 1 / 2 / 3；脚本映射 `[C:0,P:n]` 与 marker `priority-n` |
| `cases[].preconditions` | 否 | 前置条件字符串数组，渲染为用例下叶子节点，放在步骤前 |
| `cases[].steps` | 是 | 非空步骤数组 |
| `steps[].action` | 是 | 步骤/动作文本，非空 |
| `steps[].expected` | 是 | 预期结果数组；允许某步骤为空数组，但每条用例至少一个步骤的 `expected` 非空，且最后一步必须有预期 |

校验规则（脚本会拒绝违规输入）：

- `title`、`module`、`cases[].title`、`action` 均为非空字符串，不能包含换行。
- 不允许空 `modules`、空 `cases`、空 `steps`。
- 不允许用例标题已带 `[C:` 或 `[M:` 标记，避免重复。
- 预期结果不能是“通过”“正常”“无异常”等无信息文本（脚本按黑名单做轻量拦截，AI 同样要避免）。
- 字段中出现未转义控制字符由脚本清洗；XML 特殊字符脚本转义。

## 3. 脚本调用

```bash
python3 <skill_dir>/scripts/build_xmind.py \
  --input <cases.json> \
  --output-dir <输出目录>
```

- 输出文件名：`<output_name 或 title>-功能测试用例.xmind`。
- 若文件已存在则覆盖，避免产生 `(1)` 副本。
- stdout 输出单个 JSON 摘要，便于 AI 解析：

```json
{
  "ok": true,
  "file": "/abs/path/testcases/v1.2.0-订单管理-功能测试用例.xmind",
  "type": "functional",
  "title": "v1.2.0 订单管理",
  "modules": [
    {"index": 1, "module": "订单列表", "placeholder": "[M:待填]", "cases": 12},
    {"index": 2, "module": "订单详情", "placeholder": "[M:待填]", "cases": 8}
  ],
  "case_count": 20,
  "step_count": 76,
  "expected_count": 64,
  "warnings": []
}
```

- 校验失败时退出码非 0，stdout 输出 `{"ok": false, "errors": ["..."]}`，不生成文件；AI 修正 JSON 后重跑。

## 4. 功能用例交付说明里必须包含

1. 生成文件路径与用例数量。
2. `[M:待填]` 模块替换清单（按 `modules[].index` → `module` 名称）。
3. 正向/逆向/边界三类覆盖情况，以及不适用类别的原因。
4. 假设、文档冲突、代码与需求差异、据代码推断的接口/字段（待确认）。
5. 因输入缺失而未覆盖或推断的部分。
