# 接口测试 Python 脚本规范（pytest + requests）

接口测试用例统一以可执行 Python 脚本产出，不再生成接口 xmind。技术栈固定为 **pytest + requests**（Python 3.9+），只使用标准库及这两个依赖。

## 1. 输出目录结构

输出到 `testcases/api/<标题>/`（`<标题>` 取版本号/需求名，清理文件名非法字符）：

```
testcases/api/v1.2.0-订单管理/
├── requirements.txt      # pytest、requests
├── config.py             # 读取环境变量：base_url、超时、账号/token
├── conftest.py           # session/fixture、marker 注册、通用断言辅助
└── test_<模块>_<资源>.py  # 按接口模块/资源拆文件
```

- 已存在同名目录时覆盖本次生成的文件，不生成 `(1)` 副本。
- 不生成 README，运行方式写在交付说明里。

## 2. 配置与安全

- 所有环境相关值从环境变量读取，禁止硬编码真实地址、token、密码、租户、真实业务 ID：

| 环境变量 | 用途 | 示例 |
|---|---|---|
| `API_BASE_URL` | 接口根地址 | `http://127.0.0.1:8000` |
| `API_TOKEN` | 默认登录 token | 运行时注入 |
| `API_TIMEOUT` | 请求超时秒数，默认 10 | `10` |
| `API_USERNAME` / `API_PASSWORD` | 需要登录接口获取 token 时使用 | 按项目约定 |
| 其他角色/租户 token | 按需扩展，如 `API_TOKEN_ADMIN` | 在 config.py 中统一定义 |

- `config.py` 读取环境变量；缺少必需项时给出清晰报错（`RuntimeError` 提示设置哪个变量），不要用默认真实凭据。
- `conftest.py` 提供 `api` fixture（封装 base_url、超时、会话）和 `auth_headers` fixture；敏感值只从环境变量读取。
- 示例 `config.py`：

```python
import os

BASE_URL = os.getenv("API_BASE_URL", "").rstrip("/")
TIMEOUT = float(os.getenv("API_TIMEOUT", "10"))
TOKEN = os.getenv("API_TOKEN", "")


def api_url(path: str) -> str:
    if not BASE_URL:
        raise RuntimeError("请先设置环境变量 API_BASE_URL")
    return f"{BASE_URL}{path}"
```

- 示例 `conftest.py`（可按项目调整，但保持 fixture 名称稳定）：

```python
import pytest
import requests

from config import TIMEOUT, TOKEN, api_url


def pytest_configure(config):
    for marker in ("positive", "negative", "boundary"):
        config.addinivalue_line("markers", f"{marker}: 用例类别")


@pytest.fixture(scope="session")
def api():
    session = requests.Session()
    yield session
    session.close()


@pytest.fixture(scope="session")
def auth_headers():
    if not TOKEN:
        raise RuntimeError("请先设置环境变量 API_TOKEN")
    return {"Authorization": f"Bearer {TOKEN}"}
```

- 请求统一显式传 `timeout=TIMEOUT`、完整 URL（`api_url("/api/...")`）。

## 3. 测试文件与三类强制命名

- 文件：`test_<模块>_<资源>.py`，如 `test_order_create.py`、`test_order_query.py`。
- 每个接口必须按覆盖硬规则提供至少三类测试函数（不适用时在交付说明写明原因，不在脚本里省略类别标记）：

| 类别 | 函数名前缀 | pytest marker | 覆盖内容 |
|---|---|---|---|
| 正向 | `test_positive_` | `@pytest.mark.positive` | 合法输入、主流程成功、主要合法业务分支 |
| 逆向 | `test_negative_` | `@pytest.mark.negative` | 必填/类型/格式错误、状态不允许、无权限、重复提交/幂等冲突、协议错误 |
| 边界 | `test_boundary_` | `@pytest.mark.boundary` | min-1/min/max/max+1、0、空、超长、极值、日期/分页边界 |

- 函数 docstring 用一句话写清对应需求点/规则（需求来源）。
- 同类校验用 `@pytest.mark.parametrize` 聚合，`ids` 用英文可读标识或“字段=值”，保证单条失败能定位。
- 每个测试函数只验证一个意图；逆向参数化每条只引入一个非法点，避免相互遮蔽。
- 前置数据用 fixture 或模块内 helper 创建，使用 `uuid`/时间戳生成唯一值；测试之间互不依赖执行顺序。
- 需要清理的数据，用 fixture `yield` 收尾或后置接口清理；清理失败不要掩盖主断言失败。

