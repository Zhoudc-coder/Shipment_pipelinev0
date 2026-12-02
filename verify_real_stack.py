"""真实样例堆叠验证（I-1）：用 302MB 汇总 CSV 跑堆叠，验证 25680×28=719040。

用法：python verify_real_stack.py <汇总csv路径> <输出csv路径>
"""
import csv
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from config.defaults import build_default_config
from core.stack.validator import (
    get_enabled_items, validate_sn_values, check_spec, convert_numeric,
)
from core.stack.writer import OUTPUT_COLUMNS, build_output_records, read_required_chunks, format_measurement
from core.hashing import sha256_file
from core.atomic_io import atomic_replace, fsync_file


def main() -> int:
    input_path = sys.argv[1]
    output_path = sys.argv[2]
    cfg = build_default_config()["stack"]

    t0 = time.time()
    reader, required = read_required_chunks(input_path, cfg, chunksize=5000)
    first = next(reader, None)
    if first is None:
        print("输入文件无数据行")
        return 1

    # 先打印首个 SN 长度，核对堆叠 SN 校验口径（CYV + 长度 48）
    first_sn = str(first.iloc[0][cfg["sn_column"]]).strip()
    print(f"首个 SN 长度 = {len(first_sn)}；前缀 CYV = {first_sn.startswith('CYV')}")
    print(f"必需列数 = {len(required)}；启用 items = {len(get_enabled_items(cfg))}")

    total_in = 0
    total_out = 0
    tmp = output_path + ".tmp"
    f = open(tmp, "w", encoding="utf-8-sig", newline="")
    w = csv.writer(f, quoting=csv.QUOTE_MINIMAL, lineterminator="\n")
    w.writerow(OUTPUT_COLUMNS)
    meas_idx = OUTPUT_COLUMNS.index("Measurement")

    def handle(chunk):
        nonlocal total_in, total_out
        num = convert_numeric(chunk, cfg)
        sn_ok, bad_sn = validate_sn_values(chunk, cfg)
        if not sn_ok:
            from core.stack.validator import format_invalid_sn_message
            raise ValueError("SN 校验失败：\n" + format_invalid_sn_message(bad_sn, cfg))
        if get_enabled_items(cfg) and any(it.get("spec_check") for it in get_enabled_items(cfg)):
            spec_ok, bad = check_spec(num, cfg)
            if not spec_ok:
                from core.stack.validator import format_bad_rows_message
                raise ValueError("Spec 校验失败：\n" + format_bad_rows_message(bad, cfg))
        recs = build_output_records(num, cfg, "RAMP", "AH-AMP1-A2-CSV18", "2026-11-30")
        for r in recs:
            row = [r[c] for c in OUTPUT_COLUMNS]
            row[meas_idx] = format_measurement(r["Measurement"], cfg["decimal_places"])
            w.writerow(row)
        total_in += len(chunk)
        total_out += len(recs)

    handle(first)
    for chunk in reader:
        handle(chunk)

    f.flush()
    with open(tmp, "rb") as fh:
        fsync_file(fh)
    f.close()
    atomic_replace(tmp, output_path)

    elapsed = time.time() - t0
    expected = total_in * len(get_enabled_items(cfg))
    ok = total_out == expected
    print(f"输入行数 = {total_in}")
    print(f"输出行数 = {total_out}")
    print(f"启用 items = {len(get_enabled_items(cfg))}")
    print(f"S-03 断言：{total_in} × {len(get_enabled_items(cfg))} = {expected}，实际 {total_out} → {'PASS' if ok else 'FAIL'}")
    print(f"耗时 = {elapsed:.1f}s")
    print(f"输出 SHA256 = {sha256_file(output_path)}")
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
