"""合并核心（迁移自原 merger.py，业务规则不得改动）。

职责：读文件 → 稳定性检查 → 表头分类 → 行处理（SN 校验/去重/异常行/超宽行）→
写汇总 CSV（流式 + 原子落盘）→ 行数守恒统计 → 返回 records（写库由 db 层负责）。

修复：
- 缺陷 #3：扫描期跳过项由 scanner/orchestrator 立即落库（本模块只返回合并期 records）。
- 缺陷 #7：异常行口径统一为「第 2~11 列（SN 之后 10 列）全为 0」，判定不变。
- 缺陷 #6：simple_mode 输出固定 3 列（SN/箱码/源文件），与表头一致。
"""
from __future__ import annotations

import csv
import datetime
import errno
import json
import math
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

from openpyxl import load_workbook, Workbook
from zipfile import BadZipFile

try:
    import xlsxwriter
    HAS_XLSXWRITER = True
except ImportError:  # pragma: no cover
    HAS_XLSXWRITER = False

from core.models import Check
from core.merge.file_parser import ParsedBoxInfo, validate_sn
from core.merge.header_classifier import classify_titles, normalize_title_cell
from core.merge.rules import ABNORMAL_ROW_COL_RANGE

LogFunc = Callable[[str], None]


# ---------- 文件读取（流式，禁止整文件 read） ----------

class _DataIter:
    """包装数据行迭代；close 显式释放底层文件/workbook（不依赖 generator finally）。"""

    def __init__(self, iterable, closer):
        self._it = iter(iterable)
        self._closer = closer

    def __iter__(self):
        return self

    def __next__(self):
        return next(self._it)

    def close(self) -> None:
        self._closer()


def _read_rows(file_path: Path):
    """返回 (title_row, data_iter)。CSV 尝试 utf-8-sig/utf-8/gbk/gb18030。"""
    suffix = file_path.suffix.lower()
    if suffix == ".xlsx":
        wb = load_workbook(filename=str(file_path), read_only=True, data_only=True)
        ws = wb.active
        title_row = next(ws.iter_rows(min_row=1, max_row=1, values_only=True), None)
        if title_row is None:
            wb.close()
            raise ValueError("文件没有标题行")
        return title_row, _DataIter(ws.iter_rows(min_row=2, values_only=True), wb.close)

    if suffix == ".csv":
        encodings = ["utf-8-sig", "utf-8", "gbk", "gb18030"]
        for enc in encodings:
            f = open(file_path, "r", encoding=enc, newline="")
            reader = csv.reader(f)
            try:
                title_row = next(reader)
            except StopIteration:
                f.close()
                raise ValueError("CSV 文件为空")
            except UnicodeDecodeError:
                f.close()
                continue  # 尝试下一个编码
            return title_row, _DataIter(reader, f.close)
        raise ValueError("无法解码 CSV 文件，请使用 UTF-8 或 GBK 编码")

    raise ValueError(f"不支持的文件类型: {suffix}")


def read_rows_with_retry(file_path: Path, max_retries: int = 3,
                         retry_interval: float = 1.0, log_func: LogFunc = print):
    last_exc: Exception | None = None
    last_reason = ""
    for attempt in range(max_retries + 1):
        try:
            return _read_rows(file_path)
        except FileNotFoundError as e:
            last_exc, last_reason = e, "文件不存在"
        except PermissionError as e:
            last_exc, last_reason = e, "无权限访问"
        except BadZipFile as e:
            last_exc, last_reason = e, "文件损坏（BadZipFile）"
        except OSError as e:
            if getattr(e, "errno", None) == errno.EBUSY:
                last_exc, last_reason = e, "文件被占用（EBUSY）"
            else:
                raise
        if attempt < max_retries:
            log_func(f"警告：读取文件失败（{last_reason}），{retry_interval:.0f}秒后重试 "
                     f"{attempt + 1}/{max_retries}：{file_path.name}")
            time.sleep(retry_interval)
    raise last_exc  # type: ignore[misc]


