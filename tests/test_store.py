"""保存失败必须保留上一份可恢复状态，不能被当作通知已落盘。"""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from watch import store


class StoreTests(unittest.TestCase):
    def test_flush_failure_preserves_previous_state(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "state.json")
            original = {"outbox": [{"text": "待发送"}]}
            self.assertIsNone(store.save_json(path, original))
            with patch.object(store.os, "fsync", side_effect=OSError("磁盘写入失败")):
                self.assertIsNotNone(store.save_json(path, {"outbox": []}))
            self.assertEqual(store.load_json(path), original)
            self.assertIsNone(store.save_json(path, {"outbox": []}))
            self.assertEqual(store.load_json(path), {"outbox": []})

    def test_hostile_or_corrupt_state_file_is_treated_as_fresh(self):
        """深嵌套的敌意/损坏 JSON 抛 RecursionError——同样属于「坏了就当没有」。"""
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "state.json")
            Path(path).write_text("[" * 200000 + "]" * 200000, encoding="utf-8")
            self.assertIsNone(store.load_json(path))

    def test_atomic_write_does_not_follow_preplanted_symlink(self):
        """独占创建：同目录里预置的软链不该把状态写穿到目标文件。"""
        with tempfile.TemporaryDirectory() as directory:
            target = str(Path(directory) / "victim.txt")
            Path(target).write_text("原始内容", encoding="utf-8")
            path = str(Path(directory) / "state.json")
            # 旧实现写 path + ".tmp"——预置该名字的软链即可引走写入。
            os.symlink(target, path + ".tmp")
            self.assertIsNone(store.save_json(path, {"outbox": []}))
            self.assertEqual(store.load_json(path), {"outbox": []})
            self.assertEqual(Path(target).read_text(encoding="utf-8"), "原始内容")

    def test_unencodable_state_returns_error_instead_of_raising(self):
        """孤立代理字符写不进 UTF-8：必须回到「保存失败」契约而不是抛穿。"""
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "state.json")
            self.assertIsNotNone(store.save_json(path, {"text": "\ud800"}))
            self.assertIsNone(store.load_json(path))
            self.assertIsNotNone(store.save_text(path, "\ud800"))
