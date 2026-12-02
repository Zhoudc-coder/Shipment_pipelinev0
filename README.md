# 出货数据一体化处理工具（三程序整合）

把三个独立程序整合为一个 PySide6 桌面程序：
- **出货数据合并**（SyntheticToolsv2.00-S）
- **数据堆叠**（FAI112_data_upload / stack_tool）
- **数据上传**（SerinUploaderV2）

- **自动模式（默认）**：一键完成 `合并 → 堆叠 → 打包 → 上传`。
- **手动模式**：分步执行，保留设置、数据库查询/撤销/导出、共享盘备份、网络诊断。
- **最高优先级**：数据连续性与数据完整性（失败即停、原子落盘、行数守恒、manifest 链、不吞异常）。

## 环境

- Windows 10/11（主）/ macOS（可运行）
- Python 3.11+
- 依赖：PySide6、pandas、openpyxl、xlsxwriter（不引入需联网的第三方依赖）

```bash
pip install -r requirements.txt
```

## 运行

```bash
python app.py
```

首次启动会在程序目录生成 `config.json`（默认值），并自动迁移旧的三个 config 与 gui_state（原文件保留为 `.bak`）。

### 自动模式

1. 配置好 `config.json`（source_dir / source_subdirs / serin_executable / groups 等）。
2. 启动 → 「流水线」页 → 「▶ 一键运行」。
3. 程序自动：确定时间范围（上次 `upload_end_time` 向下取整到分钟 → 当前时刻）→ 合并 → 堆叠 → 打包 → 上传。
4. **第一次合并**：无历史时会提示手动选择「上传日期开始/结束时间」。

### 手动模式

切换「手动模式」后分阶段执行（合并/堆叠/打包/上传各自可独立触发）。

## 配置（config.json 四段）

| 段 | 关键项 |
|---|---|
| app | work_root、single_instance |
| merge | source_dir、source_subdirs、retention_days、ignore_*、check_duplicates、classify_by_header、backup_dir |
| stack | vendor/target/station、decimal_places、sn_column、time_column、sn_validation、items（28 项） |
| upload | serin_executable、server_url、success_dir_name、diagnose_required、groups、retry_count |
| pipeline | default_mode、data_csv_name、data_zip_name、stage_timeout_seconds、keep_runs_days |

> 配置读取统一走 `config.schema`；运行时使用不可变快照，`config_hash` 写入 manifest 保证可复现。

## 目录结构

```
shipment_pipeline/
├─ app.py                 # 入口（单实例锁）
├─ config/                # 统一配置（defaults/schema/migration）
├─ core/                  # 纯逻辑层（不依赖 Qt）
│  ├─ merge/ stack/ pack/ upload/ pipeline/
├─ db/                    # schema.sql + 迁移 + 读写 + 共享盘备份
├─ services/              # run_service（四阶段串联）+ logging
├─ gui/                   # main_window + workers
└─ tests/                 # 88 个单元/集成测试
```

## 测试

```bash
python -m unittest discover -s tests -v     # 或 pytest tests -v
python verify_real_stack.py <汇总csv> <输出csv>   # 真实样例堆叠对账（可选）
```

测试报告见 `TEST_REPORT.md`（区分「已验证 / 未验证」）。

## 打包（Windows）

```bash
pyinstaller shipment_pipeline.spec     # onedir，config.json 与 exe 同目录
```

## 关键行为（业务规则，勿改）

- 自动模式时间范围：`start = floor(上次 upload_end_time → 分钟)` 左闭，`end = 当前时刻（秒）` 右闭。
- 自动模式 `classify_by_header` 强制 0；查重/SN 格式校验关闭。
- 堆叠输出 11 列固定、`BatchID = Config#YYYYMMDD`、`UniqueID = SN_FAI`、`%.3f`、UTF-8 BOM、LF。
- 上传成功 = CLI 判定 + 数量一致 + `_success` 递归命中（文件名+SHA256/字节）；否则 UNCONFIRMED，禁止显示成功。
- 详见 `CHANGELOG.md` 与提示词第四、六、七部分。

## 已知限制

- 合并去重键当前全量加载（1.06GB 历史库内存峰值待实测，后续可改分页，结果等价）。
- GUI 六页面（合并/堆叠/上传/数据库/设置）完整控件待完善（当前为占位）。
- 真实 serin.exe / 共享盘 / 真实历史库迁移需在真实环境验证。
