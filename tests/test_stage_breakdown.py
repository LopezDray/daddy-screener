#!/usr/bin/env python3
"""
Self-test: Stage 4 ต้อง "หลุดกรอบ" ก่อน (zero-dep — รัน: python tests/test_stage_breakdown.py)

WHY (12-18 · โอบ "ตามแนะนำ"): คนอ่านทักว่า AMZN สัปดาห์ 12-07 ตามตำรา Weinstein ยังเป็น Stage 3
  — ราคาลงมาเกาะใต้เส้น 30 สัปดาห์ที่ชี้ลงนิดเดียว แต่ยังอยู่กลางกรอบ ไม่หลุดแนวรับ → สูตรเดิมให้ S4 แล้วสลับ S3↔S4 ทุกสัปดาห์
  ⇒ ใต้เส้นที่ชี้ลงแต่ยังไม่ปิดต่ำกว่าจุดต่ำสุดของกรอบ (13 สัปดาห์ · 65 วัน · 3 เดือน) = ยังไม่ใช่ S4
  สูตรเป็น mirror ของ stage-engine.js ใน DaddyInvestor — ที่นั่น tests/stage_far_from_ma_parity.mjs
  เทียบทุกสำเนาบนชุดสุ่มพันกว่าชุด · ที่นี่ล็อกเคสเดียวกับ ⑥–⑨ ของเทสนั้น (ค่าที่คาดมาจากเว็บ)
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from screener.stage import analyze_stage  # noqa: E402


def series(w, *parts):
    out = []
    for p in parts:
        for c in p:
            out.append({"close": c, "high": c * (1 + w), "low": c * (1 - w)})
    return out


def flat(v, n):
    return [v] * n


def ramp(a, b, n):
    return [a + (b - a) * (i / (n - 1)) for i in range(n)]


def wave(mid, amp, per, n):
    return [mid + amp * math.sin(2 * math.pi * i / per) for i in range(n)]


CASES = {
    # ⑥ ขึ้นแล้ววิ่งในกรอบบน 170–200 · ลงมาใต้เส้นที่ชี้ลง แต่ยังอยู่ในกรอบ → S3 (เดิม S4)
    "topRangeDip": (series(0.01, flat(100, 10), ramp(100, 200, 25), wave(185, 15, 8, 30), [176]), 3),
    # ⑦ กรอบเดียวกัน แต่ปิดหลุดขอบล่างกรอบ (168) → S4
    "topRangeBreak": (series(0.01, flat(100, 10), ramp(100, 200, 25), wave(185, 15, 8, 30), [165]), 4),
    # ⑧ ไหลลงช้า ๆ 0.5%/สัปดาห์ (ไม่เคยปิดต่ำกว่า low สัปดาห์ก่อน) แต่หลุดกรอบก่อนลงมาใต้เส้นแล้ว → S4
    "slowGrind": (series(0.03, flat(200, 12), [200 * 0.995 ** i for i in range(60)]), 4),
    # ⑨ ลงมาแล้วทำฐาน 97–109 · จุ่มใต้เส้นที่ยังชี้ลง แต่ไม่หลุดก้นฐาน → S1 (เดิม S4)
    "baseDip": (series(0.02, ramp(150, 100, 40), wave(103, 6, 10, 22), [99]), 1),
}


def main():
    fails = []
    for name, (candles, want) in CASES.items():
        r = analyze_stage(candles, 30, "1wk")
        if not (r["price_vs_ma"] < 0 and r["price_vs_ma"] > -15 and r["slope4"] < -0.6):
            fails.append(f"{name}: regime ผิด (ต้องใต้เส้น ≤15% + เส้นชี้ลง) {r}")
        elif r["stage"] != want:
            fails.append(f"{name}: ได้ S{r['stage']} ต้องเป็น S{want}")
    # ⑧ ต้องเป็นเคสที่ไม่เคยปิดต่ำกว่า low แท่งก่อน (ไม่งั้นไม่ได้เทสเงื่อนไข "หลุดกรอบก่อนลงมาใต้เส้น")
    g = CASES["slowGrind"][0]
    if any(g[i]["close"] < g[i - 1]["low"] for i in range(1, len(g))):
        fails.append("slowGrind: มีแท่งปิดต่ำกว่า low แท่งก่อน — เคสไม่ได้เทสสิ่งที่ตั้งใจ")
    if fails:
        for f in fails:
            print("  ✗", f)
        print(f"test_stage_breakdown: ตก {len(fails)}")
        sys.exit(1)
    print(f"test_stage_breakdown: {len(CASES)} เคสผ่านครบ")


if __name__ == "__main__":
    main()
