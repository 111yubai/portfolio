#!/usr/bin/env python
"""Evals CLI 运行器：--tier/--compare/--save-baseline/--output/--json。

阈值：L1≥95%、L2≥90%、L3≥70%；劣化 ≤5% 正常、>5% 告警、>10% 人工阻断。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Windows 控制台 GBK 编码兼容：输出统一 UTF-8
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except Exception:
        pass

from tests.evals.golden import GOLDEN  # noqa: E402
from tests.evals.mock_target import mock_target  # noqa: E402
from tests.evals.runner import run_evals  # noqa: E402

THRESHOLDS = {"l1": 0.95, "l2": 0.90, "l3": 0.70}


def _report(res) -> dict:
    """把 run_evals 的 metrics 映射到 l1/l2/l3（l2 集成复用 l1 确定性指标）。"""
    metrics = res["metrics"]
    return {
        "l1": metrics.get("l1", {"pass_rate": 0.0, "total": 0, "passed": 0, "failed": 0}),
        "l2": metrics.get("l1", {"pass_rate": 0.0, "total": 0, "passed": 0, "failed": 0}),
        "l3": metrics.get("l3", {"pass_rate": 0.0, "total": 0, "passed": 0, "failed": 0}),
    }


def _degradation(baseline: dict, current: dict) -> dict:
    out = {}
    for tier in THRESHOLDS:
        base = baseline.get(tier, {}).get("pass_rate", 0.0)
        cur = current[tier]["pass_rate"]
        delta = round(cur - base, 4)
        if delta <= -0.10:
            level = "block"   # 劣化 >10% 人工阻断
        elif delta <= -0.05:
            level = "warn"    # 劣化 >5% 告警
        else:
            level = "ok"
        out[tier] = {"base": base, "current": cur, "delta": delta, "level": level}
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="AI 电商 Evals 运行器")
    parser.add_argument("--tier", default="all", choices=["l1", "l2", "l3", "all"])
    parser.add_argument("--compare", help="基线 JSON 路径（劣化对比）")
    parser.add_argument("--save-baseline", action="store_true", help="保存当前指标为基线")
    parser.add_argument("--output", help="结果 JSON 输出路径")
    parser.add_argument("--json", action="store_true", help="JSON 输出")
    args = parser.parse_args()

    res = run_evals(GOLDEN, mock_target, tier=args.tier)
    current = _report(res)

    # 阈值检查
    threshold_results = {
        t: {"pass_rate": current[t]["pass_rate"], "threshold": th,
            "ok": current[t]["pass_rate"] >= th}
        for t, th in THRESHOLDS.items()
    }

    # 保存基线
    if args.save_baseline:
        base_path = ROOT / "evals" / "baseline.json"
        base_path.parent.mkdir(parents=True, exist_ok=True)
        base_path.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"已保存基线：{base_path}")

    # 劣化对比
    degradation = None
    if args.compare:
        baseline = json.loads(Path(args.compare).read_text(encoding="utf-8"))
        degradation = _degradation(baseline, current)

    out = {"tiers": current, "thresholds": threshold_results}
    if degradation is not None:
        out["degradation"] = degradation

    # 输出
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    elif args.output:
        Path(args.output).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"结果已写入：{args.output}")
    else:
        for tier in THRESHOLDS:
            rate = current[tier]["pass_rate"]
            th = THRESHOLDS[tier]
            mark = "PASS" if rate >= th else "FAIL"
            print(f"[{tier}] pass_rate={rate:.2%} (阈值 {th:.0%}) {mark}")
        if degradation is not None:
            for tier, d in degradation.items():
                print(f"[degrade {tier}] {d['base']:.2%} -> {d['current']:.2%} ({d['delta']:+.2%}) {d['level']}")

    # 退出码：L1 不过阈值 → 阻断
    if not threshold_results["l1"]["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
