# 命令行：查看方言支持情况

BigQuery 后端自带一个 CLI，用于在不写代码的情况下查看"这个方言答什么、与共有词汇差在哪"，
以及在连上之后读取项目真实的目录结构。

```bash
python -m rhosocial.activerecord.backend.impl.bigquery --help
```

子命令：`info`、`query`、`status`、五个 `named-*` 命令（`named-expression`、
`named-procedure`、`named-procedure-graph`、`named-migration`、
`named-connection`）、`partition` 命令组（八个分区生命周期意图，先出计划再动手），
以及十五个**顶层**内省族：`tables`、`views`、`routines`、`columns`、`datasets`、
`database`、`partitions`、`unused-indexes`、`table-stats`、`runtime`、`index-stats`、
`dependencies`、`column-profiles`、`value-samples`、`join-coverage`。其中 `info`
是唯一不连接任何服务的命令；`query`、`status` 与四个会执行语句的 `named-*` 命令使用真实项目，
`named-connection` 则只管理配置，`partition --dry-run` 仅凭方言渲染计划，其余名称都是定义在包内
`cli/introspect.py` 里的内省问题。没有包裹一层的 `introspect` 命令：各族直接拼写。

## `info`：不需要数据库

`info` 只构造方言类，不连接任何服务器：

```bash
python -m rhosocial.activerecord.backend.impl.bigquery info
python -m rhosocial.activerecord.backend.impl.bigquery info -v
python -m rhosocial.activerecord.backend.impl.bigquery info -vv
python -m rhosocial.activerecord.backend.impl.bigquery info -o json
```

这是判断"框架认为这个引擎能做什么"的入口。它回答的是**能力面**，不是"项目此刻有什么"。
它打印的版本号（`3.0.0`）是本后端配置的功能级别；BigQuery 不通过 SQL 报告服务器发行版，
JSON 里的 `database.version_source` 就是这么写的。

### 读输出

末尾会多出一节：

```text
Capability Groups (support degree):
  73 groups (42 generic, 31 specific); 788 members: 487 reuse, 170 override, 131 proprietary; 301 answers differ from the shared vocabulary

  Shared vocabulary (generic layer)
    cte                                   2 members  (2 reuse)  yes=1 no=0
    ddl_column                           68 members  (68 reuse)  yes=0 no=0
    ...
  This backend's own vocabulary (specific layer)
    data_type                            51 members  (51 proprietary)  yes=28 no=0
    constraint                           50 members  (22 override, 28 proprietary)  yes=19 no=29
    introspection                        38 members  (25 override, 13 proprietary)  yes=11 no=3
    ...
```

四个数字是**来由**，不是开关值：

| 词 | 含义 |
|---|---|
| `reuse` | 通用层的实现在生效 |
| `override` | 本后端替换了通用层的 |
| `proprietary` | 通用层从未声明的词汇，本引擎自有 |
| `absent` | 无人声明 |

31 个具体层分组是能力**域**，不是模块。域命名整理之前，具体层有 19 个分组，其中两个是
大杂烩（`bigquery:capabilities`，来自十几个域的 59 个成员；`bigquery:types`，46 个）。
那次整理把它们按域拆成每域一个模块，又把四个 `ALTER TABLE` 探针移出组合骨架，剩下 31 个
分组，没有空组，也不再有任何 `capabilities` / `types` / `mixins` / `dialect` 分组。最大的
三个是 `data_type`（51）、`constraint`（50）与 `introspection`（38）。

开关另有一行统计：`yes=… no=…`。若出现 `unresolved=…`，表示那个探针抛了异常——通常是
服务器版本或编译期扩展不足，**不是**"拒绝"。本后端每个分组都报 `unresolved=0`：它的开关是
从方言读出的声明，这里的探针不问服务器，因此没有"答不出来"的可能。

`-v` 会在末尾展开"差异清单"：哪些 `generic:` 组被本后端改写了哪些成员，以及哪些
`bigquery:` 组整体属于自有词汇。本后端的所有通用层成员都是 `reuse`，所以这份清单恰好就是
那 31 个 `bigquery:` 组及其 301 个成员——具体层与差异是同一个集合。

### `-vv`：诊断视图

`-vv` 会为每个成员追加一行，给出**答案、来由、以及生效声明的类**：

```text
    advanced_grouping                     1 members  (1 proprietary)  yes=1 no=0
        supports_advanced_grouping               True         proprietary <- BigQueryAdvancedGroupingMixin
    cte                                   5 members  (4 override, 1 proprietary)  yes=3 no=1
        format_with_statement                    -            override   <- BigQueryCTEMixin
        supports_basic_cte                       True         override   <- BigQueryCTEMixin
        supports_cte                             True         proprietary <- BigQueryCTEMixin
        supports_materialized_cte                False        override   <- BigQueryCTEMixin
        supports_recursive_cte                   True         override   <- BigQueryCTEMixin
```

