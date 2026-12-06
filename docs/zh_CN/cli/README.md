# 命令行界面

后端提供命令行模块：

```bash
python -m rhosocial.activerecord.backend.impl.bigquery
```

其 `info` 子命令报告方言的能力面，`query` 执行 SQL，`status` 报告项目的客户端配置、
近期作业聚合、逻辑存储与 dataset，五个 `named-*` 命令以 Python 限定名执行表达式、过程、
过程图与迁移，`partition` 命令组规划并应用八个分区生命周期意图，十五个内省族从
`INFORMATION_SCHEMA` 回答元数据问题（三个数据族则来自按量计费的扫描）。内省族是**顶层子命令**——
写成 `tables`，而不是 `introspect tables`——因为现有使用者就是直接这么写的。

## 连接参数

| 参数 | 环境变量 | 说明 |
| :--- | :--- | :--- |
| `--project` | `BIGQUERY_PROJECT`，或 `GOOGLE_CLOUD_PROJECT` | 要读取的项目。 |
| `--dataset` | `BIGQUERY_DATASET` | 默认 dataset。dataset 就是 BigQuery 的 schema 级别，也就是 schema 参数默认取的值。 |
| `--location` | `BIGQUERY_LOCATION` | `INFORMATION_SCHEMA` 视图的区域限定。 |
| `--credentials-path` | `BIGQUERY_CREDENTIALS_PATH`，或 `GOOGLE_APPLICATION_CREDENTIALS` | 服务账号密钥文件路径。 |
| `--credentials-json` | `BIGQUERY_CREDENTIALS_JSON` | 内联的密钥 JSON。给出 `--credentials-path` 时忽略。 |
| `--api-endpoint` | `BIGQUERY_API_ENDPOINT` | 端点覆盖，例如模拟器的 `http://localhost:9050`。 |
| `--async`、`--use-async` | — | 通过异步后端执行。两种拼写设置同一个开关；`--use-async` 是历史拼写。 |
| `--named-connection` | — | 命名连接（Python 限定名），例如 `myapp.connections.prod`。优先于显式连接参数。 |
| `--conn-param` | — | 针对 `--named-connection` 的 `KEY=VALUE` 覆盖，可重复。 |

除 `named-connection`（它管理连接而不是打开连接）外，所有需要连接的子命令都接受
`--named-connection` 与 `--conn-param`。命名连接优先于 `--project` / `--dataset` /
凭据参数：要改它的字段请用 `--conn-param`，这样每个值只有一个来源。

## 示例

```bash
# 项目与 dataset
python -m rhosocial.activerecord.backend.impl.bigquery database \
  --project my-project
python -m rhosocial.activerecord.backend.impl.bigquery datasets \
  --project my-project

# 项目状态报告（all 为全部类型；脚本里用 -o json）
python -m rhosocial.activerecord.backend.impl.bigquery status all \
  --project my-project --location us
python -m rhosocial.activerecord.backend.impl.bigquery status performance \
  --project my-project --location us -o json

# 某个 dataset 的表与分区
python -m rhosocial.activerecord.backend.impl.bigquery tables \
  --project my-project --dataset my_dataset
python -m rhosocial.activerecord.backend.impl.bigquery partitions orders \
  --project my-project --dataset my_dataset

# 某列的取值（计费扫描）
python -m rhosocial.activerecord.backend.impl.bigquery value-samples orders \
  --column status --project my-project --dataset my_dataset

# SQL：来自参数、文件或 stdin（脚本就是一个作业）
python -m rhosocial.activerecord.backend.impl.bigquery query \
  --project my-project --dataset my_dataset \
  "CREATE TEMP TABLE t AS SELECT 1 AS x; SELECT x FROM t"
python -m rhosocial.activerecord.backend.impl.bigquery query \
  --named-connection myapp.connections.prod -f query.sql

# 命名表达式、过程与迁移
python -m rhosocial.activerecord.backend.impl.bigquery named-expression \
  myapp.queries.high_value_orders --project my-project --dataset my_dataset
python -m rhosocial.activerecord.backend.impl.bigquery named-procedure \
  myapp.procedures.monthly_report --project my-project --dataset my_dataset \
  --param month=2026-03
python -m rhosocial.activerecord.backend.impl.bigquery named-migration \
  myapp.migrations.v1.CreateOrders --project my-project --dataset my_dataset

# 管理命名连接
python -m rhosocial.activerecord.backend.impl.bigquery named-connection \
  --list myapp.connections

# 规划分区表（只渲染，不连接）
python -m rhosocial.activerecord.backend.impl.bigquery partition build \
  --strategy RANGE --table events --definition "DATE(ts)" \
  --cluster-key tenant --dry-run --project my-project
```

