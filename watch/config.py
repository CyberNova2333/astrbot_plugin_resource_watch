# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-only
# This file is part of AstrBot Resource Monitor and is licensed under GNU LGPLv3 only (see LICENSE and licenses/GPL-3.0.txt).
"""本地配置：**只给一个入口**，其余一律运行时从线上取（CLAUDE.md 铁律 1/2）。

这一层允许有默认值，但只限**监控自己的**旋钮（探针间隔、连报几次才告警）。
被监控方那边已经有一份的东西（线路表、超时、最低速率、换线判据）在这里一个
都不放——放了就是第二份判据，会漂移。

配置可以来自两处，形状一样：

  · AstrBot 插件配置（WebUI 表单，见 _conf_schema.json）；
  · 本地 JSON 文件（config.json，已被 .gitignore 挡住；样例见 config.example.json）。

示例地址一律 `https://api.example.test/…`——保留域名，永远不会解析到真东西。
"""

from __future__ import annotations

import json
import math
import os
import sys
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from urllib.parse import urlparse

from .discovery import ContentError, parse_mirrors


class ConfigError(ValueError):
    """配置不可用。**不给兜底值**——没有入口就没得探，这一条要让人看见。"""


@dataclass
class NotifyConfig:
    sessions: List[str] = field(default_factory=list)
    at_all_on_p0: bool = True
    prefix: str = ""


@dataclass
class ScheduleConfig:
    interval_fast_seconds: int = 300      # P0 探针
    interval_slow_seconds: int = 3600     # P1 探针
    chunk_probes_per_cycle: int = 1       # 每轮验几个块
    # 热更包整包核对：包不小（数百 MB 量级），所以默认**只在版本号变化时**做，
    # 另加一道最小间隔兜底。按轮跑会把带宽烧在一件几天才变一次的事情上。
    hot_package_min_interval_seconds: int = 21600   # 6 小时
    hot_package_on_version_change: bool = True


@dataclass
class AlertConfig:
    # 「三轮里坏两轮」才报。网络抖动是常态，一次超时就 @ 全体，两天之后
    # 就没人看群了（CLAUDE.md 铁律 6）。
    fire_after_failures: int = 2
    fire_window: int = 3
    recover_after_successes: int = 2
    remind_every_hours: float = 6.0


@dataclass
class DegradedConfig:
    """入口挂了以后怎么办。

    入口是整条链的单点：它一挂，监控既不知道有哪几条线路，也不知道按什么判。
    但**「不知道」不等于「什么都别做」**——那恰恰是最需要信息的时刻。所以：

      · 备用入口（同一份配置的另一个出口）用来区分两种完全不同的故障：
        「配置内容被人改坏了」和「这个出口/域名挂了」，处置方式一个是回滚、
        一个是找托管方；
      · 上一次拉到的好配置留一份**只用来继续探**，不用来判绿——用旧线路表
        探出来的结论一律标成「仅供参考」，永远不触发告警。拿旧数字当判据
        就是铁律 2 说的那种漂移；拿旧线路表当**线索**不是。

    旧配置有保质期：超过 max_age 就不用了。一天前的线路表说明不了现在。
    """

    stale_config_max_age_seconds: float = 86400.0
    probe_with_stale_config: bool = True


# AstrBot 约定的插件数据目录：默认状态落在 data/plugin_data/<插件名>/ 下，
# 便于宿主的数据迁移与审计；用户显式配置的 state_dir 仍优先于该默认值。
DEFAULT_STATE_DIR = "data/plugin_data/astrbot_plugin_resource_watch"


@dataclass
class RuntimeConfig:
    # 刻意与客户端不同：混在一起的话，日志里监控流量与用户流量就分不开了。
    user_agent: str = "resource-watch/1.0"
    state_dir: str = DEFAULT_STATE_DIR
    http_timeout_seconds: float = 30.0
    max_body_bytes: int = 4 * 1024 * 1024      # 配置/清单类响应的上限


