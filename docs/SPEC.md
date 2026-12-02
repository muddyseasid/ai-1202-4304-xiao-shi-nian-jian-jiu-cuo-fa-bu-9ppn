# 校史年鉴纠错发布接口与数据说明

校史馆编校员查询校史年鉴条目勘误通告时，使用 `POST /api/find-correction`。可以在调用之前查看 `GET /healthz` 和 `GET /routes`。

## 查询契约

```json
{
  "at": 1796176800,
  "request": "replay-normal",
  "query": "查 北院纪",
  "facts": {
    "volume": 1988,
    "part": "north",
    "original_ok": true
  },
  "limit": 6
}
```

`request` 是同一身份下的幂等键。`at` 使用 UTC Unix 秒，省略时取当前时间。`limit` 范围为 1 至 20。已验证身份可通过 `follows` 指向自己的上一条请求，查询词「还有呢」会沿用原问题，并读取当前词典、目录与授权。相同请求键不能用于不同的输入。批量查询发送到 `POST /api/find-correction/batch`，请求体为 `{"queries":[...]}`，最多 24 条，整批使用同一个发布版号。

### 逐页续查

同一身份以 `follows` 串起同一卷次同一问题的多次查询时，每次只返回本页的归档页码清单。续查读取**当前**发布版号，而不是首问时的快照。

- 已交付的同源条目不再以旧页或同一 `key` 重复出现：响应中的 `continuation` 记录本卷已交付的 `records`（键、来源页、修订号），后续页据此去重。
- 本页的归档页码清单在 `continuation.pages`，同时保留在 `yearbook_pointer.next_archived_page`。`metrics.remaining` 给出本次之后仍可交付的数量，`continuation.exhausted` 在无剩余时为 `true`。
- 续查中途新发布、合规生效的终版页会进入本页，不因游标被跳过；中途停用（`block`）或撤回（`withdraw`）的错页即时退出倒排与排位，不再出现。
- 换用不同问题或不同卷次/册次时，通过 `follows` 也不再累计上一问题已交付的页码，从头返回本页。


| 请求字段 | JSON 类型 | 示例 |
|---|---|---|
| `volume` | 整数 | `1988` |
| `part` | 字符串 | `"north"` |
| `original_ok` | 布尔 | `true` |

查询也接受 ` 卷年=值`，可直接提供 `volume`。同一字段在两处给值时必须一致。

## 写入和发布

| 路由 | 关键字段 | 处理 |
|---|---|---|
| `POST /api/import` | `batch`, `rows` | 暂存待发布记录，返回通过数与隔离行。 |
| `POST /api/publish` | `expected`, `batch` 或 `aliases` | 对发布头做版本比较，生成新快照。 |
| `POST /api/rollback` | `expected`, `target` | 保留持续撤回标记与缩小后的授权范围。 |
| `POST /api/signals` | `event`, `target`, `kind`, `revision`, `at`, `data` | 按目标修订号写入实时事件，重试使用原事件键。 |
| `GET /api/state` | 操作员身份 | 查看版本历史和近期响应汇总。 |

发布响应的 `impact` 下用 `chains_by_volume` 展示本版业务目录。运行状态的 `traffic.yearbook_pointer` 汇总近期查询中实际出具的结果和拒绝原因。

来源行具有 `key`、`revision`、`label`、`body`、`market`、`group`、`opens`、`closes`、`audience`、`tags` 和领域专用的 `fields`。词典条目包括 `term`、`target`、`locale`、`from`、`until` 与 `priority`。增量撤单只提交 `key`、`revision` 和 `withdraw: true`。时间窗口采用左闭右开。

## 检索与响应

本服务使用 `按字段加权的 BM25F` 文本检索和 `facet` 辅助路径。每路先确定名次，再加总 `1 / (28 + rank)`。无权限和已停用记录不进入倒排集合。授权变动以当前时间和请求时间中较晚的时间核验，特征观测仍读取请求时点。每个返回结果附业务判定理由、来源和对象修订号。`metrics.considered` 等于 `eligible + withheld`，`rendered` 受结果数量上限约束。

`status=insufficient_evidence` 表示没有可返回的业务结果。常见请求错误包括 `OBJECT_REQUIRED`、`REQUEST_ID_CONFLICT`、`EDITION_ADVANCED`。写请求和读取发布状态要求配置的操作员令牌，匿名查询只能使用读者权限，不能承接其他查询的会话上下文。
