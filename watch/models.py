# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-only
# This file is part of AstrBot Resource Monitor and is licensed under GNU LGPLv3 only (see LICENSE and licenses/GPL-3.0.txt).
"""判据层的数据形状。这里只有 dataclass，没有 I/O，也没有默认地址。"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Sequence


class Severity(str, Enum):
    """级别绑定**用户影响**，不绑定技术严重性。

    判据：这个告警响了，收到的人现在要不要爬起来？
      P0  全部线路的同一环节都失败 —— 新用户装不上，得立刻处理
      P1  单条线路失败 / 内容不一致 —— 一部分人受影响，小时级
      P2  趋势类（证书快过期、速度劣化）—— 每日汇总里出现一次就够
      INFO 恢复通知、配置变更
    """

    P0 = "P0"
    P1 = "P1"
    P2 = "P2"
    INFO = "INFO"

    @property
    def emoji(self) -> str:
        return {"P0": "🔴", "P1": "🟠", "P2": "🟡", "INFO": "⚪"}[self.value]


@dataclass(frozen=True)
class ProbeResult:
    """一次探测的结论。

    `detail` 是给人读的，会**原样进告警消息**——所以它要写成「收到的人不用打开
    电脑就能判断要不要起床」的样子，而不是 `HTTPError(...)` 的 repr。

    `suppress_key` 是抑制链用的：本结果依赖谁。上游 FIRING 时，本结果不单独报
    ——`config.json` 拉不到时「各线路 manifest 都失败」是必然结果，单独报它只是
    在刷屏（CLAUDE.md 铁律 6）。

    `unknown=True` 表示**判据没跑成**（不是「探到坏」）：本机 DNS 抽风、缺可选
    依赖、线上配置没给阈值……这类一律不报警（铁律 7：探针宁可漏报）。
    """

    ok: bool
    probe: str
    target: str
    detail: str
    elapsed_ms: int = 0
    severity: Severity = Severity.P1
    suppress_key: Optional[str] = None
    unknown: bool = False
    extra: Dict[str, object] = field(default_factory=dict)

    @property
    def key(self) -> str:
        """去重键：同一 `(探针, 目标)` 只报一次，直到恢复或升级。"""
        return "%s|%s" % (self.probe, self.target)

    def counts_as_failure(self) -> bool:
        return (not self.ok) and (not self.unknown)


@dataclass(frozen=True)
class Mirror:
    """线路表里的一条。字段与线上配置同名，**不在这里补默认线路**。"""

    name: str
    base: str
    weight: int = 0
    chunks: int = 0
    enabled: bool = True

    def url_for(self, file_name: str) -> str:
        """镜像上某个文件的 URL。

        文件名来自远端清单/版本声明：允许含 `/` 的相对子路径（不能以
        `/` 开头穿越、不能含 `..` 段），含 `..`、`?`、`#`、反斜杠或
        控制字符的名字会把请求改写成镜像主机上的其它路径或带查询串——
        主机仍被锁在镜像 base 的公网地址上，但入口数据同样不该指挥我们
        发什么。非法名字抛 ValueError，由探针层折算成该线路的一条失败。
        """
        if not is_safe_file_name(file_name):
            raise ValueError("文件名不是安全的单一路径段：%r" % (file_name,))
        base = self.base if self.base.endswith("/") else self.base + "/"
        return base + file_name.lstrip("/")


HEX32 = re.compile(r"^[0-9a-f]{32}$")
MAX_METADATA_INTEGER = (1 << 63) - 1
# 整包声明的绝对上限：digest 的字节帽取自版本 json 的 size，若只受 2^63 封顶，
# 一份敌意版本 json（size≈2^62）就能把每次核对钉满 stream_timeout 的带宽。
# 8 GiB 覆盖合理的热更包量级；超出按「版本文件不可信」直接判坏。
MAX_PACKAGE_BYTES = 8 * (1 << 30)
# 单条目块数上限：块数本被响应体长间接锚住，但 max_body_bytes 可被调大到
# 64 MiB——百万级块会让轮转/覆盖率每轮做百万元组运算。超出按坏条目跳过。
MAX_CHUNKS_PER_ENTRY = 65536


def is_safe_file_name(file_name) -> bool:
    """文件名是否安全的相对路径（允许子目录，不允许越界/改写）。

    名字来自远端清单 / 版本声明 / 包名映射：含 `..` 段、`?`、`#`、
    反斜杠或控制字符会把请求改写成镜像主机上的其它路径或带查询串。
    清单解析用它把坏条目送进 `skipped`（响亮报坏），`Mirror.url_for`
    用它拒绝拼接。
    """
    return (isinstance(file_name, str) and bool(file_name)
            and not any(ord(ch) < 0x20 or ord(ch) == 0x7f for ch in file_name)
            and ".." not in file_name.replace("\\", "/").split("/")
            and not any(ch in file_name for ch in "?#\\"))


@dataclass(frozen=True)
class FileEntry:
    """清单里的一个文件：总长 + 块大小 + 每块的 **MD5**。

    算法不是我们选的——客户端认包用的就是 MD5（32 位十六进制），监控必须用
    **同一份判据**，否则「监控说好、客户端说坏」（CLAUDE.md 铁律 4）。
    """

    name: str
    size: int
    chunk_size: int
    chunks: Sequence[str]

    @property
    def count(self) -> int:
        return len(self.chunks)

    def range_for(self, index: int) -> tuple:
        """第 index 块的字节区间（闭区间，直接进 Range 头）。

        末块要按 size 截断：不截的话末块会向服务器要文件末尾之后的字节，
        规矩的服务器回 416，看起来就像「这条线路坏了」——那是我们自己算错。
        """
        start = index * self.chunk_size
        end = min(start + self.chunk_size, self.size) - 1
        return start, end

    def is_valid(self) -> bool:
        if (isinstance(self.size, bool) or not isinstance(self.size, int)
                or isinstance(self.chunk_size, bool) or not isinstance(self.chunk_size, int)
                or not 0 < self.size <= MAX_METADATA_INTEGER
                or not 0 < self.chunk_size <= MAX_METADATA_INTEGER or not self.chunks):
            return False
        # 必填的单个路径段：非法名字按坏条目跳过（parse_manifest 会响亮报出），
        # 否则它会一路逃到探针层把整轮巡检带崩、游标卡死在同一块上。
        if not is_safe_file_name(self.name):
            return False
        if self.count > MAX_CHUNKS_PER_ENTRY:
            return False
        if self.count != (self.size + self.chunk_size - 1) // self.chunk_size:
            return False
        return all(isinstance(h, str) and bool(HEX32.fullmatch(h)) for h in self.chunks)


def entry_fingerprint(entry: FileEntry) -> str:
    """比较完整内容身份；不能只取首块或哈希前缀，否则同长度更新会被漏掉。"""
    digest = hashlib.sha256("\n".join(entry.chunks).encode("ascii")).hexdigest()
    return "%d/%d/%s" % (entry.size, entry.chunk_size, digest)


def manifest_fingerprint(entries: Dict[str, FileEntry]) -> str:
    """多数基准与逐文件一致性共用同一份内容指纹。"""
    canonical = [(name, entry_fingerprint(entry)) for name, entry in sorted(entries.items())]
    return hashlib.sha256(json.dumps(canonical, ensure_ascii=True).encode("ascii")).hexdigest()


@dataclass(frozen=True)
class VersionMeta:
    """热更包的权威身份：版本号 + 整包 size + 整包 MD5。

    三者缺一，客户端那边就拒绝更新（完整性校验做不了）；监控同样按缺失判坏。
    """

    version: int
    size: int
    md5: str

    def is_valid(self) -> bool:
        return (type(self.version) is int and type(self.size) is int
                and 0 < self.version <= MAX_METADATA_INTEGER
                and 0 < self.size <= MAX_PACKAGE_BYTES
                and isinstance(self.md5, str)
                and bool(HEX32.fullmatch(self.md5.lower())))


@dataclass
class OnlineConfig:
    """线上配置的解析结果。

    **这里不放任何默认值**：拿不到就是拿不到，那本身是 P0（铁律 2）——
    绝不能拿一份旧数字接着跑，那会让监控全绿而用户装不上。
    """

    raw: dict
    mirrors: List[Mirror]
    invalid_mirrors: List[str] = field(default_factory=list)

    @property
    def schema(self) -> Optional[int]:
        v = self.raw.get("schema")
        return v if isinstance(v, int) else None

    @property
    def settings(self) -> dict:
        s = self.raw.get("settings")
        return s if isinstance(s, dict) else {}

    @property
    def client(self) -> dict:
        c = self.raw.get("client")
        return c if isinstance(c, dict) else {}

    @property
    def enabled_mirrors(self) -> List[Mirror]:
        return [m for m in self.mirrors if m.enabled]

    # 阈值不在这里取：判据层只认 sources.Discovered，那边有唯一一份
    # threshold()。这里再放一份就是两份判据，迟早长歪。