@dataclass
class LocalConfig:
    # 配置源规格（见 watch/sources.py）。两种：
    #
    #   {"type": "endpoint", "urls": [...]}   从 URL 拉一份含 mirrors 的 JSON；
    #                                          第一条是主入口，其余是备用出口
    #   {"type": "mirrors",  "mirrors": [...]} 线路表直接由本地配置给，无中心配置
    #
    # 监控**不绑定任何一份特定配置的形状**：源可以换，判据不变。
    source: dict = field(default_factory=dict)
    notify: NotifyConfig = field(default_factory=NotifyConfig)
    schedule: ScheduleConfig = field(default_factory=ScheduleConfig)
    alert: AlertConfig = field(default_factory=AlertConfig)
    degraded: DegradedConfig = field(default_factory=DegradedConfig)
    # 命令闸门的原始配置，判据在 watch/commands.py（那边是纯函数，可单测）
    command: dict = field(default_factory=dict)
    runtime: RuntimeConfig = field(default_factory=RuntimeConfig)

    @property
    def entry_urls(self) -> List[str]:
        """endpoint 源的 URL 列表；别的源返回空。"""
        urls = self.source.get("urls") or []
        return [str(u) for u in urls]

    @property
    def entry_url(self) -> str:
        urls = self.entry_urls
        return urls[0] if urls else ""

    @property
    def state_path(self) -> str:
        return os.path.join(self.runtime.state_dir, "watch-state.json")


def _section(data: dict, name: str) -> dict:
    v = data.get(name)
    return v if isinstance(v, dict) else {}


def _int(data: dict, key: str, default: int) -> int:
    v = data.get(key, default)
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return default
    try:
        number = int(v)
    except (ValueError, OverflowError) as exc:
        raise ConfigError("%s 必须是有限数值" % key) from exc
    if abs(number) > sys.maxsize:
        raise ConfigError("%s 数值超出支持范围" % key)
    return number


def _float(data: dict, key: str, default: float) -> float:
    v = data.get(key, default)
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return default
    try:
        number = float(v)
    except (ValueError, OverflowError) as exc:
        raise ConfigError("%s 必须是有限数值" % key) from exc
    if not math.isfinite(number) or abs(number) > sys.maxsize:
        raise ConfigError("%s 必须是支持范围内的有限数值" % key)
    return number


def _bool(data: dict, key: str, default: bool) -> bool:
    v = data.get(key, default)
    return bool(v) if isinstance(v, bool) else default


def _str(data: dict, key: str, default: str = "") -> str:
    v = data.get(key, default)
    return v if isinstance(v, str) else default


def validate_entry_url(url: str) -> str:
    """入口地址必须是完整的 http(s) URL。**没有默认值。**

    不设默认入口是有意的：默认值在这件事上只会造成一种结果——插件在一台没配好
    的机器上「跑起来了」，探的却是别人的地址，或者干脆什么都没探而群里一片
    绿。宁可起不来，也不要绿着骗人。
    """
    if not url or not isinstance(url, str):
        raise ConfigError(
            "没有配置源：监控不知道该探哪里。二选一，都由部署侧给（不入库）——\n"
            "  1. 有一个能拉到线路表的地址："
            "entry_url = https://api.example.test/path/to/lines.json\n"
            "     （那份 JSON 只要有 mirrors[]，其余字段有就多探两样）\n"
            "  2. 没有中心配置：source = {\"type\": \"mirrors\", "
            "\"mirrors\": [{\"name\": \"甲\", \"base\": \"https://a.example.test/\"}]}")
    normalized = url.strip()
    try:
        p = urlparse(normalized)
        # hostname/port 的格式错误会在访问属性时才抛出，必须一并转换。
        # userinfo 在请求层被拒（http.validate_public_url）：加载期就挡下来，
        # 别让一个「跑起来了」的配置在探测期变成一条永远查不完的 P0。
        valid = (p.scheme in ("http", "https") and bool(p.hostname)
                 and (p.port is None or p.port > 0)
                 and p.username is None and p.password is None
                 and not any(char.isspace() for char in normalized))
    except ValueError as exc:
        raise ConfigError("entry_url 不是合法的 http(s) 地址：%r" % url) from exc
    if not valid:
        raise ConfigError(
            "entry_url 不是合法的 http(s) 地址（要求不含凭证与空白）：%r" % url)
    return normalized