`<-` 右边那一列最值得看：

- 提供者是某个**域 mixin** → 正常，答案属于它所在的域。命名整理之后，本后端的每一个 `<-`
  都指向 mixin（`BigQueryCTEMixin`、`BigQueryAdvancedGroupingMixin`、
  `BigQueryConstraintMixin` 等），没有一条写在 `BigQueryDialect` 自身。
- 提供者是**方言类自身** → 答案写在了组合骨架上，而那里不是能力域；这通常意味着某个组会从
  解析面上消失。
- 开关显示 `unresolved(…)` → 依赖服务器状态，不可当作拒绝。

注意 `supports_basic_cte` 与 `supports_cte` 都由同一个 mixin 声明，但前者是 `override`、
后者是 `proprietary`：来由说的是词汇，不是哪一行由哪个类写出。共有词汇里只有
`supports_basic_cte`，`supports_cte` 是本后端对相关问题自己的拼写。

### `-o json`

JSON 里同一个结构位于 `capability_surface` 键下，含 `target`、`dialect_class`
（`BigQueryDialect`）、`groups` 与 `differences`（两者都是以组名为键的映射）、
`generic_groups`、`specific_groups` 与 `totals`。成员的逐项细节**默认不携带**——它按成员
重复一个全限定类名，会占掉绝大部分体积；只有 `-vv` 时才带上。在本后端实测，
`info -o json` 为 52,253 字节（51 KB），`info -o json -vv` 为 370,569 字节（362 KB），
约七倍。这个差距正是默认只给摘要的原因。

## `rich` 是可选依赖

装了就渲染成带样式的协议矩阵与能力面报告；没装则同一命令输出 JSON。两者都是正常结果，
不是降级错误：

```bash
pip install rich          # 想要表格
```

程序化调用时不要依赖输出格式，用 `-o json` 明确请求。

本后端有一条教训值得记在这里。rich 路径曾经构造
`Console(..., ascii_only=...)`，而 rich 从不接受这个参数，于是只要装了 rich，`info` 就会抛
`TypeError`。当时没人发现，因为测试环境里没有 rich，总是走 JSON 分支。这处调用已经去掉，
CI 的 `Rich rendering smoke` 步骤会安装 rich 并运行表格测试，因此渲染路径现在每次推送都会
被执行。`--rich-ascii` 用于把内省命令的表格边框换成 ASCII；`info` 接受这个参数但不画表，
所以对它没有影响。

## 连上之后：要使用连接的子命令

`info` 说的是**方言类**的答案，JSON 在 `capability_surface.dialect_class` 里点名它。下面这些
命令都要向一个真实项目提问，因此服务器（或模拟器）需要连接。

`query` 从位置参数、`-f/--file` 或 stdin 取得 SQL。BigQuery 把多语句脚本当作一个作业执行，
因此 SQL 原样传入。`named-expression`、`named-procedure`、`named-procedure-graph` 与
`named-migration` 接受 Python 限定名，并委托给其它后端共用的同一套实现。
`named-connection` 列出、展示或解析命名连接，自身不需要连接。

`status` 报告 BigQuery 真正能回答的那几类信息，而不是把它当作传统服务器。它的五种类型是
`all`（默认）、`config`、`performance`、`storage` 与 `databases`。`config` 是客户端侧的
连接配置——BigQuery 不暴露服务器变量，所以每一项的描述都明确写出这一点，而不是编造一个
`SHOW VARIABLES` 等价物。`performance` 聚合项目最近 24 小时的
`INFORMATION_SCHEMA.JOBS_BY_PROJECT`（作业数、处理字节数与槽位毫秒数）；`storage` 汇总
`INFORMATION_SCHEMA.TABLE_STORAGE` 的总逻辑字节与活跃逻辑字节，未配置 `--location` 时返回
空结果并在 `extra` 中写出原因，因为本后端只能寻址文档规定的区域限定视图，无法从项目 ID 推断
区域。`databases` 把项目的 dataset 映射为通用的数据库形状；用户不列出，因为 BigQuery 的用户
是 IAM 身份，不是目录对象。

两条聚合语句按厂商文档审阅，并沿用其它区域视图相同的 `region-...` 限定符；它们没有在真实
项目上执行过，首次运行时请核对列名。

