# 变更说明（三程序整合 → shipment_pipeline）

> 本说明分模块列出：新增文件、修改点、保留点、行为变化点、未实现项。
> 业务规则（提示词第四、六、七部分）未改动；架构按提示词第五、八、九、十部分实现。

## 一、新增文件（按层）

| 层 | 文件 | 说明 |
|---|---|---|
| 入口 | `app.py` | QApplication + QLockFile 单实例锁 + MainWindow |
| config | `config/defaults.py` | 统一 config（schema_v3 四段 + 28 items + 运算白名单） |
| | `config/schema.py` | AppConfig 不可变快照 + 校验 + config_hash |
| | `config/migration.py` | 旧三份 config + gui_state → 统一 config |
| core | `models.py` `timeutil.py` `hashing.py` `atomic_io.py` `manifest.py` | 基础：数据类/时间(方案A)/SHA256/原子落盘/manifest 链 |
| core/merge | `rules.py` `file_parser.py` `header_classifier.py` `scanner.py` `merger.py` | 合并：规则/解析/表头族/扫描gate/核心 |
| core/stack | `engine.py` `validator.py` `writer.py` | 堆叠：9运算/校验/11列输出+分块 |
| core/pack | `zipper.py` | ZIP 打包+校验 |
| core/upload | `serin_client.py` `diagnose.py` `success_checker.py` | 上传：进程+解析/诊断/_success 二次确认 |
| core/pipeline | `assertions.py` `orchestrator.py` `recovery.py` | 断言/状态机/幂等续跑 |
| db | `schema.sql` `database.py` `repositories.py` `backup.py` | 五原表+五新表/迁移/读写/共享盘备份 |
| services | `run_service.py` `logging.py` | 四阶段串联/run.jsonl+run.log |
| gui | `main_window.py` `workers.py` | 主窗口+流水线页 / PipelineWorker |

## 二、修改点（相对原代码的修复/增强）

1. **扫描完整性 gate**（缺陷#1、#2）：目录缺失/遍历失败/stat 失败 → 整批失败，不再吞成 0。
2. **表头族/文件名/SN 校验**：逻辑保持不变，抽取为纯函数可单测。
3. **异常行口径**（缺陷#7）：判定不变（第 2~11 列全 0），文案统一。
4. **simple_mode**（缺陷#6）：输出固定 3 列表头（SN/箱码/源文件）。
5. **堆叠 usecols+分块**（缺陷#4）：只读必需列（28 列）+ chunksize 分块流式写；删除 latin1 兜底（缺陷#3）。
6. **堆叠逐字节复刻原工具**：Measurement 用 numpy round（half-even）+ LF 换行，实现 SHA256 完全一致。
7. **上传成功判定强化**（缺陷#7、#8）：ERROR 正则收紧；新增 `_success` 二次确认 + 上传台账（U-01~U-05）。
8. **上传超时/重试/幂等**：超时（默认 1800s）、重试（默认 2 次退避 10s/30s）、`_success` 幂等跳过。
9. **数据库迁移**（缺陷#10）：增量 ALTER 优先；约束差异重建前先备份 + 确认 + 行数校验，禁止无提示 DROP。
10. **批次占位→committed**（缺陷#4）：先写占位(writing) → 写文件 → 写明细 → committed；失败回滚。
11. **编码回退 bug**：原合并 `_read_rows` 的 UnicodeDecodeError 未 continue（会中断而非尝试 gbk），已修复。
12. **时区 bug**：合并扫描 `datetime.fromtimestamp(...).astimezone()` 用系统本地时区而非 Asia/Shanghai，跨时区环境会漏文件；已改为显式 `tz=SHANGHAI`。
13. **右闭边界 bug**：方案 A 的 `end` 秒精度（微秒=0），文件 mtime 含微秒，导致「当前这一秒」的文件被排除；已改为右开（`mtime < end + 1秒`）。

## 三、保留点（业务规则，未改动）

- 文件名解析（日期优先级 / 版本六级正则 / 箱码=文件名 / 序号规则）
- SN 校验双口径（合并 9 段 CYV…H3K / 堆叠 CYV+长度48）
- 表头兼容判定（列数相同即兼容 / 前缀）
- 11 列输出契约、BatchID=`Config#YYYYMMDD`、UniqueID=`SN_FAI`
- 28 个堆叠项、9 种运算、spec 边界（13.0/15.0 含等于，NaN→失败）
- v18 业务版本约定（filename_version=18 / internal_version=0）
- 异常行仍计入汇总且单独记录；超宽行分类开启时截断并记 skipped
- 共享盘两阶段备份（关键阶段优先）、撤销/导出/保留期清理（只删四明细表）
- 硬编码撤销密码 `zdc123`（保持原状，防误操作）

## 四、行为变化点（业务确认后的收敛）

1. **自动模式时间范围=方案 A**：start=floor(上次 upload_end_time→分钟) 左闭、end=now(秒) 右闭；第一次合并弹窗手选；相邻批次重叠「上次结束那一分钟」（防缺失优先，接受边界重复）。
2. **自动模式 classify_by_header 强制 0**（手动模式仍按 config=1）。
3. **自动模式查重/SN格式校验关闭**（沿用 config 默认：check_duplicates=0 / ignore_sn_format=1 / read_box_and_version=0）。
4. **普通模式入口 GUI 完全隐藏**（代码与 config 项保留）。
5. **Vendor/Target/Station 只读**（值来自 config，不手输）。
6. **上传不做「列名/编码」级内容预检**（打包阶段 P-01~P-04 + manifest 链仍保留；serin/服务器负责）。

## 五、未实现项（后续轮次）

- GUI 六个页面（合并/堆叠/上传/数据库/设置）的完整控件（当前为占位）。
- 第一次合并的「手选起止时间」弹窗交互。
- 诊断失败「继续/中止」弹窗、上传前确认弹窗（自动模式已内置 retry/幂等）。
- 真实 serin.exe 上传、真实共享盘、真实 1.06GB 历史库迁移（需真实环境）。
- PyInstaller 打包产物（已提供 spec，未产出 exe）。

## 六、已知限制

- 合并阶段去重键加载为全量（`load_existing_sns` 全表读入 set），1.06GB 库下内存峰值需实测；
  提示词允许「分页/哈希等实现，结果等价」，后续可优化为分页加载。