def _mirror_from_line(item) -> dict:
    """`名称=https://…`、`https://…`、或者本来就是对象。"""
    if isinstance(item, dict):
        return item
    if not isinstance(item, str):
        raise ConfigError("mirrors 的线路条目必须是对象或地址字符串")
    text = item.strip()
    if "=" in text and not text.split("=", 1)[0].strip().startswith("http"):
        name, _, base = text.partition("=")
        return {"name": name.strip(), "base": base.strip()}
    return {"base": text}


def _packages_from_lines(value) -> dict:
    """面板行格式「版本文件=包名」→ 映射；也接住本来就是映射的写法。

    AstrBot 的配置表单只能给字符串列表，表达不了对象映射——mirrors 用行格式
    接住过一次，这里照做。看不懂的行直接报错：猜一个包名等于拿整包核对
    的结论去赌运气。
    """
    if value is None:
        return {}
    if isinstance(value, dict):
        if any(not isinstance(k, str) or not isinstance(v, str) for k, v in value.items()):
            raise ConfigError("packages 的键和值必须是字符串")
        mapping: Dict[str, str] = {}
        for k, v in value.items():
            k, v = k.strip(), v.strip()
            if not k:
                continue
            if not v:
                # 行格式拒绝空包名，映射写法同样拒绝——统一契约不留角落。
                raise ConfigError("packages 里 %s 的包名为空" % k)
            if k in mapping and mapping[k] != v:
                # 去空格归一后的大小写同键冲突与行格式同判：不静默取后者。
                raise ConfigError("packages 里 %s 对应了两个不同的包名" % k)
            mapping[k] = v
        return mapping
    if not isinstance(value, list) or any(not isinstance(x, str) for x in value):
        raise ConfigError("packages 必须是「版本文件=包名」行数组或字符串映射")
    mapping: Dict[str, str] = {}
    for line in value:
        text = line.strip()
        if not text:
            continue
        name, sep, package = text.partition("=")
        name, package = name.strip(), package.strip()
        if not sep or not name or not package:
            raise ConfigError(
                "packages 行看不懂：%r（应为「版本文件=包名」，如 version.json=hotfix.txt）" % line)
        if name in mapping and mapping[name] != package:
            raise ConfigError("packages 里 %s 对应了两个不同的包名" % name)
        mapping[name] = package
    return mapping


def _strings(value, label: str, *, allow_single: bool = False) -> List[str]:
    if value is None:
        return []
    if allow_single and isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ConfigError("%s 必须是字符串数组" % label)
    return [item.strip() for item in value if item.strip()]