def check_file_stability(file_path: Path, scanned_mtime: float, scanned_size: int,
                         max_retries: int = 2, retry_interval: float = 1.0,
                         log_func: LogFunc = print):
    """稳定性检查（§4.1.6）：mtime 差 < 1ms 且 size 相等。返回 (status, cur_mtime, cur_size)。"""
    has_snapshot = bool(scanned_mtime) and bool(scanned_size)
    last_status = "error"
    last_mtime = None
    last_size = None
    for attempt in range(max_retries + 1):
        try:
            st = file_path.stat()
            cur_mtime, cur_size = st.st_mtime, st.st_size
            last_mtime, last_size = cur_mtime, cur_size
            if not has_snapshot:
                return "ok", cur_mtime, cur_size
            if abs(cur_mtime - scanned_mtime) < 1e-3 and cur_size == scanned_size:
                return "ok", cur_mtime, cur_size
            last_status = "changed"
        except FileNotFoundError:
            last_status = "missing"
        except PermissionError:
            last_status = "no_permission"
        except OSError as e:
            last_status = "busy" if getattr(e, "errno", None) == errno.EBUSY else "error"
        if attempt < max_retries:
            log_func(f"警告：文件稳定性检查未通过（{last_status}），"
                     f"{retry_interval:.0f}秒后重试 {attempt + 1}/{max_retries}：{file_path.name}")
            time.sleep(retry_interval)
    return last_status, last_mtime, last_size


def stability_to_skip_reason(status: str, box_info, cur_mtime, cur_size) -> tuple[str, str]:
    scanned_mtime = getattr(box_info, "file_mtime", 0.0) if box_info else 0.0
    scanned_size = getattr(box_info, "file_size", 0) if box_info else 0
    if status == "missing":
        return "file_moved", "文件不存在（可能被移动或删除）"
    if status == "no_permission":
        return "file_no_permission", "无权限访问文件"
    if status == "busy":
        return "file_busy", "文件被占用（EBUSY）"
    if status == "changed":
        return "file_unstable", (
            f"文件在扫描后发生变化（扫描: mtime={scanned_mtime}, size={scanned_size}；"
            f"当前: mtime={cur_mtime}, size={cur_size}）"
        )
    return "read_error", f"文件稳定性检查失败：{status}"


def classify_read_error(e: Exception, file_path: Path) -> tuple[str, str]:
    if isinstance(e, FileNotFoundError):
        return "file_moved", f"文件不存在（可能被移动或删除）：{e}"
    if isinstance(e, PermissionError):
        return "file_no_permission", f"无权限访问文件：{e}"
    if isinstance(e, BadZipFile):
        return "file_corrupt", f"文件损坏（BadZipFile）：{e}"
    if isinstance(e, OSError):
        if getattr(e, "errno", None) == errno.EBUSY:
            return "file_busy", f"文件被占用（EBUSY）：{e}"
        if getattr(e, "winerror", None) == 32:
            return "file_busy", f"文件被占用（WinError 32）：{e}"
    return "read_error", f"{type(e).__name__}: {e}"


# ---------- 行级判定（业务规则不得改动） ----------

def is_zero_value(v: Any) -> bool:
    if v is None:
        return False
    if isinstance(v, bool):
        return False
    if isinstance(v, (int, float)):
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
            return False
        return v == 0
    s = str(v).strip()
    if s == "":
        return False
    try:
        return float(s) == 0
    except (ValueError, TypeError):
        return False


def is_abnormal_row(row) -> bool:
    """异常行：SN 之后的 10 列（第 2~11 列，索引 1..10）全为 0。"""
    if row is None or len(row) < ABNORMAL_ROW_COL_RANGE[1]:
        return False
    for i in range(*ABNORMAL_ROW_COL_RANGE):
        if not is_zero_value(row[i]):
            return False
    return True


