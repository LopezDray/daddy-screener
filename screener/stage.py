#!/usr/bin/env python3
"""
Stan Weinstein Stage Analysis — port ตรงจาก DaddyInvestor scan_nasdaq_screener.py
(mirror ของ stage-analysis.html analyzeStage) เพื่อให้ผลตรงกับเว็บหลักเป๊ะ

ห้ามแก้สูตร analyze_stage() โดยไม่ sync กับ repo หลัก — เป็น faithful port
"""

MA_PERIOD = {"1d": 150, "1wk": 30, "1mo": 10}
MIN_CANDLES = {"1d": 160, "1wk": 35, "1mo": 12}


FAR_FROM_MA_PCT = 15   # 11-22 ราคาห่าง MA เกินนี้ = หลุดจากเส้นแล้ว (S4 ใต้ / S2 เหนือ) — ตรงกับ stage-engine.js


def analyze_stage(candles, ma_period, tf):
    """คืน dict {stage, confidence, price_vs_ma, slope4, pos_range} หรือ None ถ้าข้อมูลไม่พอ

    🔁 11-22 (โอบ "แก้ให้ตรง"): **mirror ของ stage-engine.js saAnalyzeStage ทุกบรรทัด** (stage + confidence)
       เดิม Python drift จากเว็บ 2 จุด (ไม่ได้ port W1-10 Fix#3/#5): เกณฑ์ slope 0.25 ทุก TF (เว็บ 0.25/0.6/1.2)
       + แบ่ง S1/S3 ในโซน transition ด้วยตำแหน่งในช่วงอย่างเดียว (เว็บดูทิศเส้นด้วย) ⇒ สแกน ≠ หน้าเว็บ
       + กฎ "ราคาห่างเส้นเกิน ±15%" (FAR_FROM_MA_PCT) · เหตุผลเต็มที่ stage-engine.js
       + 12-18 S4 ต้องหลุดกรอบก่อน (s4_pending)
       ⚠️ แก้สูตรที่ไหน ต้องแก้ครบทุกสำเนา (เว็บ · my-portfolio/watchlist · scripts/scan_nasdaq_screener.py · screener-repo/screener/stage.py · daddy-screener)
          tests/stage_far_from_ma_parity.mjs เทียบ stage + confidence ทั้ง 3 บนชุดสุ่มหลายร้อยชุด"""
    n = len(candles)
    if n < ma_period + 10:
        return None

    closes = [c["close"] for c in candles]

    # SMA
    ma = []
    for i in range(ma_period - 1, n):
        ma.append(sum(closes[i - ma_period + 1: i + 1]) / ma_period)

    current_ma = ma[-1]
    prev_ma4 = ma[-5] if len(ma) >= 5 else ma[0]
    prev_ma8 = ma[-9] if len(ma) >= 9 else ma[0]
    current_close = closes[-1]

    slope4 = (current_ma - prev_ma4) / prev_ma4 * 100 if prev_ma4 else 0
    slope8 = (current_ma - prev_ma8) / prev_ma8 * 100 if prev_ma8 else 0
    price_vs_ma = (current_close - current_ma) / current_ma * 100 if current_ma else 0

    lookback = min({"1mo": 12, "1d": 252}.get(tf, 52), n)
    recent = candles[-lookback:]
    high52 = max(c["high"] for c in recent)
    low52 = min(c["low"] for c in recent)
    range52 = high52 - low52
    pos_range = (current_close - low52) / range52 * 100 if range52 > 0 else 50

    above_ma = price_vs_ma > 0
    # เกณฑ์ "เส้นชัน" ต่อ TF (~√ความยาวแท่ง) — เท่าเว็บ (W1-10 Fix#5)
    slope_th = 1.2 if tf == "1mo" else 0.6 if tf == "1wk" else 0.25
    ma_rising = slope4 > slope_th
    ma_falling = slope4 < -slope_th
    ma_flat = not ma_rising and not ma_falling

    # 📉 12-18 (โอบ "ตามแนะนำ"): S4 ต้อง "หลุดกรอบ" ก่อน (Weinstein) — mirror stage-engine.js ทุกบรรทัด · เหตุผลเต็มที่นั่น
    #   ใต้เส้นที่ชี้ลง แต่ช่วงที่อยู่ใต้เส้นยังไม่มีแท่งไหนปิดต่ำกว่าจุดต่ำสุดของกรอบ (13 สัปดาห์ · 65 วัน · 3 เดือน)
    #   → ยังไม่ใช่ S4 · โซน transition: เพิ่งลงจากขาขึ้น = S3 · ไม่ใช่ = S1 · ใต้เส้นเกิน 15% = S4 เลย (กฎ 11-22)
    brk_n = 3 if tf == "1mo" else 65 if tf == "1d" else 13
    brk_pre = 1 if tf == "1mo" else 20 if tf == "1d" else 4
    s4_pending = False
    from_uptrend = None
    if not above_ma and ma_falling and price_vs_ma >= -FAR_FROM_MA_PCT:
        def ma_at(t):
            return ma[t - (ma_period - 1)]   # ma[0] = แท่งที่ ma_period-1
        start, other = n - 1, 0
        for t in range(n - 1, ma_period - 2, -1):
            if closes[t] < ma_at(t):
                start, other = t, 0
            else:
                other += 1
                if other >= 2:
                    break
        # หลุด = (ก) ปิดต่ำกว่าจุดต่ำสุดของ brk_n แท่งก่อนหน้าตัวมันเอง · (ข) หรือต่ำกว่าจุดต่ำสุดของกรอบก่อนลงมาใต้เส้น (ไหลลงช้า ๆ)
        s0 = max(brk_n, start - brk_pre)
        support = min(x["low"] for x in candles[s0 - brk_n:s0])
        broke = False
        for u in range(n - 1, s0 - 1, -1):
            lo = min(x["low"] for x in candles[u - brk_n:u])
            if closes[u] < lo or closes[u] < support:
                broke = True
                break
        if not broke:
            s4_pending = True
            q1, q2 = n - 1 - brk_n, n - 1 - 2 * brk_n
            if q2 >= ma_period - 1:
                from_uptrend = ma_at(q1) > ma_at(q2)

    if above_ma and ma_rising:
        stage = 2
        c = 55
        if slope4 > 0.5: c += 7
        if slope4 > 2.0: c += 6
        if slope4 > 5.0: c += 5
        if slope8 > 0.5: c += 5
        if slope8 > 2.0: c += 4
        if slope4 > slope8 > 0: c += 4
        if price_vs_ma > 5:  c += 5
        if price_vs_ma > 15: c += 4
        if pos_range > 70: c += 7
        if pos_range > 85: c += 5
        confidence = min(c, 95)

    elif not above_ma and ma_falling and not s4_pending:
        stage = 4
        c = 55
        if slope4 < -0.5: c += 7
        if slope4 < -2.0: c += 6
        if slope4 < -5.0: c += 5
        if slope8 < -0.5: c += 5
        if slope8 < -2.0: c += 4
        if slope4 < slope8 < 0: c += 4
        if price_vs_ma < -5:  c += 5
        if price_vs_ma < -15: c += 4
        if pos_range < 30: c += 7
        if pos_range < 15: c += 5
        confidence = min(c, 95)

    elif abs(price_vs_ma) > FAR_FROM_MA_PCT:
        # 📏 11-22 ราคาหลุดจากเส้นเกิน ±15% = ไม่ใช่ฐาน/ยอด (เส้นตามราคาไม่ทัน) → ใต้เส้น S4 · เหนือเส้น S2
        below = price_vs_ma < 0
        stage = 4 if below else 2
        c = 52
        if abs(price_vs_ma) > 25: c += 8
        if (pos_range < 30) if below else (pos_range > 70): c += 8
        confidence = min(c, 80)

    else:
        # โซน transition (เท่าเว็บ W1-10 Fix#3): เส้นแบน หรือเส้นสวนทางกับฝั่งราคา
        #   เส้นชี้ขึ้นแต่ราคาอยู่ใต้ = เริ่มงอขึ้น → S1 · เส้นชี้ลงแต่ราคาอยู่เหนือ = เริ่มหักหัว → S3
        #   เส้นแบน → ดูตำแหน่งในช่วง 1 ปี (ครึ่งบน = ยอด · ครึ่งล่าง = ฐาน)
        #   📉 12-18 ใต้เส้นแต่ยังไม่หลุดกรอบ → ทิศเส้นเมื่อ 1 กรอบก่อน (มาจากขาขึ้น = ยอด S3) · ข้อมูลไม่พอ → ตำแหน่งในช่วง
        if s4_pending:
            top_zone = from_uptrend if from_uptrend is not None else pos_range > 50
        else:
            top_zone = ma_falling or (ma_flat and pos_range > 50)
        if not top_zone:
            stage = 1
            c = 42
            if ma_flat:                c += 18
            if ma_rising:              c += 10
            if pos_range < 30:         c += 16
            if abs(price_vs_ma) < 5:   c += 14
            confidence = min(c, 88)
        else:
            stage = 3
            c = 42
            if ma_flat and pos_range > 65:  c += 20
            if ma_falling:                  c += 18
            if pos_range > 75:              c += 12
            confidence = min(c, 88)

    return {"stage": stage, "confidence": confidence,
            "price_vs_ma": round(price_vs_ma, 2), "slope4": round(slope4, 2),
            "pos_range": round(pos_range, 1)}


def get_signal(d, w, m):
    """multi-timeframe confluence label (เหมือน repo หลัก)"""
    if d == 2 and w == 2 and m == 2:
        return "D2+W2+M2"
    if d == 1 and w == 2 and m == 2:
        return "D1+W2+M2"
    if d == 2 and w == 2 and m == 1:
        return "D2+W2+M1"
    if d == 2 and w == 1 and m == 2:
        return "D2+W1+M2"
    if w == 2 and m == 2:
        return "W2+M2"
    if d == 2 and w == 2:
        return "D2+W2"
    return None


SIGNAL_RANK = {
    "D2+W2+M2": 1,
    "D1+W2+M2": 2,
    "D2+W2+M1": 3,
    "D2+W1+M2": 4,
    "W2+M2":    5,
    "D2+W2":    6,
}