def normalize_source(data: dict) -> dict:
    """把配置里的「探哪里」归一成一份源规格。

    三种写法，前两种是同一件事的新旧说法：

        {"source": {"type": "endpoint", "urls": [...]}}      ← 推荐
        {"entry_url": "...", "entry_urls": [...]}            ← 旧写法，等价
        {"source": {"type": "mirrors", "mirrors": [...]}}    ← 不依赖任何中心配置

    **不给默认源**：没配就报错，不是悄悄用一个内置的。默认值在这件事上只会让
    插件在一台没配好的机器上「跑起来」，群里一片绿而其实什么都没探。
    """
    spec = data.get("source")
    if spec is not None and not isinstance(spec, dict):
        raise ConfigError("source 必须是对象")
    if isinstance(spec, dict) and spec:
        if not isinstance(spec.get("type"), str) or not spec["type"].strip():
            raise ConfigError("source.type 必须是配置源类型字符串")
        kind = spec["type"].strip().lower()
        if kind in ("endpoint", "url", "config", "legacy-config"):
            urls = _strings(spec.get("urls"), "endpoint.urls", allow_single=True)
            if not urls:
                raise ConfigError("endpoint 源要给至少一个 urls")
            return {"type": "endpoint", "urls": [validate_entry_url(u) for u in urls]}
        if kind in ("mirrors", "static", "local"):
            raw_mirrors = spec.get("mirrors")
            if not isinstance(raw_mirrors, list):
                raise ConfigError("mirrors 源的 mirrors 必须是对象数组")
            normalized = []
            for item in raw_mirrors:
                if not isinstance(item, dict):
                    raise ConfigError("mirrors 源的线路条目必须是对象")
                if item.get("name") is not None and not isinstance(item["name"], str):
                    raise ConfigError("mirrors 源的 name 必须是字符串")
                normalized.append(dict(item, base=validate_entry_url(item.get("base"))))
            try:
                parsed, skipped = parse_mirrors(normalized)
            except ContentError as exc:
                raise ConfigError(str(exc)) from exc
            if skipped:
                raise ConfigError("mirrors 源的线路字段无效：%s" % "；".join(skipped[:3]))
            mirrors = [{"name": m.name, "base": m.base, "weight": m.weight,
                        "chunks": m.chunks, "enabled": m.enabled} for m in parsed]
            if not mirrors:
                raise ConfigError("mirrors 源要给至少一条线路")
            packages = _packages_from_lines(spec.get("packages"))
            version_files = _strings(spec.get("version_files"), "version_files")
            # 配对不上的 packages 是「永远不可达的整包核对」——照 _packages_from_lines
            # 的立场，拼写错误也该在加载期喊出来，而不是静默地什么都不探。
            unmatched = [k for k in packages if k not in version_files]
            if unmatched:
                raise ConfigError(
                    "packages 里的 %s 不在 version_files 里——先在 version_files "
                    "声明这份版本 json 才能配对整包核对" % "、".join(sorted(unmatched)[:3]))
            return {"type": "mirrors", "mirrors": mirrors,
                    "version_files": version_files,
                    "packages": packages}
        raise ConfigError("不认识的配置源类型：%r（可用：endpoint / mirrors）"
                          % spec.get("type"))

    # WebUI 友好的写法：一行一条线路，`名称=地址` 或光给地址。
    # AstrBot 的配置表单只能给字符串列表，表达不了对象列表——与其让人去改
    # 本地 JSON 文件，不如把这种写法直接接住。
    raw_mirrors = data.get("mirrors")
    if raw_mirrors is not None and not isinstance(raw_mirrors, list):
        raise ConfigError("mirrors 必须是线路数组")
    if isinstance(raw_mirrors, list) and raw_mirrors and not data.get("entry_url"):
        return normalize_source({"source": {
            "type": "mirrors",
            "mirrors": [_mirror_from_line(x) for x in raw_mirrors],
            "version_files": data.get("version_files"),
            "packages": _packages_from_lines(data.get("packages"))}})

    urls = _strings(data.get("entry_urls"), "entry_urls", allow_single=True)
    primary = data.get("entry_url")
    if primary is not None and not isinstance(primary, str):
        raise ConfigError("entry_url 必须是地址字符串")
    primary = primary.strip() if primary else ""
    if primary:
        urls = [primary] + [u for u in urls if u != primary]
    if not urls:
        validate_entry_url("")                    # 抛出那条写得清楚的 ConfigError
    return {"type": "endpoint", "urls": [validate_entry_url(u) for u in urls]}