def is_all_empty(row) -> bool:
    for v in row:
        if v is None:
            continue
        if isinstance(v, str):
            if v.strip():
                return False
        else:
            return False
    return True


def normalize_csv_cell_value(v: Any) -> Any:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "True" if v else "False"
    if isinstance(v, (datetime.datetime, datetime.date, datetime.time)):
        return str(v)
    if isinstance(v, float):
        if math.isnan(v) or math.isinf(v):
            return str(v)
        return v
    return v


def row_to_json(row) -> str:
    try:
        return json.dumps([str(x) if x is not None else "" for x in row], ensure_ascii=False)
    except Exception:
        return ""


def get_unique_filename(directory: Path, base_name: str, extension: str) -> Path:
    """同名自动追加 (1)(2)…（§4.1.7）。run 目录隔离下正常不触发。"""
    final = directory / (base_name + extension)
    counter = 1
    while final.exists():
        final = directory / (f"{base_name} ({counter})" + extension)
        counter += 1
    return final


# ---------- 结果结构 ----------

@dataclass
class MergeResult:
    success: bool = False
    output_files: list[str] = field(default_factory=list)
    box_records: list = field(default_factory=list)
    sn_records: list = field(default_factory=list)
    abnormal_records: list = field(default_factory=list)
    skipped_records: list = field(default_factory=list)
    process_codes: list = field(default_factory=list)
    header_info: Any = ""
    counts: dict[str, int] = field(default_factory=dict)
    checks: list[Check] = field(default_factory=list)
    backup_payload: dict | None = None
    summary_msg: str = ""
    error: str = ""


def _make_skip(item_type, box_code, sn, source_file, reason_cat, reason_detail,
               shipment_date, upload_time, row_data="") -> tuple:
    ts = datetime.datetime.now()
    return (
        item_type, box_code, sn, source_file, reason_cat, reason_detail,
        shipment_date or "", upload_time or "",
        datetime.date.today().isoformat(), ts.strftime("%Y-%m-%d %H:%M"), row_data,
    )


