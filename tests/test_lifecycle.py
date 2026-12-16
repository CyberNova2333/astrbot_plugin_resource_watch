"""生命周期回归：同实例重启、双慢轮派发与停机收尾，全部用替身驱动。"""

import asyncio
import tempfile
import types
import unittest
from unittest.mock import AsyncMock, patch

from tests.astrbot_stub import load_plugin
from tests.test_runner import cfg, healthy_client
from watch import commands
from watch.runner import CycleOutcome, Monitor
from watch.sources import Discovered

glue = load_plugin()


class _StubHttpClient:
    """替掉依赖 aiohttp 的真实客户端；探针异常由调度层 fail-open 兜住。"""

    def __init__(self, **kwargs):
        pass

    async def close(self):
        pass


class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        platform = types.SimpleNamespace(
            meta=lambda: types.SimpleNamespace(name="aiocqhttp"))
        self.context = types.SimpleNamespace(
            send_message=AsyncMock(return_value=True),
            get_platform_inst=lambda platform_id: platform)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def make_plugin(self, raw=None):
        plugin = glue.ResourceWatch(self.context)
        plugin._raw_config = raw or {
            "mirrors": ["甲=https://a.example.test/"],
            "notify": {"sessions": []},
            "runtime": {"state_dir": self.temp.name},
            "schedule": {"interval_fast_seconds": 30, "interval_slow_seconds": 60},
        }
        return plugin

    async def test_reinitialize_on_the_same_instance_runs_again(self):
        """terminate 只置位不复位：同实例二次 initialize 必须重建停止位。"""
        with patch.object(glue, "AiohttpClient", _StubHttpClient):
            plugin = self.make_plugin()
            await plugin.initialize()
            self.assertIsNotNone(plugin._task)
            self.assertFalse(plugin._stop.is_set())
            await plugin.terminate()
            self.assertTrue(plugin._stop.is_set())
            await plugin.initialize()
            try:
                self.assertFalse(plugin._stop.is_set(),
                                 "二次启动后停止位必须复位，否则两个循环首轮即退出")
                self.assertIsNotNone(plugin._task)
            finally:
                await plugin.terminate()

    async def test_loop_does_not_dispatch_slow_while_manual_slow_round_runs(self):
        """手动慢轮持有 _slow_lock（不登记 _slow_task）：后台派发必须同时看锁。

        回归的是「派发只看 _slow_task」的旧实现——那种实现会在手动慢轮进行中
        再派一整轮慢周期，把版本 json/TLS/整包全部重复执行一遍。
        """
        plugin = self.make_plugin()
        plugin.cfg = cfg(runtime={"state_dir": self.temp.name},
                         schedule={"interval_fast_seconds": 30,
                                   "interval_slow_seconds": 60})
        disc = Discovered(mirrors=[], version_files=[], packages={})
        outcome = CycleOutcome(results=[], messages=[], config=disc)
        plugin.monitor = types.SimpleNamespace(
            run_cycle=AsyncMock(return_value=outcome),
            run_slow_cycle=AsyncMock(return_value=outcome),
            hot_failures={"甲|hot.zip": 1.0},
            snapshot=lambda: {"version": 1})
        plugin._queue_messages([])

        async with plugin._slow_lock:                    # 模拟手动慢轮进行中
            loop = asyncio.create_task(plugin._loop())
            try:
                for _ in range(60):
                    if plugin.monitor.run_cycle.await_count >= 1:
                        break
                    await asyncio.sleep(0.05)
                self.assertTrue(plugin.monitor.run_cycle.await_count >= 1)
                self.assertIsNone(plugin._slow_task,
                                  "手动慢轮进行中不得派发后台慢任务")
            finally:
                plugin._stop.set()
                await asyncio.wait_for(loop, 10.0)

        # 对照：没有锁被持有时，同一轮会派发后台慢任务（证明测试真的走到了
        # 派发分支，而不是被其它条件挡住）。
        plugin2 = self.make_plugin()
        plugin2.cfg = plugin.cfg
        plugin2.monitor = types.SimpleNamespace(
            run_cycle=AsyncMock(return_value=outcome),
            run_slow_cycle=AsyncMock(return_value=outcome),
            hot_failures={"甲|hot.zip": 1.0},
            snapshot=lambda: {"version": 1})
        loop2 = asyncio.create_task(plugin2._loop())
        try:
            for _ in range(50):
                if plugin2._slow_task is not None:
                    break
                await asyncio.sleep(0.05)
            self.assertIsNotNone(plugin2._slow_task, "空闲时应当派发后台慢任务")
        finally:
            plugin2._stop.set()
            await asyncio.wait_for(loop2, 10.0)


if __name__ == "__main__":
    unittest.main()
