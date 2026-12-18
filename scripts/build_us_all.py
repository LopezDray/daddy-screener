#!/usr/bin/env python3
"""
สร้าง universe "us-all" = หุ้นสามัญ US ทั้งตลาด (~6-7k ตัว) จาก NASDAQ Trader symbol directory — $0 ไม่ใช้ FMP

แหล่ง (official, ฟรี, อัปเดตรายวัน, ไม่บล็อก datacenter-IP เหมือน iShares):
  nasdaqlisted.txt  = หุ้นที่ list บน Nasdaq
  otherlisted.txt   = หุ้นที่ list บน NYSE / NYSE American / NYSE Arca / BATS / IEX ฯลฯ

กรอง junk ให้เหลือหุ้นสามัญที่เทรดได้จริง (คุณภาพ scan สูงขึ้น + ลด call เปล่า):
  - ตัด ETF / Test Issue / NextShares (ไม่ใช่หุ้นสามัญ)
  - ตัด Financial Status ที่ไม่ใช่ Normal ('N') = deficient/delinquent/bankrupt (ข้อมูลมักโหว่)
  - ตัด warrants / rights / units / preferreds / notes / when-issued (ทั้ง suffix และ regex ชื่อ)
  - **เก็บ ADR ไว้** (TSM/BABA ฯลฯ = หุ้นสามัญต่างชาติที่เทรดใน US, owner อยากได้ "ทั้งตลาด")
    → ถ้าอยากตัด ADR ภายหลัง = ตั้ง KEEP_ADR=False บรรทัดเดียว

Yahoo symbol mapping: class share ใช้จุด (BRK.B) → Yahoo ใช้ขีด (BRK-B) เหมือน update_universes.py

Guard: ถ้าดึง/parse ได้จำนวนน้อยผิดปกติ (< FLOOR) → คงไฟล์เดิม (ไม่ทับด้วยของพัง) — pattern เดียวกับ _refresh
"""

import json
import os
import re
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UNIVERSE_DIR = os.path.join(ROOT, "screener", "universes")
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; daddy-screener/1.0)"}

NASDAQ_LISTED_URL = "https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt"
OTHER_LISTED_URL = "https://www.nasdaqtrader.com/dynamic/SymDir/otherlisted.txt"

NAME = "us-all"
FLOOR = 5000          # ต่ำกว่านี้ = ดึงพัง คงไฟล์เดิม
KEEP_ADR = True       # ADR = หุ้นสามัญต่างชาติเทรด US → เก็บ (พลิก False ถ้าอยากตัด)

# suffix (หลังจุด) ที่ = ไม่ใช่หุ้นสามัญ → ตัด
_WARRANT = re.compile(r"^WS")             # .WS, .WSA, .WSB ...
_RIGHT = re.compile(r"^R(T)?$")           # .R, .RT
_UNIT = re.compile(r"^U$")                # .U
_PREFERRED = re.compile(r"^PR")           # .PRA, .PRB ... (preferred)
_WHENISSUED = re.compile(r"^WI$")         # .WI
# class share สามัญใช้แค่ A/B/C (BRK.B, BF-A, HEI-A ...) · suffix D-Z ตัวเดียว = preferred series
# (BAC.L, GS.D, NLY.F ...) → ตัด · name filter เป็น backstop กัน preferred series A/B/C หลุด
_CLASS = re.compile(r"^[ABC]$")

# ชื่อหลักทรัพย์ที่ = ไม่ใช่หุ้นสามัญ (กันเคสที่ suffix ไม่ชัด — โดยเฉพาะ preferred series A/B/C)
# 🔴 12-18: ต้องจับ "ทั้งคำ" (\b ปิดท้าย + พหูพจน์ s?) — เดิมไม่มี \b ท้าย ⇒ "Unit" ไปติดคำว่า **Unit**edHealth /
#    **Unit**ed Parcel / **Unit**ed Airlines / **Unit**ed Rentals / **Unit**y Software · "Right…" "Note…" ก็โดนแบบเดียวกัน
#    ⇒ UNH UPS UAL URI UTHR U … ไม่เคยอยู่ใน Universe เลยตั้งแต่มีไฟล์ (ผู้ใช้ค้น UNH ไม่เจอ)
_NAME_JUNK = re.compile(
    r"\b(warrants?|rights?|units?|preferred|pfd|depositary|debentures?|notes?|"
    r"cumulative|redeemable|when[-\s]?issued|contingent value)\b|%",
    re.I,
)