def perform_merge(
    file_infos: list[tuple[Path, ParsedBoxInfo]],
    output_dir: Path,
    output_filename_prefix: str,
    *,
    existing_box_codes: set | None = None,
    existing_sns: set | None = None,
    sn_to_box_code: dict | None = None,
    existing_box_filename: dict | None = None,
    auto_export_boxes: bool = False,
    batch_id: str = "",
    special_mode: bool = True,
    upload_start: str = "",
    upload_end: str = "",
    ignore_sn_format: bool = True,
    ignore_box_format: bool = True,
    simple_mode: bool = False,
    check_duplicates: bool = False,
    read_box_and_version: bool = False,
    summary_format_is_csv: bool = True,
    classify_by_header: bool = False,
    unify_version_when_ignore_box: bool = True,
    log_func: LogFunc = print,
) -> MergeResult:
    """执行合并（不含写库）。返回 records + 统计 + 输出文件。"""
    result = MergeResult()
    if not file_infos:
        result.error = "没有待合并的文件"
        return result

    existing_box_codes = existing_box_codes or set()
    existing_sns = existing_sns or set()
    sn_to_box_code = sn_to_box_code or {}
    existing_box_filename = existing_box_filename or {}

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    merge_date_iso = datetime.date.today().isoformat()

    unified_mode = bool(ignore_box_format and unify_version_when_ignore_box)
    if not read_box_and_version:
        for _fp, _bi in file_infos:
            _bi.box_code = None

    # ---- 分组（version 或 date+version） ----
    from collections import Counter
    base_groups: dict[Any, list] = {}
    if unified_mode:
        version_counter = Counter(bi.version for _fp, bi in file_infos)
        if not version_counter:
            result.error = "没有待合并的文件"
            return result
        mode_version = version_counter.most_common(1)[0][0]
        base_groups = {mode_version: list(file_infos)}
    elif special_mode:
        for fp, bi in file_infos:
            base_groups.setdefault(bi.version, []).append((fp, bi))
    else:
        for fp, bi in file_infos:
            base_groups.setdefault((bi.package_date, bi.version), []).append((fp, bi))

    total_files = len(file_infos)
    processed_files = 0
    seen_sns: set[str] = set()
    seen_sn_source: dict[str, str] = {}
    group_stats: dict[Any, dict] = {}
    header_stats_by_columns: dict[int, dict] = {}
    family_output_stats: list[dict] = []

    for gk in base_groups:
        group_stats[gk] = {"files": 0, "total_rows": 0, "valid_rows": 0, "abnormal_rows": 0}

    # ---- 每组内表头分类 ----
    for group_key, group_files in base_groups.items():
        if not group_files:
            continue
        if classify_by_header and not simple_mode:
            items = [(fp, tuple(t)) for fp, t in _read_titles(group_files, log_func, result)]
            families, failed = classify_titles(items)
            for key, cat, detail in failed:
                result.skipped_records.append(_make_skip(
                    "file", key.stem if isinstance(key, Path) else "", "", key.name,
                    cat, detail, "", ""))
            if not families:
                log_func(f"警告：组 {group_key} 按表头分类后无可合并文件")
                continue
        else:
            first_file = group_files[0][0]
            try:
                title_row, _title_it = read_rows_with_retry(first_file, max_retries=2, retry_interval=1.0, log_func=log_func)
                try:
                    _title_it.close()
                except Exception:
                    pass
            except Exception as e:
                cat, detail = classify_read_error(e, first_file)
                result.skipped_records.append(_make_skip(
                    "file", "", "", first_file.name, cat, detail, "", ""))
                continue
            families = [{
                "titles": [tuple(title_row)],
                "normalized_titles": {tuple(normalize_title_cell(v) for v in title_row)},
                "title_row": tuple(title_row),
                "keys": [fp for fp, _bi in group_files],
                "lengths": {len(title_row)},
                "len_diff_warned": set(),
            }]

        # ---- 逐 family 写汇总 ----
        for family_index, family in enumerate(families):
            files = _resolve_family_files(family, group_files, classify_by_header, simple_mode)
            title_row = family["title_row"]
            title_len = len(title_row)
            lengths = family["lengths"]

            if special_mode:
                version = group_key
                start_short = upload_start.replace("-", "")[4:].replace(":", "").replace(" ", "")[:8] if upload_start else "unknown"
                end_short = upload_end.replace("-", "")[4:].replace(":", "").replace(" ", "")[:8] if upload_end else "unknown"
                filename_version = "18" if (ignore_box_format and not read_box_and_version) else str(version)
                base_filename = f"{output_filename_prefix}-{start_short}-{end_short}-v{filename_version}"
            else:
                date_key, version = group_key
                try:
                    date_str_short = datetime.date.fromisoformat(date_key).strftime("%y%m%d")
                except Exception:
                    date_str_short = date_key.replace("-", "")[2:]
                filename_version = "18" if (ignore_box_format and not read_box_and_version) else str(version)
                base_filename = f"{output_filename_prefix}-{date_str_short}-v{filename_version}"

            if classify_by_header and lengths and not simple_mode:
                cols_str = "&".join(str(l) for l in sorted(lengths))
                base_filename = (f"{base_filename}-{cols_str}-f{family_index + 1}"
                                 if len(families) > 1 else f"{base_filename}-{cols_str}")

            extension = ".csv" if summary_format_is_csv else ".xlsx"
            final_path = get_unique_filename(output_dir, base_filename, extension)
            final_filename = final_path.name
            temp_path = output_dir / (final_filename + ".tmp")

            writer = _Writer(temp_path, title_row, summary_format_is_csv, simple_mode)
            family_merged_file_count = 0

            for file_path, box_info in files:
                processed_files += 1
                log_func(f"处理文件：{file_path.name}（{processed_files}/{total_files}）(组 {base_filename})")
                stability_status, cur_mtime, cur_size = check_file_stability(
                    file_path, getattr(box_info, "file_mtime", 0.0),
                    getattr(box_info, "file_size", 0),
                    max_retries=2, retry_interval=1.0, log_func=log_func)
                if stability_status != "ok":
                    skip_cat, skip_detail = stability_to_skip_reason(
                        stability_status, box_info, cur_mtime, cur_size)
                    log_func(f"警告：文件稳定性检查未通过（{stability_status}），跳过：{file_path.name}")
                    result.skipped_records.append(_make_skip(
                        "file", box_info.box_code if box_info else file_path.stem, "", file_path.name,
                        skip_cat, skip_detail, (box_info.package_date if box_info else "") or "", ""))
                    continue

                data_iter = None
                row_too_wide_logged = False
                try:
                    _file_title, data_iter = read_rows_with_retry(
                        file_path, max_retries=3, retry_interval=1.0, log_func=log_func)
                    try:
                        mtime = file_path.stat().st_mtime
                        upload_time = datetime.datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M")
                    except OSError:
                        upload_time = ""
                    shipment_date = box_info.package_date
                    try:
                        source_device = file_path.parent.name
                    except Exception:
                        source_device = ""

                    file_total_rows = 0
                    row_count = 0
                    file_abnormal_count = 0
                    merge_time_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

                    for row in data_iter:
                        if row is None or is_all_empty(row):
                            continue
                        file_total_rows += 1
                        sn_raw = row[0] if len(row) > 0 else None
                        sn = str(sn_raw).strip() if sn_raw is not None else ""

                        if not ignore_sn_format and not validate_sn(sn):
                            result.skipped_records.append(_make_skip(
                                "sn", box_info.box_code, sn or "<空>", file_path.name,
                                "sn_format", f"SN格式不符合：{sn or '<空>'}",
                                shipment_date, upload_time, row_to_json(row)))
                            log_func(f"警告：SN格式不符合，跳过行：{sn or '<空>'}")
                            continue
                        if not sn:
                            result.skipped_records.append(_make_skip(
                                "sn", box_info.box_code, "", file_path.name,
                                "empty_sn", "SN为空但其他列有数据",
                                shipment_date, upload_time, row_to_json(row)))
                            log_func("警告：SN为空（其他列有数据），跳过行")
                            continue
                        if check_duplicates:
                            if sn in existing_sns or sn in seen_sns:
                                if sn in existing_sns:
                                    hist_box = sn_to_box_code.get(sn, "未知箱码")
                                    hist_file = existing_box_filename.get(hist_box, "未知文件")
                                    result.skipped_records.append(_make_skip(
                                        "sn", box_info.box_code, sn, file_path.name,
                                        "sn_duplicate_db", f"历史箱码：{hist_box}，历史文件：{hist_file}",
                                        shipment_date, upload_time, row_to_json(row)))
                                else:
                                    src_file = seen_sn_source.get(sn, "未知文件")
                                    result.skipped_records.append(_make_skip(
                                        "sn", box_info.box_code, sn, file_path.name,
                                        "sn_duplicate_batch", f"首次出现文件：{src_file}",
                                        shipment_date, upload_time, row_to_json(row)))
                                continue

                        if is_abnormal_row(row):
                            result.abnormal_records.append((
                                sn, box_info.box_code, file_path.stem, file_path.name,
                                shipment_date, upload_time, merge_date_iso, merge_time_str,
                                row_to_json(row)))
                            file_abnormal_count += 1
                            log_func(f"提示：检测到异常数据行（第 2~11 列全为 0），SN：{sn}，来源：{file_path.name}")

                        if simple_mode:
                            out_row = [sn, box_info.box_code, file_path.name]
                        else:
                            row_list = list(row)
                            if len(row_list) < title_len:
                                row_list.extend([None] * (title_len - len(row_list)))
                            elif len(row_list) > title_len and classify_by_header:
                                result.skipped_records.append(_make_skip(
                                    "sn", box_info.box_code, sn, file_path.name,
                                    "row_too_wide", f"原行有 {len(row_list)} 列，已截断到 {title_len} 列",
                                    shipment_date, upload_time, row_to_json(row)))
                                if not row_too_wide_logged:
                                    log_func(f"警告：行数据列数超过表头族标题，截断：{sn}")
                                    row_too_wide_logged = True
                                row_list = row_list[:title_len]
                            out_row = row_list

                        writer.write_row(out_row)

                        seen_sns.add(sn)
                        seen_sn_source[sn] = file_path.name
                        result.sn_records.append((sn, box_info.box_code, file_path.stem, merge_date_iso, merge_time_str))
                        row_count += 1

                    result.box_records.append((
                        box_info.box_code, file_path.name, shipment_date, upload_time,
                        merge_date_iso, merge_time_str, final_filename,
                        row_count, file_total_rows, box_info.sequence_no,
                        box_info.version if read_box_and_version else None,
                        source_device,
                        len(_file_title) if classify_by_header else None,
                        file_path.stem))

                    family_merged_file_count += 1
                    result.process_codes.append(file_path.stem)
                    if classify_by_header and not simple_mode:
                        ac = len(_file_title)
                        hs = header_stats_by_columns.setdefault(ac, {"file_count": 0, "sn_count": 0})
                        hs["file_count"] += 1
                        hs["sn_count"] += row_count
                    group_stats[group_key]["files"] += 1
                    group_stats[group_key]["total_rows"] += file_total_rows
                    group_stats[group_key]["valid_rows"] += row_count
                    group_stats[group_key]["abnormal_rows"] += file_abnormal_count

                except Exception as e:
                    err_cat, err_detail = classify_read_error(e, file_path)
                    log_func(f"错误：读取文件失败（{err_cat}），跳过：{file_path.name} - {e}")
                    result.skipped_records.append(_make_skip(
                        "file", box_info.box_code if box_info else file_path.stem, "", file_path.name,
                        err_cat, err_detail, (box_info.package_date if box_info else "") or "", ""))
                finally:
                    if data_iter is not None:
                        try:
                            data_iter.close()
                        except Exception:
                            pass

            writer.close()
            try:
                import os
                os.replace(temp_path, final_path)
                result.output_files.append(final_filename)
                if classify_by_header and not simple_mode:
                    family_output_stats.append({
                        "filename": final_filename, "file_count": family_merged_file_count,
                        "columns": "&".join(str(l) for l in sorted(lengths)),
                        "family_index": family_index + 1,
                    })
                log_func(f"汇总完成：{final_filename}，有效 {group_stats[group_key]['valid_rows']} 行")
            except OSError as e:
                log_func(f"替换最终文件失败：{e}")
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass

            if auto_export_boxes:
                _export_box_records(output_dir, base_filename, result, final_filename)

    if not result.output_files:
        result.error = "没有生成任何汇总文件（可能所有组均处理失败）"
        return result

    total_rows = sum(s["total_rows"] for s in group_stats.values())
    valid_rows = sum(s["valid_rows"] for s in group_stats.values())
    abnormal_rows = sum(s["abnormal_rows"] for s in group_stats.values())
    result.counts = {
        "scanned_files": total_files,
        "valid_files": sum(s["files"] for s in group_stats.values()),
        "total_rows": total_rows,
        "valid_rows": valid_rows,
        "abnormal_rows": abnormal_rows,
    }
    # M-04 行数守恒
    skipped_rows = sum(1 for r in result.skipped_records if r[0] == "sn")
    result.checks.append(Check(id="M-04", passed=(total_rows == valid_rows + skipped_rows),
                               detail=f"{total_rows} == {valid_rows} + {skipped_rows}"))
    result.success = True
    result.summary_msg = (
        f"合并成功！共扫描 {total_files} 个文件，有效 {result.counts['valid_files']} 个；"
        f"总 {total_rows} 行，有效 {valid_rows} 行，异常 {abnormal_rows} 行；生成 {len(result.output_files)} 个文件。"
    )
    return result