## 4. 断言规范

- 必须显式断言，禁止 `assert True`、`pass`、空 except、只 print 不 assert。
- 通用断言位置：HTTP 状态码 → 业务码/错误码 → 关键响应字段值与类型 → 副作用（读回 GET 或列表查询确认状态/数据）→ 逆向场景确认未产生脏数据。
- 断言信息带上下文，失败可定位，例如：

```python
assert resp.status_code == 200, f"发送请求 POST /api/order/create 失败: {resp.text}"
body = resp.json()
assert body.get("code") == 0, f"业务码异常: {body}"
```

- 不写死易变字段（时间、自增 ID、随机 token）；断言结构与规则，动态字段用类型/非空/范围校验。
- 需要 Schema 校验时先做必需字段检查（`assert key in data`、类型 `isinstance`），不引入额外第三方依赖。
- 错误响应不要 `resp.json()` 无保护直接取深层字段；对非 JSON 响应做容错。

## 5. 示例（通用）

```python
"""创建订单接口测试，对应需求：订单管理-创建订单。"""
import uuid

import pytest

from config import TIMEOUT, api_url

CREATE_PATH = "/api/order/create"


def _payload(**overrides):
    data = {
        "customerId": "C10001",
        "amount": 100.00,
        "remark": "",
    }
    data.update(overrides)
    return data


@pytest.mark.positive
def test_positive_create_order_minimal(api, auth_headers):
    """必填字段最小合法请求创建订单成功。"""
    resp = api.post(
        api_url(CREATE_PATH),
        json=_payload(),
        headers=auth_headers,
        timeout=TIMEOUT,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body.get("code") == 0, body
    assert isinstance(body["data"].get("orderId"), (int, str))
    assert body["data"].get("status") == "待审批"


@pytest.mark.negative
@pytest.mark.parametrize(
    "payload, expected_status",
    [
        (_payload(customerId=""), 400),
        (_payload(customerId="   "), 400),
        (_payload(amount="abc"), 400),
    ],
    ids=["empty-customerId", "blank-customerId", "amount-wrong-type"],
)
def test_negative_create_order_validation(api, auth_headers, payload, expected_status):
    """非法参数被拒绝且不生成订单。"""
    resp = api.post(
        api_url(CREATE_PATH),
        json=payload,
        headers=auth_headers,
        timeout=TIMEOUT,
    )
    assert resp.status_code == expected_status, resp.text
    body = resp.json()
    assert body.get("code") != 0, body


@pytest.mark.boundary
@pytest.mark.parametrize(
    "remark, expected_status",
    [
        ("a" * 200, 200),
        ("a" * 201, 400),
    ],
    ids=["remark-length-200", "remark-length-201"],
)
def test_boundary_create_order_remark_length(api, auth_headers, remark, expected_status):
    """备注长度边界值校验。"""
    payload = _payload(remark=remark, customerName=f"测试_{uuid.uuid4().hex[:8]}")
    resp = api.post(
        api_url(CREATE_PATH),
        json=payload,
        headers=auth_headers,
        timeout=TIMEOUT,
    )
    assert resp.status_code == expected_status, resp.text
```

## 6. 交付前校验与运行

- 交付前必须做语法检查：

```bash
cd <输出目录>
python3 -m py_compile config.py conftest.py test_*.py
```

- 环境有 pytest 时做用例收集检查（不会真正调用接口）：

```bash
pytest --collect-only -q
```

- 若没有真实 `API_BASE_URL`/token，不要强行执行接口测试；在交付说明写明“仅做语法与收集校验，未执行”。
- 运行命令：

```bash
pip install -r requirements.txt
export API_BASE_URL="http://127.0.0.1:8000"
export API_TOKEN="<运行时注入>"
pytest -m positive       # 按类别运行；也支持 -m "positive or boundary"
pytest test_order_create.py -k boundary
```

- 交付说明必须列出：文件列表、每个接口正向/逆向/边界用例数量、不适用类别及原因、所需环境变量、运行命令、据代码推断待确认项。