# รายชื่อดัชนี (update_universes.py · Wikipedia · รันก่อนสคริปต์นี้ใน workflow เดียวกัน) = หลักฐานว่าเป็นหุ้นสามัญจริง
#   ตัวไหนอยู่ในดัชนีแต่ตัวกรองชื่อ/สถานะการเงินตัดทิ้ง ⇒ ดึงกลับ + พิมพ์เหตุผลลง log (กันตัวกรองพลาดเงียบอีก)
#   ETF / test issue / ไม่มีในไฟล์ NASDAQ Trader เลย = ไม่ดึง (อาจถูกซื้อกิจการ/ถอนตลาดแล้ว — Wikipedia ตามไม่ทัน)
INDEX_UNIVERSES = ("nasdaq100", "sp500", "sp400", "sp600")
_NAME_ADR = re.compile(r"\b(ADR|American Depositary|ADS)\b", re.I)

_VALID_SYMBOL = re.compile(r"^[A-Z][A-Z\-]{0,6}$")


def _get(url):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=45) as resp:
        return resp.read().decode("utf-8-sig", errors="replace")


def map_symbol(sym):
    """แปลง symbol NASDAQ Trader → รูปแบบ Yahoo · คืน None ถ้า = ไม่ใช่หุ้นสามัญ / รูปแบบใช้ไม่ได้"""
    sym = sym.strip().upper()
    if not sym:
        return None
    # แยก separator ที่พบ: '.' (มาตรฐาน otherlisted), '$'/'=' (บาง feed) → เป็น '.'
    norm = sym.replace("$", ".").replace("=", ".")
    if "." in norm:
        base, _, suffix = norm.partition(".")
        # เช็ค junk suffix ก่อน class — เพราะ U (unit) / R (right) เป็นตัวอักษรเดี่ยว
        # ชนกับ pattern class share [A-Z] · unit/right ต้องชนะ (class จริงเกือบทั้งหมด = A/B/C)
        if (_WARRANT.match(suffix) or _RIGHT.match(suffix) or _UNIT.match(suffix)
                or _PREFERRED.match(suffix) or _WHENISSUED.match(suffix)):
            return None                       # warrant/right/unit/preferred/WI → ตัด
        if _CLASS.match(suffix):
            norm = f"{base}-{suffix}"        # class share: BRK.B → BRK-B (เก็บ)
        else:
            return None                       # suffix ไม่รู้จัก → ตัด (conservative)
    return norm if _VALID_SYMBOL.match(norm) else None


def _keep_by_name(name):
    """คืน False ถ้าชื่อบ่งชี้ว่าไม่ใช่หุ้นสามัญ · ADR = เก็บ (ถ้า KEEP_ADR)"""
    if _NAME_ADR.search(name):
        return KEEP_ADR
    return not _NAME_JUNK.search(name)


def _parse(text, symbol_idx, etf_idx, test_idx, name_idx, fin_idx=None, nextshares_idx=None,
           dropped=None):
    """parse pipe-delimited NASDAQ Trader file → list[symbol] (กรองแล้ว)
    row สุดท้าย 'File Creation Time...' = ข้าม (ไม่มี field ครบ)
    `dropped` (dict) = เก็บ {symbol: เหตุผล} ของตัวที่โดนตัดด้วยสถานะการเงิน/ชื่อ (ให้ rescue_index_members ใช้)"""
    need = max(i for i in (symbol_idx, etf_idx, test_idx, name_idx, fin_idx, nextshares_idx)
               if i is not None)
    out = []
    for ln in text.splitlines()[1:]:           # ข้าม header
        if ln.startswith("File Creation Time"):
            continue
        cols = ln.split("|")
        if len(cols) <= need:
            continue
        if cols[etf_idx].strip().upper() == "Y":       # ETF → ตัด
            continue
        if cols[test_idx].strip().upper() == "Y":      # test issue → ตัด
            continue
        if nextshares_idx is not None and cols[nextshares_idx].strip().upper() == "Y":
            continue                                    # NextShares (ETMF) → ตัด
        fin = cols[fin_idx].strip().upper() if fin_idx is not None else ""
        name = cols[name_idx].strip()
        reason = (f"financial status {fin}" if fin not in ("N", "")          # Financial Status ไม่ Normal → ตัด
                  else None if _keep_by_name(name) else f"ชื่อ '{name}'")    # ชื่อบ่งชี้ว่าไม่ใช่หุ้นสามัญ → ตัด
        if reason:
            if dropped is not None:
                ds = map_symbol(cols[symbol_idx])
                if ds:
                    dropped.setdefault(ds, reason)
            continue
        sym = map_symbol(cols[symbol_idx])
        if sym:
            out.append(sym)
    return out