## `query`

`query` 依次从位置参数、`-f/--file` 或 stdin 取得 SQL（按此顺序），并用与其它命令相同的
`-o` 格式输出结果。BigQuery 把多语句脚本当作一个作业执行，因此脚本原样传入；这里没有
"只允许单条语句"的限制。连接或查询错误经输出 provider 报告并以 1 退出。

## `status`

`status` 接受五种类型：`all`（默认）、`config`、`performance`、`storage` 或
`databases`。`all` 输出嵌套的完整报告，其余四种各输出一份扁平清单。`-o table` 通过 rich
渲染完整报告，`-o json` 是机器可读格式；`all` 在 `csv`/`tsv` 时回退为 JSON，因为嵌套文档
不是一张表。

| 类型 | 读取 | 说明 |
| :--- | :--- | :--- |
| `config` | 客户端配置 | 项目、dataset、location 与 API 端点。BigQuery 不暴露服务器变量，因此每一项都说明它是客户端设置。 |
| `performance` | `region-REGION.INFORMATION_SCHEMA.JOBS_BY_PROJECT` | 最近 24 小时的作业数、处理字节数与槽位毫秒数。未给 `--location` 时读取 `region-us`，并在 `extra` 中记录这是默认值。 |
| `storage` | `region-REGION.INFORMATION_SCHEMA.TABLE_STORAGE` | 总逻辑字节与活跃逻辑字节。未配置 `--location` 或视图无法读取时返回空的 `StorageInfo`，原因写在 `extra`。 |
| `databases` | `INFORMATION_SCHEMA.SCHEMATA` | 把项目的 dataset 映射为通用数据库形状；owner、location 与时间戳保留在 `extra`。 |
| `all` | 以上全部 | 五个答案组合成一份嵌套文档。 |

不列出用户：BigQuery 的用户是 IAM 身份，不是目录对象，所以用户目录为空是设计使然，
不是查询失败。两条聚合语句按厂商文档审阅，未在真实项目上执行过；首次运行时请核对列名。

## `named-*` 命令

`named-expression`、`named-procedure`、`named-procedure-graph` 与
`named-migration` 接受 Python 限定名，并委托给其它后端共用的同一套实现；
`--list` 与 `--describe` 无需连接，`--dry-run` 只预览 SQL 而不执行。
`named-expression` 还接受 `--dialect-version`，用于按后端配置之外的功能级别
（例如 `3.0.0`）探测能力标签。

`named-connection` 列出、展示或解析命名连接：`--list <module>`、
`--show <qualified-name>`、`--describe <qualified-name>`。它自身不需要连接。

## `partition`

