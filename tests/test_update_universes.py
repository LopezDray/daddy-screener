#!/usr/bin/env python3
"""
Self-test สำหรับ scripts/update_universes.py (zero-dep — รัน: python tests/test_update_universes.py)

กันซ้ำเคส 12-2026: Wikipedia ย้ายตารางรายชื่อ Nasdaq-100 ออกจากหน้า "Nasdaq-100" ไปหน้า
"List of NASDAQ-100 companies" → parser เจอ 0 ตาราง → SKIP เงียบ ๆ ทุกเดือน (รายชื่อค้างตั้งแต่ 07-2026)
fixture = HTML จำลองโครงหน้าจริง (ไม่ยิง network ใน CI)
"""
import itertools
import os
import string
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import update_universes as u  # noqa: E402

_fail = 0


def check(cond, msg):
    global _fail
    print(f"  {'✅' if cond else '❌'} {msg}")
    if not cond:
        _fail += 1


def _tickers(n):
    # AAA, AAB, ... — ผ่าน _is_ticker แน่นอน
    return ["".join(p) for p in itertools.islice(itertools.product(string.ascii_uppercase, repeat=3), n)]


def _list_page(n=101):
    """โครงหน้า List_of_NASDAQ-100_companies (12-2026): ตาราง id=constituents + ตาราง foreign เล็ก ๆ"""
    rows = "".join(
        f'<tr><td><a rel="mw:WikiLink" href="./{t}">{t}</a></td><td><a href="./Co">Co {t} Inc.</a></td>'
        f'<td>US{i:010d}</td><td>Technology</td><td>Software</td></tr>\n'
        for i, t in enumerate(_tickers(n)))
    return ('<html><body><h2>Nasdaq-100 component stocks</h2>'
            '<table class="wikitable sortable" id="constituents"><tbody>'
            '<tr><th>Ticker</th><th>Company</th><th>ISIN</th><th>ICB Industry<sup>[2]</sup></th>'
            '<th>ICB Subsector<sup>[2]</sup></th></tr>\n' + rows + '</tbody></table>'
            '<h2>Foreign components</h2><table class="wikitable"><tr><th>Ticker</th><th>Country</th></tr>'
            '<tr><td>ASML</td><td>Netherlands</td></tr></table></body></html>')


def _index_page():
    """โครงหน้า Nasdaq-100 (12-2026): เหลือแต่ตารางผลตอบแทนรายปี/สถิติ — ไม่มีรายชื่อแล้ว"""
    rows = "".join(f"<tr><td>{1985 + i}</td><td>{100 + i}.00</td><td>+{i}.0</td><td>{i}%</td></tr>"
                   for i in range(41))
    return ('<html><body><table class="wikitable" id="mwmQ"><tr><th>Year</th><th>Closing level</th>'
            '<th>Change in Index in Points</th><th>Change in Index in %</th></tr>' + rows + '</table></body></html>')


def test_parse_list_page():
    print("\n[parse_nasdaq100_html]")
    got = [s["symbol"] for s in u.parse_nasdaq100_html(_list_page())]
    check(len(got) == 101, f"หน้า list ใหม่ → 101 ตัว (ได้ {len(got)})")
    check(got[:2] == ["AAA", "AAB"], "อ่านคอลัมน์ Ticker ถูก (ไม่ใช่ชื่อบริษัท/ISIN)")
    check("ASML" not in got, "ไม่ปนตาราง foreign เล็ก ๆ")
    check(u.parse_nasdaq100_html(_index_page()) == [], "หน้า Nasdaq-100 ที่ไม่มีรายชื่อ → [] (ไม่หยิบตารางปี/ผลตอบแทนมามั่ว)")


def test_fetch_order_and_fallback():
    print("\n[fetch_nasdaq100 — ลำดับหน้า + สำรอง]")
    list_url, index_url = u.NASDAQ100_URLS
    check("List_of_NASDAQ-100_companies" in list_url, "ลองหน้า List of NASDAQ-100 companies ก่อน")
    orig = u._get
    try:
        calls = []
        pages = {list_url: _list_page(), index_url: _index_page()}
        u._get = lambda url: (calls.append(url), pages[url])[1]
        got = u.fetch_nasdaq100()
        check(len(got) == 101 and calls == [list_url], "หน้า list ใช้ได้ → จบที่หน้าแรก ไม่ยิงหน้าสำรอง")

        def boom(url):
            if url == list_url:
                raise OSError("HTTP 404")
            return _list_page(100)
        u._get = boom
        check(len(u.fetch_nasdaq100()) == 100, "หน้า list พัง → ใช้หน้าสำรองแทน")

        u._get = lambda url: _index_page()
        check(u.fetch_nasdaq100() == [], "ไม่มีหน้าไหนมีรายชื่อ → [] (ให้ _refresh คงไฟล์เดิม)")
    finally:
        u._get = orig


def test_refresh_floor_keeps_old_file():
    print("\n[_refresh — guard จำนวนขั้นต่ำ]")
    orig = u._write
    wrote = []
    try:
        u._write = lambda name, syms: wrote.append((name, len(syms)))
        u._refresh("nasdaq100", lambda: [])
        check(wrote == [], "ได้ 0 ตัว → ไม่เขียนทับไฟล์เดิม")
        u._refresh("nasdaq100", lambda: u.parse_nasdaq100_html(_list_page()))
        check(wrote == [("nasdaq100", 101)], "ได้ 101 ตัว → เขียนไฟล์")
    finally:
        u._write = orig


def main():
    test_parse_list_page()
    test_fetch_order_and_fallback()
    test_refresh_floor_keeps_old_file()
    print(f"\n{'ALL PASS ✅' if _fail == 0 else f'{_fail} FAIL ❌'}")
    sys.exit(1 if _fail else 0)


if __name__ == "__main__":
    main()
