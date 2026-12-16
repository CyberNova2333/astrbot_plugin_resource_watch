# -*- coding: utf-8 -*-
"""本地配置：**没有默认入口**，其余旋钮才有默认值。"""

import json
import os
import tempfile
import unittest
from unittest.mock import patch

from watch.config import ConfigError, from_file, from_mapping, load

BASE = {"entry_url": "https://api.example.test/path/config.json"}


class LocalConfigTest(unittest.TestCase):
    def test_entry_url_is_required(self):
        """不设默认入口是有意的：默认值会让插件在没配好的机器上「跑起来」，
        群里一片绿而其实什么都没探。"""
        with self.assertRaises(ConfigError):
            from_mapping({})
        with self.assertRaises(ConfigError):
            from_mapping({"entry_url": "不是地址"})

    def test_sessions_accept_a_comma_separated_string(self):
        cfg = from_mapping(dict(BASE, notify={"sessions": "甲, 乙，丙"}))
        self.assertEqual(cfg.notify.sessions, ["甲", "乙", "丙"])

    def test_impossible_alert_window_is_rejected(self):
        with self.assertRaises(ConfigError):
            from_mapping(dict(BASE, alert={"fire_after_failures": 5, "fire_window": 3}))

    def test_defaults_are_monitor_owned_knobs_only(self):
        cfg = from_mapping(BASE)
        self.assertEqual(cfg.schedule.interval_fast_seconds, 300)
        self.assertEqual(cfg.alert.fire_after_failures, 2)
        # 默认状态目录落在 AstrBot 约定的插件数据目录下（迁移与审计要求）。
        self.assertEqual(cfg.runtime.state_dir,
                         "data/plugin_data/astrbot_plugin_resource_watch")
        self.assertEqual(cfg.state_path,
                         os.path.join("data/plugin_data/astrbot_plugin_resource_watch",
                                      "watch-state.json"))
        # 静音命令的管理员开关只在 command 段——alert 段不再有重复的死开关。
        self.assertFalse(hasattr(cfg.alert, "mute_command_admin_only"))
        # 被监控方的阈值一个都不该在这里出现
        self.assertFalse(hasattr(cfg, "min_speed_kbps"))

    def test_comment_fields_in_the_example_are_harmless(self):
        cfg = from_mapping(dict(BASE, comment="样例里的说明字段"))
        self.assertTrue(cfg.entry_url)

    def test_monitor_numeric_knobs_reject_nonfinite_and_unrepresentable_values(self):
        for value_name, value in (("nan", float("nan")), ("inf", float("inf")),
                                  ("negative_inf", -float("inf")), ("huge", 10 ** 10000)):
            for section, key in (("schedule", "interval_fast_seconds"),
                                 ("runtime", "http_timeout_seconds"),
                                 ("alert", "remind_every_hours")):
                with self.subTest(value=value_name, section=section):
                    with self.assertRaises(ConfigError):
                        from_mapping(dict(BASE, **{section: {key: value}}))

    def test_wrong_type_monitor_knobs_keep_existing_defaults(self):
        cfg = from_mapping(dict(BASE, schedule={"interval_fast_seconds": "稍后"},
                                runtime={"http_timeout_seconds": {}}))
        self.assertEqual(cfg.schedule.interval_fast_seconds, 300)
        self.assertEqual(cfg.runtime.http_timeout_seconds, 30)

    def test_url_parser_errors_are_configuration_errors(self):
        for url in ("https://[broken.example.test/", "https://a.example.test:wrong/",
                    "https://a.example.test:99999/", "https://:443/",
                    "https://a.example.test/a b"):
            with self.subTest(url=url), self.assertRaises(ConfigError):
                from_mapping({"entry_url": url})
        # 带凭证的地址在请求层必被拒——加载期就报清楚，别让它变成一条查不完的 P0。
        # 敌意样本现场拼装：守卫禁止源码里出现凭证形态的完整 URL。
        hostile_entry = "https://" + "user" + ":pass" + "@api.example.test/lines.json"
        with self.assertRaises(ConfigError):
            from_mapping({"entry_url": hostile_entry})

    def test_runtime_strings_reject_control_characters_and_escapes(self):
        for rt in ({"user_agent": "watch\r\nX: 1"}, {"state_dir": "da\nta"},
                   {"state_dir": "data/../etc"}):
            with self.subTest(rt=rt), self.assertRaises(ConfigError):
                from_mapping(dict(BASE, runtime=rt))