`partition` 规划八个分区生命周期意图中的一个，并在动手之前先打印计划。每个意图都接受
`--strategy WORD`（必填）、`--table NAME` 与 `--dry-run`；六个破坏性意图（`drop`、
`split`、`merge`、`retention`、`table_alter`、`table_drop`）还接受 `--yes`，
非交互运行缺少它即拒绝执行。动词表、参数、报告词汇与 JSON 载荷属于核心命令组，见核心库的
[命令行 partition 组参考](https://github.com/Rhosocial/python-activerecord/blob/main/docs/zh_CN/cli/partition.md)；
本页只讲 BigQuery 给出的答案。

BigQuery 只在建表时声明一次分区，且其分区能力是声明的、不受版本门禁，因此本命令组在此
以 `capability=native` 作答。

```bash
# 渲染表级 PARTITION BY / CLUSTER BY 子句，不写库
python -m rhosocial.activerecord.backend.impl.bigquery partition build \
  --strategy RANGE --table events \
  --definition "DATE(ts)" --cluster-key tenant --dry-run

# 删除整张表——移除分区声明的唯一途径
python -m rhosocial.activerecord.backend.impl.bigquery partition table_drop \
  --strategy RANGE --table events --yes
```

#### BigQuery 逐动词给出的答案

| 动词 | BigQuery 的答案 |
|------|-----------------|
| `build` | 建表时的表级 `PARTITION BY` / `CLUSTER BY` 子句 |
| `table_drop` | `DROP TABLE`——删表是移除分区声明的唯一途径 |
| `add` | 拒绝：BigQuery 没有 `ADD PARTITION` 语句，分区只有在行落入其中时才存在。拒绝信息给出的备选是 DML——插入那些行，分区即隐式创建 |
| `drop` | 拒绝：BigQuery 没有 `DROP PARTITION` 语句。备选是 DML——删除该分区持有的行 |
| `retention` | 拒绝：BigQuery 没有分区级保留 DDL。备选是分区过期表选项——在表上设置 `partition_expiration_days` |
| `table_alter` | 拒绝：不能就地更改表的分区。备选是重建——用新的分区重建表 |
| `split` | 拒绝：BigQuery 没有 `SPLIT PARTITION` 语句。备选是把源行按区间写入不同的表 |
| `merge` | 拒绝：BigQuery 没有 `MERGE PARTITIONS` 语句。备选是用 `CREATE OR REPLACE TABLE` 把行重写进一个分区 |

#### BigQuery 特有的词

- `--definition` 携带分区表达式（`DATE(ts)`、`RANGE_BUCKET(...)`），`--cluster-key`
  携带聚簇列：在 BigQuery 上它们是该子句的两个独立参数，因此别的引擎都会读的分区键列
  表 `--key` 在这里**刻意不读**，子句由定义构造，而不是由 `--strategy` 词构造。
- 只给聚簇列而不给分区表达式的 build 也是有效答案；此时报告会说明分区这一属性未被认可。
- 引擎可以用 `table_name$partition_id` 装饰器寻址一个分区，但它不是本命令组的动词：
  本命令组只在表层作答。
- `--dry-run` 只渲染、不写入，因此也不连接：计划仅凭方言读出。实际运行开一次连接，
  退出时关闭。这里不调用 `introspect_and_adapt()`，因为该后端不从服务器适配任何方言事实。

## 类型与输出

提供十五个内省类型：`tables`、`views`、`routines`、`columns`、`datasets`、`database`、
`partitions`、`column-profiles`、`value-samples`、`join-coverage`、`unused-indexes`、
`table-stats`、`runtime`、`index-stats`、`dependencies`。该列表来自同一张映射，每个类型都受其能力
开关约束，因此不会出现“CLI 提供但探针忘了”的族。不支持的类型以退出码 2 并在 stderr 给出原因。
不提供 `ddl`，因为没有抽取语句。

每种类型都接受 `-o table`（默认）、`json`、`csv` 或 `tsv`；`--rich-ascii` 把表格边框切换为 ASCII。
没有 `--limit`：取值采样使用内省自身的默认值 100。

`info` 的能力报告、来由状态与 `-vv` 细节见 [查看方言支持情况](../cli.md)。

完整的类型表、NAME 规则与计费扫描警告见
[数据库内省](../introspection/README.md#命令行内省)。
