# 事务与 DML

## 会话级事务

BigQuery 的事务依附于会话。后端的事务管理器用 `BEGIN TRANSACTION` 开启，成功时提交，出错时回滚：

```python
with backend.transaction():
    # 语句在 BigQuery 会话内执行
    ...
```

异步后端有对应的异步管理器。`isolation_level` 为了 API 兼容而接受，但不会映射到任何 BigQuery
子句。保存点由管理器用计数器维护，而不是服务器端的保存点语句。

> **模拟器注意**：若某个 endpoint 拒绝 `ROLLBACK`（模拟器可能如此），会记录一条警告；**原始**
> 异常仍会照常抛出，因此回滚失败不会掩盖导致错误的根因。

## 没有 `RETURNING`

BigQuery 的 `INSERT` / `UPDATE` / `DELETE` 没有 `RETURNING` 子句，渲染出的 DML 不返回行。要取回
受影响的行，可以用相同谓词另发一条 `SELECT`，或把操作写成 `MERGE`。这是服务限制，不是可开关的设置。

方言的 `suggest_dml_returning` 按操作分别作答：

| 操作 | 回答 |
|---|---|
| `INSERT` | 单列、整型、数据库生成的主键 → `LAST_INSERT_ID`；调用方已给主键 → 写后按主键 `FOLLOW_UP`；有自然键 → 写后按自然键 `FOLLOW_UP`；其余 → `NONE` |
| `UPDATE` | 调用方已给主键 → 写后按主键 `FOLLOW_UP`；否则 → 写后按写入谓词 `FOLLOW_UP` |
| `DELETE` | 调用方已给主键 → 写前按主键 `FOLLOW_UP`；否则 → 写前按写入谓词 `FOLLOW_UP` |

`INSERT` 和 `UPDATE` 在**写后**读取：行仍然存在，读取会用存储中的值刷新实例。`DELETE` 在**写前**
读取，因为语句提交之后该行就找不到了；`DELETE` 永远不会得到写后读取。

当主键是单列、整型、数据库生成的列时，后端自行填充它（`MAX(pk) + 1`），并把第一个值通过
`QueryResult.last_insert_id` 报告。方言的 `suggest_dml_returning` 将其描述为
`LAST_INSERT_ID`：

- 单行 `save()` → `scope=SINGLE`；
- `bulk_create` → `scope=FIRST_OF_BATCH` —— 只有第一个 id 可靠，`first + j` 只是尽力假设。

### 跟进读取的配方

`FOLLOW_UP` 从不只是口头承诺。`DMLReturningSuggestion.follow_up` 携带一个可执行的
`FollowUpReadPlan`：

| 字段 | BigQuery 的取值 |
|---|---|
| `timing` | `INSERT`/`UPDATE` 为 `AFTER_WRITE`；`DELETE` 为 `BEFORE_WRITE` |
| `key_source` | 调用方已给主键时为 `PRIMARY_KEY`；`INSERT` 声明了自然键时为 `NATURAL_KEY`；其余为 `WRITE_PREDICATE` |
| `columns` | `ANY` —— 读取需要整行 |
| `scope` | `SINGLE`；批量时按行重复同一配方 |
| `consistency` | `INSERT` 写后为 `SAME_SESSION`；`UPDATE` / `DELETE` 为 `SAME_TRANSACTION` |

`INSERT` 的跟进读取依赖会话能看到自己刚写入的行，因此不需要显式事务。`UPDATE` 的读取必须看到
写入完成后的行，`DELETE` 的预读必须在行消失之前看到它；两者都与写入共用同一个事务来获得这一保证。

`NONE` 表示表可写但没有可用于回读的键；它不携带配方，而任何非 `FOLLOW_UP` 的回答若携带配方，会在
构造建议值时被拒绝。完整决策流程见核心文档
[DML 写回](https://github.com/rhosocial/python-activerecord/blob/main/docs/zh_CN/backend/dml_returning.md)。

## 影响行数

普通 endpoint 上，DML 结果携带作业的影响行数。模拟器模式下（`api_endpoint` 已设置），模拟器不
报告该数字，于是 `update()` / `delete()` 会先用相同谓词执行 `SELECT COUNT(*)` 来补算。这个预统计
用 `options.schema_name` 通过语句本身的限定名渲染器来限定——这也是要为每个模型声明
`__schema_name__` 的又一个理由。参见
[DDL 需要自己的 dataset](../modeling/schema_namespace.md)。

## 变更语句的谓词不带 dataset

dataset 限定 DML 语句的目标表：

```python
UpdateStatement(
    d, TableExpression(d, "users", schema_name="app"), {"name": Parameter(d, "x")}
).to_sql()
# ('UPDATE `app`.`users` SET `name` = ?', ('x',))
```

由模型字段构造的谓词只带表名和列名，不带 dataset。参见
[列永不携带 dataset](../modeling/schema_namespace.md)。