class SourceShapeTest(unittest.TestCase):
    def test_endpoint_and_legacy_single_url_forms_remain_compatible(self):
        endpoint = from_mapping({"source": {"type": "endpoint", "urls": BASE["entry_url"]}})
        self.assertEqual(endpoint.entry_urls, [BASE["entry_url"]])
        legacy = from_mapping(dict(BASE, entry_urls="https://backup.example.test/config.json"))
        self.assertEqual(len(legacy.entry_urls), 2)
        self.assertEqual(legacy.entry_url, BASE["entry_url"])

    def test_webui_lines_and_static_numeric_strings_remain_compatible(self):
        cfg = from_mapping({"mirrors": ["甲=https://a.example.test/", "https://b.example.test/"],
                            "version_files": ["version.json"],
                            "packages": {"version.json": "package.zip"}})
        self.assertEqual(cfg.source["mirrors"][0]["name"], "甲")
        self.assertEqual(cfg.source["version_files"], ["version.json"])
        cfg = from_mapping({"source": {"type": "mirrors", "mirrors": [
            {"name": "甲", "base": "https://a.example.test/", "weight": "3",
             "chunks": "2", "enabled": False}]}})
        mirror = cfg.source["mirrors"][0]
        self.assertEqual((mirror["weight"], mirror["chunks"], mirror["enabled"]), (3, 2, False))
        self.assertEqual(cfg.source["version_files"], [])
        self.assertEqual(cfg.source["packages"], {})

    def test_invalid_source_containers_fail_explicitly(self):
        sources = [42, {"type": []}, {"type": "endpoint", "urls": 42},
                   {"type": "endpoint", "urls": [42]},
                   {"type": "mirrors", "mirrors": 42},
                   {"type": "mirrors", "mirrors": ["https://a.example.test/"]}]
        for source in sources:
            with self.subTest(source=source), self.assertRaises(ConfigError):
                from_mapping({"source": source})
        for key in ("entry_url", "entry_urls", "mirrors"):
            with self.subTest(key=key), self.assertRaises(ConfigError):
                from_mapping(dict(BASE, **{key: 42}))

    def test_invalid_mirror_field_types_fail_without_coercion(self):
        for key, value in (("enabled", "false"), ("weight", "heavy"),
                           ("chunks", []), ("weight", True), ("chunks", 1.5),
                           ("weight", float("inf")), ("chunks", -1), ("name", 42),
                           ("base", "https://[broken.example.test/")):
            mirror = {"name": "甲", "base": "https://a.example.test/"}
            mirror[key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ConfigError):
                from_mapping({"source": {"type": "mirrors", "mirrors": [mirror]}})

    def test_version_files_and_packages_are_not_reinterpreted_as_other_shapes(self):
        # 统一契约：两种写法（source 对象 / 面板扁平字段）都接受映射与行格式；
        # 仍然拒绝的是「别的形状」——非字符串键值、非字符串数组元素。
        for key, value in (("version_files", "version.json"), ("version_files", [42]),
                           ("packages", 42), ("packages", [42]),
                           ("packages", {"version.json": 42}),
                           ("packages", ["=hotfix.txt"])):
            source = {"type": "mirrors", "mirrors": [{"base": "https://a.example.test/"}],
                      "version_files": ["version.json"], key: value}
            with self.subTest(key=key, value=value), self.assertRaises(ConfigError):
                from_mapping({"source": source})

    def test_source_object_accepts_the_same_package_line_format(self):
        """把面板配置原样搬进本地 JSON source 对象，行为应当一致，不再一活一死。"""
        cfg = from_mapping({"source": {"type": "mirrors",
                                       "mirrors": [{"base": "https://a.example.test/"}],
                                       "version_files": ["version.json"],
                                       "packages": ["version.json = hotfix.txt"]}})
        self.assertEqual(cfg.source["packages"], {"version.json": "hotfix.txt"})
        empty = from_mapping({"source": {"type": "mirrors",
                                         "mirrors": [{"base": "https://a.example.test/"}],
                                         "version_files": ["version.json"],
                                         "packages": []}})
        self.assertEqual(empty.source["packages"], {})

    def test_packages_not_declared_in_version_files_fail_loudly(self):
        """配错对的包名是「永远不可达的整包核对」，加载期就要喊出来。"""
        for packages in ({"meta.json": "hot.zip"}, ["meta.json=hot.zip"]):
            with self.subTest(packages=packages), self.assertRaises(ConfigError):
                from_mapping({"mirrors": ["https://a.example.test/"],
                              "version_files": ["version.json"], "packages": packages})

    def test_webui_package_lines_build_the_same_mapping_as_dict_form(self):
        names = ["version.json", "meta.json"]
        lines = from_mapping({"mirrors": ["https://a.example.test/"],
                              "version_files": names,
                              "packages": ["version.json=hotfix.txt",
                                           "meta.json = package.zip", ""]})
        self.assertEqual(lines.source["packages"],
                         {"version.json": "hotfix.txt", "meta.json": "package.zip"})
        as_dict = from_mapping({"mirrors": ["https://a.example.test/"],
                                "version_files": names,
                                "packages": {"version.json": "hotfix.txt",
                                             "meta.json": "package.zip"}})
        self.assertEqual(as_dict.source["packages"], lines.source["packages"])
        empty = from_mapping({"mirrors": ["https://a.example.test/"],
                              "version_files": names, "packages": []})
        self.assertEqual(empty.source["packages"], {})

    def test_webui_package_lines_reject_ambiguous_or_malformed_input(self):
        for value in (42, [42], ["hotfix.txt"], ["=hotfix.txt"], ["version.json="],
                     ["version.json=hotfix.txt", "version.json=package.zip"],
                     {"version.json": 42}, {"version.json": ""},
                     {"version.json": "a.zip", " version.json ": "b.zip"}):
            with self.subTest(value=value), self.assertRaises(ConfigError):
                from_mapping({"mirrors": ["https://a.example.test/"],
                              "version_files": ["version.json"], "packages": value})