def from_mapping(data: dict) -> LocalConfig:
    """从一个 dict 造 LocalConfig（AstrBot 插件配置直接喂进来即可）。"""
    if not isinstance(data, dict):
        raise ConfigError("配置必须是一个对象")

    notify_raw = _section(data, "notify")
    sessions = notify_raw.get("sessions")
    if isinstance(sessions, str):
        # WebUI 里手填成一行逗号分隔是常见写法，接住它——比让人对着一条
        # "sessions 必须是列表" 的报错发呆强。
        sessions = [s.strip() for s in sessions.replace("，", ",").split(",")]
    if not isinstance(sessions, list):
        sessions = []
    sessions = [s for s in (str(x).strip() for x in sessions) if s]

    sched_raw = _section(data, "schedule")
    alert_raw = _section(data, "alert")
    rt_raw = _section(data, "runtime")

    degraded_raw = _section(data, "degraded")

    cfg = LocalConfig(
        source=normalize_source(data),
        notify=NotifyConfig(
            sessions=sessions,
            at_all_on_p0=_bool(notify_raw, "at_all_on_p0", True),
            prefix=_str(notify_raw, "prefix"),
        ),
        schedule=ScheduleConfig(
            interval_fast_seconds=max(30, _int(sched_raw, "interval_fast_seconds", 300)),
            interval_slow_seconds=max(60, _int(sched_raw, "interval_slow_seconds", 3600)),
            chunk_probes_per_cycle=max(0, _int(sched_raw, "chunk_probes_per_cycle", 1)),
            hot_package_min_interval_seconds=max(
                600, _int(sched_raw, "hot_package_min_interval_seconds", 21600)),
            hot_package_on_version_change=_bool(
                sched_raw, "hot_package_on_version_change", True),
        ),
        alert=AlertConfig(
            fire_after_failures=max(1, _int(alert_raw, "fire_after_failures", 2)),
            fire_window=max(1, _int(alert_raw, "fire_window", 3)),
            recover_after_successes=max(1, _int(alert_raw, "recover_after_successes", 2)),
            remind_every_hours=max(0.5, _float(alert_raw, "remind_every_hours", 6.0)),
        ),
        command=_section(data, "command"),
        degraded=DegradedConfig(
            stale_config_max_age_seconds=max(
                0.0, _float(degraded_raw, "stale_config_max_age_seconds", 86400.0)),
            probe_with_stale_config=_bool(degraded_raw, "probe_with_stale_config", True),
        ),
        runtime=RuntimeConfig(
            user_agent=_str(rt_raw, "user_agent", "resource-watch/1.0") or "resource-watch/1.0",
            state_dir=_str(rt_raw, "state_dir", DEFAULT_STATE_DIR) or DEFAULT_STATE_DIR,
            http_timeout_seconds=max(5.0, _float(rt_raw, "http_timeout_seconds", 30.0)),
            max_body_bytes=max(64 * 1024, _int(rt_raw, "max_body_bytes", 4 * 1024 * 1024)),
        ),
    )
    # UA 直接进请求头：控制字符在部分 HTTP 栈里把请求打挂，加载期就报清楚，
    # 别让一个换行符把所有探针变成难懂的 P0。
    if any(ord(ch) < 0x20 or ord(ch) == 0x7f for ch in cfg.runtime.user_agent):
        raise ConfigError("runtime.user_agent 不能包含控制字符")
    # 状态目录由本机操作者配置（不是远端内容），只做基础卫生：
    # 不允许控制字符与向上穿越段，避免状态文件被指向插件目录之外。
    if any(ord(ch) < 0x20 for ch in cfg.runtime.state_dir) or ".." in cfg.runtime.state_dir.replace("\\", "/").split("/"):
        raise ConfigError("runtime.state_dir 不能包含控制字符或 .. 段")
    if cfg.alert.fire_after_failures > cfg.alert.fire_window:
        raise ConfigError("alert.fire_after_failures 不能大于 fire_window"
                          "（「%d 轮里坏 %d 轮」不成立）"
                          % (cfg.alert.fire_window, cfg.alert.fire_after_failures))
    return cfg


def from_file(path: str) -> LocalConfig:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except OSError as exc:
        raise ConfigError("无法读取本地配置文件：%s（样例见 config.example.json）" % path) from exc
    except (ValueError, RecursionError) as exc:
        raise ConfigError("本地配置不是合法 JSON：%s" % exc) from exc
    # 样例里的注释字段（"comment"）无害，直接忽略
    return from_mapping(data)


def load(data: Optional[dict] = None, path: Optional[str] = None) -> LocalConfig:
    """优先用传进来的 dict（AstrBot 插件配置），否则读本地文件。"""
    if data:
        try:
            return from_mapping(data)
        except ConfigError:
            if not path:
                raise
    if path:
        return from_file(path)
    raise ConfigError("没有可用的配置来源")
