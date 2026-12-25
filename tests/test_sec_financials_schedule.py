#!/usr/bin/env python3
"""ตารางงบ SEC: รอบรายวันต้องเป็น "ย้อน 5 วัน" เสมอ ห้ามกลายเป็นรอบเต็ม ~4,100 หุ้น

กับดัก (12-24): เงื่อนไขเดิม "วันที่ ≤7 = รอบเต็ม" ใช้กับทุก schedule ⇒ แค่เติม cron รายวัน
  ต้นเดือนจะรันเต็มทุกวัน · และข้อความ cron ต้องตรงกันสองที่ (on.schedule กับ DAILY_CRON)

$0 ไม่ต่อเน็ต: ดึง step จริงจาก YAML มารันด้วย bash โดยปลอม `date` กับ `python`
รัน: python tests/test_sec_financials_schedule.py
"""
import os
import re
import subprocess
import tempfile
import textwrap
import unittest
from datetime import date, timedelta
from pathlib import Path

YML = (Path(__file__).resolve().parent.parent / ".github/workflows/daddy-sec-financials.yml").read_text(encoding="utf-8")
CRONS = re.findall(r'^    - cron: "([^"]+)"', YML, re.M)
DAILY = re.search(r'DAILY_CRON: "([^"]+)"', YML).group(1)
WEEKLY = "0 2 * * 0"
STEP = textwrap.dedent(re.search(r"- name: Build SEC financials\n.*?        run: \|\n(.*?)\n\n      - name:", YML, re.S).group(1))


def command(event, cron="", day="24", **inputs):
    """คำสั่ง build_sec_financials.py ที่ step นี้จะรันจริง"""
    def expr(m):
        e = m.group(1).strip()
        if e == "github.event_name":
            return event
        if e == "matrix.shard":
            return "0"
        if "shards" in e:
            return "4" if event == "schedule" or inputs.get("shards") == "4" else "1"
        g = re.fullmatch(r"github\.event\.inputs\.(\w+) \|\| '([^']*)'", e)
        assert g, f"เทสไม่รู้จักนิพจน์นี้: {e}"
        return inputs.get(g[1]) or g[2]
    with tempfile.TemporaryDirectory() as tmp:
        for name, body in (("date", f"echo {day}"), ("python", 'echo "$@"')):
            f = Path(tmp, name)
            f.write_text(f"#!/bin/bash\n{body}\n")
            f.chmod(0o755)
        env = {"PATH": f"{tmp}{os.pathsep}{os.environ['PATH']}", "SCHEDULE_CRON": cron, "DAILY_CRON": DAILY}
        r = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", re.sub(r"\$\{\{(.*?)\}\}", expr, STEP)],
                           env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.split()


class Schedule(unittest.TestCase):
    def days(self, cmd):
        return cmd[cmd.index("--incremental-days") + 1] if "--incremental-days" in cmd else "FULL"

    def test_cron_text_matches_in_both_places(self):
        self.assertEqual(sorted(CRONS), sorted([WEEKLY, DAILY]))

    def test_daily_is_always_a_5_day_window(self):
        for day in ("01", "05", "07", "08", "24"):
            cmd = command("schedule", DAILY, day)
            self.assertEqual(self.days(cmd), "5", f"วันที่ {day}")
            self.assertIn("--no-full-fallback", cmd)
            self.assertNotIn("--compare-fmp", cmd)

    def test_sunday_rereads_a_week_sec_failed_to_publish(self):
        """13 ธ.ค. 2026 รายชื่อ 7–11 ธ.ค. เปิดไม่ได้ทั้งสัปดาห์ — รอบ 20 ธ.ค. ต้องย้อนถึงจันทร์ที่ 7"""
        n = int(self.days(command("schedule", WEEKLY, "20")))
        seen = {date(2026, 12, 20) - timedelta(days=i) for i in range(n)}
        self.assertLessEqual({date(2026, 12, d) for d in range(7, 12)}, seen)

    def test_sunday(self):
        self.assertEqual(self.days(command("schedule", WEEKLY, "06")), "FULL")
        self.assertEqual(self.days(command("schedule", WEEKLY, "20")), "17")
        for day in ("06", "20"):
            cmd = command("schedule", WEEKLY, day)
            self.assertIn("--compare-fmp", cmd)
            self.assertNotIn("--no-full-fallback", cmd)

    def test_manual_run_follows_inputs(self):
        self.assertEqual(self.days(command("workflow_dispatch")), "FULL")
        cmd = command("workflow_dispatch", incremental_days="3", dry_run="true", compare_fmp="false")
        self.assertEqual(self.days(cmd), "3")
        self.assertIn("--dry-run", cmd)
        self.assertNotIn("--compare-fmp", cmd)

    def test_unreadable_index_days_reach_telegram_once(self):
        """งานเขียวแต่รายชื่อหาย ต้องเตือน — จากชุดแรกชุดเดียว"""
        build = YML.split("- name: Build SEC financials\n", 1)[1]
        self.assertTrue(build.startswith("        id: build\n"))
        alert = YML.split("- name: Telegram แจ้งเมื่อเปิดรายชื่อ SEC ไม่ได้หลายวัน\n", 1)[1]
        self.assertIn("matrix.shard == 0 && steps.build.outputs.index_gap != ''", alert.split("\n", 1)[0])
        script = textwrap.dedent(alert.split("        run: |\n", 1)[1])
        with tempfile.TemporaryDirectory() as tmp:
            curl = Path(tmp, "curl")
            curl.write_text('#!/bin/bash\nprintf "%s\\n" "$@"\n')
            curl.chmod(0o755)
            env = {"PATH": f"{tmp}{os.pathsep}{os.environ['PATH']}", "TG_TOKEN": "t", "TG_CHAT": "c",
                   "GAP": "2026-12-07, 2026-12-08, 2026-12-09", "RUN_URL": "https://example.invalid/run"}
            r = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", script], env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("2026-12-07, 2026-12-08, 2026-12-09", r.stdout)
        self.assertIn("\nงบที่ยื่นวันเหล่านั้น", r.stdout)   # ขึ้นบรรทัดใหม่จริง ไม่มีช่องว่างนำหน้า


if __name__ == "__main__":
    unittest.main()