class FallbackTest(unittest.TestCase):
    def test_malformed_webui_input_falls_back_to_local_file(self):
        invalid = [{"entry_url": "https://[broken.example.test/"},
                   {"source": {"type": "endpoint", "urls": 42}},
                   dict(BASE, runtime={"http_timeout_seconds": float("inf")}),
                   dict(BASE, schedule={"interval_fast_seconds": float("nan")}),
                   {"source": {"type": "mirrors", "mirrors": [
                       {"base": "https://a.example.test/", "enabled": "false"}]}}]
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "config.json")
            with open(path, "w", encoding="utf-8") as output:
                json.dump(BASE, output)
            for index, data in enumerate(invalid):
                with self.subTest(case=index):
                    self.assertEqual(load(data, path).entry_url, BASE["entry_url"])

    def test_local_file_io_failure_is_a_configuration_error(self):
        for error in (PermissionError("不可读"), FileNotFoundError("不存在"), OSError("读取失败")):
            with self.subTest(error=type(error).__name__):
                with patch("builtins.open", side_effect=error), self.assertRaises(ConfigError):
                    from_file("config.json")

    def test_invalid_json_remains_a_configuration_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "config.json")
            with open(path, "w", encoding="utf-8") as output:
                output.write("{")
            with self.assertRaises(ConfigError):
                from_file(path)


if __name__ == "__main__":
    unittest.main()