# ---------- 内部辅助 ----------

def _read_titles(group_files, log_func, result) -> list:
    out = []
    for fp, _bi in group_files:
        try:
            title_row, it = read_rows_with_retry(fp, max_retries=2, retry_interval=1.0, log_func=log_func)
            try:
                it.close()
            except Exception:
                pass
            out.append((fp, list(title_row)))
        except Exception as e:
            # 记录失败，返回空 title 交由 classify_titles 归入 failed
            out.append((fp, []))
    return out


def _resolve_family_files(family, group_files, classify_by_header, simple_mode):
    key_map = {fp: (fp, bi) for fp, bi in group_files}
    return [key_map[k] for k in family["keys"] if k in key_map]


class _Writer:
    """CSV/XLSX 流式写入器。simple_mode 固定 3 列表头（缺陷 #6 修复）。"""

    def __init__(self, temp_path: Path, title_row, summary_format_is_csv: bool, simple_mode: bool):
        self.temp_path = temp_path
        self.csv_file = None
        self.csv_writer = None
        self.xw = None
        self.xw_ws = None
        self.xw_row = 0
        self.out_wb = None
        self.out_ws = None

        header = (["SN", "箱码", "源文件"] if simple_mode
                  else [normalize_csv_cell_value(v) for v in title_row])

        if summary_format_is_csv:
            self.csv_file = open(temp_path, "w", encoding="utf-8-sig", newline="")
            self.csv_writer = csv.writer(self.csv_file, quoting=csv.QUOTE_MINIMAL)
            self.csv_writer.writerow(header)
        elif HAS_XLSXWRITER:
            self.xw = xlsxwriter.Workbook(str(temp_path), {"constant_memory": True, "use_zip64": True})
            self.xw_ws = self.xw.add_worksheet("汇总")
            for i, v in enumerate(header):
                self.xw_ws.write(0, i, v)
            self.xw_row = 1
        else:
            self.out_wb = Workbook(write_only=True)
            self.out_ws = self.out_wb.create_sheet(title="汇总")
            self.out_ws.append(header)

    def write_row(self, out_row) -> None:
        if self.csv_writer is not None:
            self.csv_writer.writerow([normalize_csv_cell_value(v) for v in out_row])
        elif self.xw_ws is not None:
            self.xw_ws.write_row(self.xw_row, 0, [normalize_csv_cell_value(v) for v in out_row])
            self.xw_row += 1
        elif self.out_ws is not None:
            self.out_ws.append(list(out_row))

    def close(self) -> None:
        if self.csv_file is not None:
            self.csv_file.flush()
            self.csv_file.close()
        elif self.xw is not None:
            self.xw.close()
        elif self.out_wb is not None:
            self.out_wb.save(str(self.temp_path))


def _export_box_records(output_dir, base_filename, result, final_filename):
    try:
        wb = Workbook(write_only=True)
        ws = wb.create_sheet("箱码记录")
        ws.append(["box_code", "original_filename", "shipment_date", "upload_time",
                   "merge_date", "merge_time", "output_filename", "valid_rows", "total_rows",
                   "sequence_no", "extracted_version", "source_device", "header_columns", "process_code"])
        for rec in result.box_records:
            if rec[6] == final_filename:
                ws.append(list(rec))
        box_path = get_unique_filename(output_dir, f"{base_filename}-箱码记录", ".xlsx")
        wb.save(str(box_path))
        result.output_files.append(box_path.name)
    except Exception as e:  # noqa: BLE001 - 箱码记录失败不阻断汇总
        pass
