import json
import os
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta

import stale_check

NOW = datetime(2026, 11, 19, 18, 0, 0)


class StaleCheckTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.data_dir = os.path.join(self.root, "data")
        self.state_path = os.path.join(self.root, "stale_alert.json")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _write_source(self, name, pub_dates, wrap=True):
        os.makedirs(os.path.join(self.data_dir, name), exist_ok=True)
        items = [{"title": "t", "pub_date": d} for d in pub_dates]
        payload = {"data": items} if wrap else items
        with open(os.path.join(self.data_dir, name, "list.json"), "w") as f:
            json.dump(payload, f)

    def _hours_ago(self, hours):
        return (NOW - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")

    def test_reports_sources_without_recent_posts(self):
        self._write_source("fresh", [self._hours_ago(1)])
        self._write_source("stale", [self._hours_ago(100), self._hours_ago(200)])

        stale = stale_check.find_stale_sources(self.data_dir, NOW, frozenset())

        self.assertEqual([name for name, _ in stale], ["stale"])

    def test_uses_newest_post_regardless_of_order(self):
        self._write_source("mixed", [self._hours_ago(200), self._hours_ago(2)])

        self.assertEqual(stale_check.find_stale_sources(self.data_dir, NOW, frozenset()), [])

    def test_skips_ignored_and_undatable_sources(self):
        self._write_source("disabled", [self._hours_ago(500)])
        self._write_source("no_dates", [])
        self._write_source("bare_list", [self._hours_ago(500)], wrap=False)
        os.makedirs(os.path.join(self.data_dir, "broken"))
        with open(os.path.join(self.data_dir, "broken", "list.json"), "w") as f:
            f.write("{not json")

        stale = stale_check.find_stale_sources(
            self.data_dir, NOW, frozenset({"disabled"})
        )

        self.assertEqual([name for name, _ in stale], ["bare_list"])

    def test_report_is_rate_limited(self):
        self._write_source("stale", [self._hours_ago(100)])

        first = stale_check.build_report(self.data_dir, self.state_path, NOW)
        second = stale_check.build_report(
            self.data_dir, self.state_path, NOW + timedelta(hours=1)
        )
        later = stale_check.build_report(
            self.data_dir, self.state_path, NOW + timedelta(hours=25)
        )

        self.assertIn("stale", first)
        self.assertIsNone(second)
        self.assertIn("stale", later)

    def test_alert_state_uses_real_epoch_of_local_time(self):
        """now 是北京时间的 naive datetime，落盘的时间戳不能随机器时区漂移"""
        self._write_source("stale", [self._hours_ago(100)])

        stale_check.build_report(self.data_dir, self.state_path, NOW)

        with open(self.state_path) as f:
            last_alert = json.load(f)["last_alert"]
        expected = NOW.replace(tzinfo=stale_check.LOCAL_TZ).timestamp()
        self.assertEqual(last_alert, expected)

    def test_no_report_and_no_state_write_when_all_fresh(self):
        self._write_source("fresh", [self._hours_ago(1)])

        self.assertIsNone(stale_check.build_report(self.data_dir, self.state_path, NOW))
        self.assertFalse(os.path.exists(self.state_path))


    def test_skips_sources_whose_script_is_disabled(self):
        scripts_dir = os.path.join(self.root, "scripts")
        os.makedirs(os.path.join(scripts_dir, "disabled"))
        with open(os.path.join(scripts_dir, "disabled", "gone.py"), "w") as f:
            f.write('filename = "./news/data/gone/list.json"\n')
        # 停用脚本与在役脚本写同一个目录时，仍要检查
        with open(os.path.join(scripts_dir, "disabled", "shared_old.py"), "w") as f:
            f.write('filename = "./news/data/shared/list.json"\n')
        with open(os.path.join(scripts_dir, "shared_new.py"), "w") as f:
            f.write('filename = "./news/data/shared/list.json"\n')
        self._write_source("gone", [self._hours_ago(100)])
        self._write_source("shared", [self._hours_ago(100)])

        self.assertEqual(stale_check.disabled_sources(scripts_dir), frozenset({"gone"}))
        report = stale_check.build_report(
            self.data_dir, self.state_path, NOW, scripts_dir=scripts_dir
        )
        self.assertIn("- shared：", report)
        self.assertNotIn("gone", report)

if __name__ == "__main__":
    unittest.main()