def parse_nasdaq_listed(text, dropped=None):
    # Symbol|Security Name|Market Category|Test Issue|Financial Status|Round Lot Size|ETF|NextShares
    return _parse(text, symbol_idx=0, etf_idx=6, test_idx=3, name_idx=1, fin_idx=4, nextshares_idx=7,
                  dropped=dropped)


def parse_other_listed(text, dropped=None):
    # ACT Symbol|Security Name|Exchange|CQS Symbol|ETF|Round Lot Size|Test Issue|NASDAQ Symbol
    return _parse(text, symbol_idx=0, etf_idx=4, test_idx=6, name_idx=1, dropped=dropped)


def load_index_members(universe_dir=UNIVERSE_DIR, names=INDEX_UNIVERSES):
    """set ของ symbol ในไฟล์ดัชนี (รูปแบบ Yahoo เดียวกับ map_symbol: BRK-B) · ไฟล์หาย/พัง = ข้ามไฟล์นั้น"""
    out = set()
    for n in names:
        try:
            with open(os.path.join(universe_dir, f"{n}.json"), encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        for item in data.get("symbols", []) if isinstance(data, dict) else data:
            sym = item if isinstance(item, str) else (item or {}).get("symbol")
            if sym:
                out.add(str(sym).strip().upper())
    return out


def rescue_index_members(syms, dropped, members):
    """ดึงหุ้นในดัชนีที่ตัวกรองตัดทิ้งกลับเข้ารายชื่อ · คืน (list ใหม่, rescued dict, missing list)
    rescued = อยู่ใน `dropped` (ตัดด้วยชื่อ/สถานะการเงิน) · missing = ไม่อยู่ในไฟล์ NASDAQ Trader เลย (ไม่ดึง)"""
    have = set(syms)
    rescued = {s: dropped[s] for s in sorted(members) if s not in have and s in dropped}
    missing = sorted(s for s in members if s not in have and s not in dropped)
    return list(syms) + list(rescued), rescued, missing


def _report(rescued, missing):
    if rescued:
        print(f"[universe] ดึงกลับ {len(rescued)} ตัว (อยู่ในดัชนี แต่ตัวกรองตัดทิ้ง — ตรวจตัวกรองถ้าเยอะผิดปกติ):")
        for s, why in rescued.items():
            print(f"    + {s}: {why}")
    if missing:
        print(f"[universe] ⚠️ หุ้นในดัชนี {len(missing)} ตัว ไม่มีในไฟล์ NASDAQ Trader เลย "
              f"(ถูกซื้อกิจการ/เปลี่ยนชื่อ/Wikipedia ยังไม่อัปเดต?): {' '.join(missing)}")


def _dedupe(items):
    seen, out = set(), []
    for s in items:
        if s not in seen:
            seen.add(s)
            out.append(s)
    return out


def build():
    dropped = {}
    nl = parse_nasdaq_listed(_get(NASDAQ_LISTED_URL), dropped)
    ol = parse_other_listed(_get(OTHER_LISTED_URL), dropped)
    syms = _dedupe(nl + ol)
    syms, rescued, missing = rescue_index_members(syms, dropped, load_index_members())
    _report(rescued, missing)
    syms.sort()
    return syms


def _write(symbols):
    path = os.path.join(UNIVERSE_DIR, f"{NAME}.json")
    payload = [{"symbol": s, "sector": None} for s in symbols]
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"universe": NAME, "count": len(payload), "symbols": payload},
                  f, ensure_ascii=False, indent=1)
    print(f"[universe] wrote {NAME}: {len(payload)} symbols")


def main():
    try:
        syms = build()
    except Exception as e:  # noqa: BLE001
        print(f"[universe] {NAME} error: {e} (คงไฟล์เดิม)")
        return
    if len(syms) < FLOOR:
        print(f"[universe] SKIP {NAME}: got {len(syms)} < {FLOOR} (คงไฟล์เดิม กันทับของพัง)")
        return
    _write(syms)


if __name__ == "__main__":
    main()