连接设置来自命令行参数或环境变量：`--project`（`BIGQUERY_PROJECT` 或
`GOOGLE_CLOUD_PROJECT`）、`--dataset`（`BIGQUERY_DATASET`）、`--location`
（`BIGQUERY_LOCATION`）、`--credentials-path`（`BIGQUERY_CREDENTIALS_PATH` 或
`GOOGLE_APPLICATION_CREDENTIALS`）、`--credentials-json`（`BIGQUERY_CREDENTIALS_JSON`）、
`--api-endpoint`（`BIGQUERY_API_ENDPOINT`，模拟器用 `http://localhost:9050`）。
`--use-async` 与 `--async` 让同一批命令走异步后端。`--named-connection` 指定来自
Python 模块的命名连接，`--conn-param KEY=VALUE` 覆盖它的字段；命名连接优先于显式参数。
输出格式为 `-o table`（默认）、`json`、`csv` 或 `tsv`，`--rich-ascii` 控制边框。

与 `info` 不同，这些命令都不编造答案。只给了端点、没给凭据的运行会停在连接阶段——对着本地
模拟器端点实测：

```text
Connection error: Failed to connect to BigQuery: Your default credentials were
not found. …
```

### 目录

```bash
python -m rhosocial.activerecord.backend.impl.bigquery database --project my-project -o json
python -m rhosocial.activerecord.backend.impl.bigquery datasets --project my-project -o json
python -m rhosocial.activerecord.backend.impl.bigquery tables \
  --project my-project --dataset my_dataset -o json
python -m rhosocial.activerecord.backend.impl.bigquery columns orders \
  --project my-project --dataset my_dataset -o json
python -m rhosocial.activerecord.backend.impl.bigquery routines \
  --project my-project --dataset my_dataset -o json
python -m rhosocial.activerecord.backend.impl.bigquery partitions orders \
  --project my-project --dataset my_dataset -o json
```

这一步读的是 `INFORMATION_SCHEMA`：真实存在哪些 dataset、表、视图、列与例程，以及一张表的
分区方案与分区。`database` 是项目级问题（`@@project_id`）；`--dataset` 是其余问题的作用域，
因为 dataset 就是 BigQuery 的 schema 级别。它与能力面是两个不同的问题——能力面说
"我能渲染什么语句"，内省说"项目里实际有什么"。

有三个族读的是行而不是目录，它们会扫描表、因此计费：`column-profiles`、`value-samples` 与
`join-coverage`。另有五个——`unused-indexes`、`table-stats`、`runtime`、`index-stats`、
`dependencies`——存在是为了被拒绝：能力门在 stderr 写出原因并以 2 退出，而不是打印一张空
表，因为"项目没有这类计数"与"这个引擎报不了"是两个不同的答案。

### `introspect_and_adapt()` 与提问顺序

一般契约是：先连接、再适配、然后提问。后端的 `introspect_and_adapt()` 会把连上的服务器
版本写回方言，此后 `supports_*()` 的回答才描述**那台服务器**，而不是类上的默认值。

本后端是这条规则的例外。它的 `BigQueryBackend.introspect_and_adapt()` 只做信息性检查：
确认客户端能看到所配置的 dataset（或至少列出一个 dataset），失败只记日志而不抛出，并且
不改动方言——BigQuery 的 GoogleSQL 表面不随服务器发行版变化。CLI 甚至不调用它，而是连接
之后直接问能力门。由此有三点：

- `info` 不是离线时的保守猜测。它的答案与连上之后的进程拿到的是同一份，因为没有版本可
  协商。
- "先连接、再适配、然后提问"在本后端退化为"先连接、然后提问"——连接是为了**内省**问题，
  不是为了解锁与版本相关的开关。离线显示 `unresolved(…)` 的开关不会因为连上而变得明确；
  何况这里本来就没有 unresolved。
- 打印的 `3.0.0` 是后端记录的功能级别，不是服务器版本。`BigQueryDialect` 接受 `version`
  元组，但本后端没有探针以它为门槛。

## 与代码里调用同一份实现

CLI 与程序用的是同一套内核：

```python
from rhosocial.activerecord.backend.dialect import describe_dialect
from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect

surface = describe_dialect(BigQueryDialect())                               # 摘要
detailed = describe_dialect(BigQueryDialect(), include_member_detail=True)  # 诊断视图
```

`describe_dialect` 只需要方言类，不需要连接——这与 `info` 离线可用的原因是同一个。不传
`target` 时，组前缀 `bigquery:` 由方言类所在模块推导。

## 相关文档

- **[能力边界](introduction/capability_boundaries.md)** —— 本方言支持什么、拒绝什么而不是
  假装支持
- **[数据库内省](introspection/README.md)** —— 各内省族背后的那些问题
- **[CLI 用法](cli/README.md)** —— 连接参数与其余子命令
- **[通用层与具体层](https://github.com/Rhosocial/python-activerecord/blob/main/docs/zh_CN/backend/capability-surface.md)** —— 能力组、来由状态与组合策略
