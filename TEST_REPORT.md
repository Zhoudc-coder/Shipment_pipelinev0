# 测试报告（第 3 轮：上传补全 + 断点续跑 + GUI 骨架 + 文档）

生成时间：2026-12-01
环境：Python 3.12.14；pandas 3.0.1 / numpy 2.3.5 / openpyxl 3.1.5 / xlsxwriter 3.2.9
（本机无 PySide6、无 serin.exe —— 见「未验证」）

## 结果汇总

```
python -m unittest discover -s tests -v
→ Ran 91 tests → OK（全部通过，ResourceWarning=0）
```

## ★ 核心成果：堆叠阶段与原工具「逐字节一致」（第 2 轮已达成，本轮保持）

真实样例 302 MB 汇总 CSV → 整合后堆叠输出与随附 `DATA.csv` **SHA256 完全一致**（`3b903ee1…`），
字节数 156,268,495 完全一致，耗时 6.0s（远低于 ≤5min）。见 `verify_real_stack.py`。

## 累计已验证（89 用例）

| 轮 | 模块 | 覆盖 |
|---|---|---|
| 1 | timeutil / file_parser / header_classifier / scanner / merger / stack / zipper / upload 解析 / assertions / manifest / config | 84 用例 |
| 2 | db 迁移（增量+重建+行数校验）、repositories、orchestrator、run_service 全链路（mock serin） | 4 用例 |
| 3 | **上传诊断触发 + 重试幂等 + 超时**、**断点续跑 resume_latest**（跳过已完成阶段）、**手动 merge 时间范围** | 2 用例 |
| 4 | **自动模式全链路**（merge→stack→pack→upload，方案A时间范围） | 1 用例 |

## 第 3 轮新增

1. **上传补全**（`services/run_service.py`）：诊断真正触发（diagnose_runner 注入）→ 失败默认中止（可回调继续）；重试循环（默认 2 次退避 10s/30s）；`_success` 幂等跳过（已存在同 SHA → SUCCEEDED 不重复上传）；超时（默认 1800s）。
2. **断点续跑**：`run()` 持久化 pipeline_stages；`resume_latest()` 读取最近未完成 run 并定位下一个待执行阶段。
3. **手动模式时间范围**：`RunContext.manual_range`，手动 merge 可手选起止。
4. **GUI 六页面入口**：流水线 / 合并 / 堆叠 / 上传（诊断+服务器）/ 数据库（查询/撤销/导出）/ 设置（路径保存）+ 单实例锁 + 退出保护。
5. **自动模式全链路测试**：merge→stack→pack→upload 端到端（方案A时间范围 + mock serin）。

## 第 4 轮修复（数据连续性相关，重要）

- **时区 bug**：`datetime.fromtimestamp(...).astimezone()` 用系统本地时区而非 Asia/Shanghai，跨时区环境会导致时间范围比较错位、漏文件。已改为显式 `tz=SHANGHAI`。
- **右闭边界 bug**：方案 A 的 `end` 秒精度（微秒=0），而文件 mtime 含微秒，导致「当前这一秒」的文件被排除。已改为右开边界（`mtime < end + 1秒`），确保当前秒的文件完整纳入。

## 未验证（必须如实标注）

1. **PySide6 GUI**：本机无 PySide6，GUI 仅做 `py_compile` 语法检查（通过），未实际启动运行。
2. **serin.exe 真实上传 / 真实诊断**：用 mock 验证（固定文案 + 模拟 `_success` 移动）；真实 serin 未验证。
3. **共享盘备份 / 1.06GB 历史库迁移**：迁移逻辑用旧结构小样本验证；真实库、真实共享盘未验证。
4. **合并真实设备目录**：用合成小样本验证（行数守恒/异常行/v18 命名）；真实 M 盘未验证。
5. **PyInstaller 打包**：提供 spec，未产出并运行 exe。
6. **堆叠内存峰值**：实测 6.0s 逐字节一致，但未用工具量测内存（usecols+分块已实现）。

## 已知限制

- 合并去重键当前全量加载（1.06GB 库内存峰值待实测，后续可改分页，结果等价）。
- GUI 六页面完整控件待完善（当前为占位 Label）。
