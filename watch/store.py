# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-only
# This file is part of AstrBot Resource Monitor and is licensed under GNU LGPLv3 only (see LICENSE and licenses/GPL-3.0.txt).
"""状态落盘。原子写 + 坏了就当没有——只有这一份实现，别处不要再写一遍。

原先 `AlertState.save` 与 main.py 各写了一遍「建目录 → 写 .tmp → os.replace」。
两份实现会各自长歪：一份加了原子替换、另一份没有，而这类差别只在断电或磁盘满
的时候才现形，那时候没人会想到去比对两个函数。
"""

from __future__ import annotations

import json
import os
import tempfile
from typing import Optional


def save_text(path: str, text: str) -> Optional[str]:
    """把已经序列化好的状态文本原子落盘。成功返回 None，失败返回一句日志。

    拆成「事件循环线程编码 + 工作线程写盘」两段：快照/编码必须与运行期
    结构在同一线程完成（否则遍历 dict 时被事件循环并发修改会抛
    RuntimeError），而 fsync 的阻塞时间才该交给工作线程。
    """
    tmp = None
    try:
        directory = os.path.dirname(path) or "."
        os.makedirs(directory, exist_ok=True)
        # 独占创建 + 同目录临时文件：固定名 .tmp 会被本地预置的同名软链
        # 引到别处；mkstemp 不跟随已有路径，replace 仍是原子替换。
        fd, tmp = tempfile.mkstemp(prefix=".watch-state-", dir=directory)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            # 通知必须先记录再发送；仅关闭文件仍可能只写到操作系统缓存。
            f.flush()
            os.fsync(f.fileno())
        # mkstemp 默认 0600：状态文件不含秘密，按旧实现的 umask 惯例回到 0644，
        # 避免以不同用户重启时读不到状态。
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)      # 原子替换：中途挂掉也不会留半截文件
        return None
    except (OSError, ValueError) as e:
        # ValueError 覆盖 UnicodeEncodeError：远端 JSON 转义出的孤立代理字符
        # 写不进 UTF-8 文件——这同样属于「写不进去」，必须回到调用方的
        # 「保留内存、稍后重试」契约，而不是抛穿 async 落盘路径。
        return str(e)
    finally:
        if tmp is not None and os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def save_json(path: str, data: dict) -> Optional[str]:
    """尽力而为地写。成功返回 None，失败返回一句给日志看的话。

    写不进去时让调用方保留内存状态并重试：这里还包含待发通知，不能当作已经
    保存成功。探测继续运行，不因存储故障停掉整个监控（铁律 7）。
    """
    try:
        text = json.dumps(data, ensure_ascii=False)
    except (TypeError, ValueError) as e:
        return str(e)
    return save_text(path, text)


def load_json(path: str) -> Optional[dict]:
    """读回来。没有、读不动、或者不是个对象，一律返回 None（当作全新开始）。"""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError, RecursionError):
        # RecursionError：深嵌套的损坏/敌意 JSON 同样属于「读不动」——
        # 状态丢了最多重报一次，插件起不来才是真故障。
        return None
    return data if isinstance(data, dict) else None
