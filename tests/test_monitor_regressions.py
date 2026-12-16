"""监控编排的行为回归；所有线路与证书响应均在本地构造。"""

import asyncio
import copy
import hashlib
import json
import unittest
from unittest.mock import AsyncMock, patch

from tests.test_runner import A, B, CHUNK, ENTRY_URL, ONLINE_CONFIG, cfg, healthy_client
from tests.fakes import FakeClient, manifest_for
from watch.discovery import parse_manifest
from watch.models import ProbeResult, Severity
from watch.runner import Monitor, _majority_manifest
from watch.sources import Discovered, PROBE_SOURCE


class MonitorRegressions(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tls = patch("watch.probes.probe_tls_expiry", new=AsyncMock(
            return_value=ProbeResult(True, "证书有效期", "测试证书", "正常")))
        tls.start()
        self.addCleanup(tls.stop)

    async def test_bad_config_is_not_promoted_before_confirmation(self):
        monitor = Monitor(cfg(alert={"fire_after_failures": 2, "fire_window": 3,
                                     "recover_after_successes": 1}), healthy_client())
        await monitor.run_cycle(now=1000)
        accepted = copy.deepcopy(monitor.last_good_snapshot)
        changed = copy.deepcopy(ONLINE_CONFIG)
        changed["mirrors"][1]["enabled"] = False
        changed.pop("settings")
        changed["client"]["version"] = "1.0.1"
        monitor.client.json(ENTRY_URL, changed)
        self.assertEqual((await monitor.run_cycle(now=1300)).messages, [])
        outcome = await monitor.run_cycle(now=1600)
        text = "\n".join(outcome.messages)
        self.assertIn("线路表突变", text)
        self.assertIn("阈值段消失", text)
        self.assertEqual(monitor.last_good_snapshot, accepted)
        monitor.client.json(ENTRY_URL, ONLINE_CONFIG)
        self.assertIn("恢复", "\n".join((await monitor.run_cycle(now=1900)).messages))

    async def test_stale_private_targets_are_filtered_again(self):
        monitor = Monitor(cfg(), FakeClient().fail(ENTRY_URL))
        monitor.last_good_at = 1000
        monitor.last_good_snapshot = {"mirrors": [{"name": "旧线路", "base": "http://127.0.0.1/"}]}
        await monitor.run_cycle(now=1300)
        self.assertEqual([url for kind, url, _ in monitor.client.calls], [ENTRY_URL])

    async def test_fast_state_advances_before_slow_download_completes(self):
        monitor = Monitor(cfg(), healthy_client())
        monitor.client.raw(A + "manifest.json", b"", status=502)
        started, finish = asyncio.Event(), asyncio.Event()

        async def slow(*args):
            started.set()
            await finish.wait()
            return []

        with patch.object(monitor, "_slow_round", side_effect=slow):
            task = asyncio.create_task(monitor.run_cycle(slow=True, now=1000))
            await started.wait()
            self.assertTrue(monitor.state.firing())
            finish.set()
            await task

    async def test_tls_does_not_depend_on_version_files(self):
        monitor = Monitor(cfg(), healthy_client())
        good = ProbeResult(True, "证书有效期", "线路", "正常")
        with patch("watch.probes.probe_tls_expiry", new=AsyncMock(return_value=good)) as tls:
            await monitor.run_cycle(slow=True, now=100000)
            self.assertEqual(tls.await_count, 2)

    async def test_tls_uses_configured_https_port_and_skips_plain_http(self):
        monitor = Monitor(cfg(), healthy_client())
        disc = Discovered.from_snapshot({"mirrors": [
            {"name": "甲", "base": "https://a.example.test:8443/"},
            {"name": "乙", "base": "http://b.example.test/"}]})
        monitor.last_discovered = disc
        with patch("watch.probes.probe_tls_expiry", new=AsyncMock(
                return_value=ProbeResult(True, "证书有效期", "测试证书", "正常"))) as tls:
            await monitor.run_slow_cycle(disc, now=1000)
            tls.assert_awaited_once_with("a.example.test", 8443, now=1000)

    async def test_unknown_chunk_is_not_recorded_as_verified(self):
        monitor = Monitor(cfg(), healthy_client())
        with patch("watch.probes.probe_chunk", new=AsyncMock(return_value=[
                ProbeResult(True, "块内容校验", "甲", "超过本地上限", unknown=True)])):
            out = await monitor.run_cycle(now=1000)
        self.assertEqual(out.coverage.verified, 0)

    async def test_failed_package_confirms_on_fast_interval(self):
        monitor = Monitor(cfg(alert={"fire_after_failures": 2, "fire_window": 3}), healthy_client())
        data = copy.deepcopy(ONLINE_CONFIG)
        data["watch"] = {"version_files": ["version_a.json"],
                         "packages": {"version_a.json": "hot.zip"}}
        monitor.client.json(ENTRY_URL, data)
        for base in (A, B):
            monitor.client.json(base + "version_a.json", {"version": 7, "size": 16, "md5": "a" * 32})
            monitor.client.digest_result(base + "hot.zip", b"bad")
        first = await monitor.run_cycle(slow=True, now=1000)
        self.assertFalse(first.messages)
        self.assertTrue(monitor.hot_failures)
        second = await monitor.run_cycle(slow=True, now=1300)
        self.assertTrue(second.messages)
        self.assertEqual(len([c for c in monitor.client.calls if c[0] == "digest"]), 4)

    async def test_package_recovery_confirms_before_six_hour_interval(self):
        monitor = Monitor(cfg(alert={"fire_after_failures": 2, "fire_window": 3,
                                     "recover_after_successes": 2}), healthy_client())
        data = copy.deepcopy(ONLINE_CONFIG)
        data["watch"] = {"version_files": ["version_a.json"],
                         "packages": {"version_a.json": "hot.zip"}}
        monitor.client.json(ENTRY_URL, data)
        body = b"a" * 16
        for base in (A, B):
            monitor.client.json(base + "version_a.json",
                                {"version": 7, "size": len(body),
                                 "md5": hashlib.md5(body).hexdigest()})
            monitor.client.digest_result(base + "hot.zip", b"bad")
        await monitor.run_cycle(slow=True, now=1000)
        await monitor.run_cycle(slow=True, now=1300)
        for base in (A, B):
            monitor.client.digest_result(base + "hot.zip", body)
        first_good = await monitor.run_cycle(slow=True, now=1600)
        self.assertFalse(first_good.messages)
        self.assertTrue(monitor.hot_failures)
        second_good = await monitor.run_cycle(slow=True, now=1900)
        self.assertIn("恢复", "\n".join(second_good.messages))
        self.assertFalse(monitor.hot_failures)
        self.assertEqual(len([c for c in monitor.client.calls if c[0] == "digest"]), 8)

    async def test_persistently_bad_package_retries_back_off(self):
        """头两次坏包确认走快周期（恢复语义依赖它），之后指数退避不再每轮全量下。"""
        monitor = Monitor(cfg(alert={"fire_after_failures": 2, "fire_window": 3}), healthy_client())
        data = copy.deepcopy(ONLINE_CONFIG)
        data["watch"] = {"version_files": ["version_a.json"],
                         "packages": {"version_a.json": "hot.zip"}}
        monitor.client.json(ENTRY_URL, data)
        for base in (A, B):
            monitor.client.json(base + "version_a.json",
                                {"version": 7, "size": 16, "md5": "a" * 32})
            monitor.client.digest_result(base + "hot.zip", b"bad")
        digests = lambda: len([c for c in monitor.client.calls if c[0] == "digest"])
        await monitor.run_cycle(slow=True, now=1000)     # 失败 #1
        await monitor.run_cycle(slow=True, now=1300)     # 失败 #2（基准节奏）
        await monitor.run_cycle(slow=True, now=1600)     # 失败 #3（基准节奏）
        self.assertEqual(digests(), 6)
        await monitor.run_cycle(slow=True, now=1900)     # 退避 600s：本轮不重试
        self.assertEqual(digests(), 6)
        await monitor.run_cycle(slow=True, now=2200)     # 600s 到点：失败 #4
        self.assertEqual(digests(), 8)
        self.assertGreaterEqual(monitor.hot_retries["线路甲|hot.zip"], 4)

    async def test_malformed_persisted_fields_do_not_prevent_cycle(self):
        monitor = Monitor(cfg(), healthy_client())
        monitor.restore({"muted_until": "bad", "rotation": {"seen": {"x": []}},
                         "ticker": {"x": {}}, "last_good_config": {"mirrors": 42},
                         "last_good_at": "nan", "last_versions": {"x": "9" * 5000},
                         "hot_failures": {"x": "bad"}})
        self.assertEqual((await monitor.run_cycle(now=1000)).messages, [])

    def test_majority_uses_all_hashes_and_ties_have_no_reference(self):
        old, _ = parse_manifest(json.dumps(manifest_for("part.bin", [b"a", b"b"])).encode())
        new, _ = parse_manifest(json.dumps(manifest_for("part.bin", [b"a", b"c"])).encode())
        self.assertEqual(_majority_manifest({"甲": old, "乙": new, "丙": new}), new)
        self.assertEqual(_majority_manifest({"甲": old, "乙": new}), {})

    def test_all_down_ping_occurs_only_on_transition(self):
        monitor = Monitor(cfg(), healthy_client())
        monitor.last_mirror_names = ["甲", "乙"]
        source = ProbeResult(True, PROBE_SOURCE, "配置源", "正常")

        def bad(mirror, block):
            return ProbeResult(False, "块内容校验", "%s#part[%d]" % (mirror, block),
                               "错误", extra={"mirror": mirror})

        first = monitor._notify([bad("甲", 0), bad("乙", 0)], enabled_mirrors=2,
                                now=1000, entry_result=source)
        self.assertTrue(first[0].at_all)
        second = monitor._notify([bad("甲", 1)], enabled_mirrors=2,
                                 now=1300, entry_result=source)
        self.assertIn("P0", second[0])
        self.assertFalse(second[0].at_all)
        saved = monitor.snapshot()
        restarted = Monitor(cfg(), healthy_client())
        restarted.restore(saved)
        restarted.last_mirror_names = ["甲", "乙"]
        third = restarted._notify([bad("乙", 1)], enabled_mirrors=2,
                                   now=1600, entry_result=source)
        self.assertFalse(third[0].at_all)

    async def test_changing_target_retires_old_fault_and_coverage(self):
        monitor = Monitor(cfg(), healthy_client())
        monitor.client.raw(A + "manifest.json", b"", status=502)
        await monitor.run_cycle(now=1000)
        self.assertTrue(monitor.state.firing())
        changed = copy.deepcopy(ONLINE_CONFIG)
        changed["mirrors"][0]["base"] = "https://replacement.example.test/"
        monitor._sync_targets(Discovered.from_snapshot(changed))
        self.assertFalse([e for e in monitor.state.firing()
                          if (e.result or {}).get("extra", {}).get("mirror") == "线路甲"])
        self.assertEqual(monitor.rotation.seen, {})

    async def test_retired_target_only_drops_its_own_coverage(self):
        """换址只退休自己的覆盖记录：未换址线路的 7 天覆盖不得被整体清零。"""
        monitor = Monitor(cfg(), healthy_client())
        monitor._sync_targets(Discovered.from_snapshot(ONLINE_CONFIG))
        old_token = monitor.rotation.token("f.bin", 0, mirror="线路甲")
        keep_token = monitor.rotation.token("f.bin", 0, mirror="线路乙")
        monitor.rotation.seen[old_token] = 1000.0
        monitor.rotation.seen[keep_token] = 1000.0
        changed = copy.deepcopy(ONLINE_CONFIG)
        changed["mirrors"][0]["base"] = "https://replacement.example.test/"
        monitor._sync_targets(Discovered.from_snapshot(changed))
        self.assertIn(keep_token, monitor.rotation.seen)
        self.assertNotIn(old_token, monitor.rotation.seen)

    async def test_hostile_manifest_entry_name_is_skipped_not_fatal(self):
        """清单键里的 ?/#/.. 不能把整轮巡检带崩、把游标钉死在同一块上。

        回归：url_for 的校验曾只在探针 try 块外抛出——一个敌意（或 Windows
        风格 `dir\\x`）条目名会让 run_cycle 每轮抛异常、告警全盲。
        """
        monitor = Monitor(cfg(), healthy_client())
        raw = {}
        raw.update(manifest_for("pack.zip", [CHUNK]))
        raw.update(manifest_for("evil?x=1", [CHUNK]))
        raw.update(manifest_for("..\\up.bin", [CHUNK]))
        for base in (A, B):
            monitor.client.json(base + "manifest.json", raw)
        outcome = await monitor.run_cycle(now=1000)
        # 坏条目被响亮报出（清单探针带 skipped），其余条目照常探测。
        manifest_results = [r for r in outcome.results if r.probe == "清单可达性"]
        self.assertTrue(manifest_results)
        self.assertTrue(all("坏条目被跳过" in r.detail for r in manifest_results),
                        [r.detail for r in manifest_results])
        self.assertTrue(monitor.last_results, "整轮结果不能因一个坏条目全部作废")
        healthy = [r for r in outcome.results if r.probe == "块内容校验"]
        self.assertTrue(healthy, "合法条目仍应进入块校验")

    async def test_retired_target_tls_state_and_result_cleaned(self):
        """TLS 结果按 (host, port) 记账、不带 mirror：退役线路独占的端点也要清。"""
        monitor = Monitor(cfg(), healthy_client())
        monitor._sync_targets(Discovered.from_snapshot(ONLINE_CONFIG))
        tls_fail = ProbeResult(False, "证书有效期", "a.example.test", "证书还剩 2 天",
                               severity=Severity.P0)
        keep_ok = ProbeResult(True, "证书有效期", "b.example.test", "证书还剩 80 天")
        monitor._notify([tls_fail], enabled_mirrors=2, now=1000,
                        entry_result=ProbeResult(True, "配置源可达性", "配置源", "OK", unknown=True))
        monitor.last_results = [tls_fail, keep_ok]
        monitor.ticker.last["tls|a.example.test|443"] = 1000.0
        monitor.ticker.last["tls|b.example.test|443"] = 1000.0
        changed = copy.deepcopy(ONLINE_CONFIG)
        changed["mirrors"][0]["base"] = "https://replacement.example.test/"
        monitor._sync_targets(Discovered.from_snapshot(changed))
        self.assertNotIn("证书有效期|a.example.test", monitor.state.entries)
        self.assertNotIn("tls|a.example.test|443", monitor.ticker.last)
        self.assertEqual([r.target for r in monitor.last_results], ["b.example.test"])
        self.assertIn("tls|b.example.test|443", monitor.ticker.last)   # 未换址端点保留

    async def test_static_mirrors_alert_has_no_misleading_upstream_line(self):
        """静态 mirrors 源没有上游单点：告警不该渲染「上游配置源：同样失败」。"""
        from watch.config import from_mapping
        monitor = Monitor(from_mapping({"mirrors": ["甲=https://a.example.test/"],
                                        "notify": {"sessions": ["群甲"]},
                                        "alert": {"fire_after_failures": 1, "fire_window": 1,
                                                  "recover_after_successes": 1}}),
                          healthy_client())
        monitor.client.raw("https://a.example.test/manifest.json", b"", status=502)
        out = await monitor.run_cycle(now=1000)
        self.assertTrue(out.messages)
        for msg in out.messages:
            self.assertNotIn("上游配置源", msg)
