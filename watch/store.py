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


def save_json(path: str, data: dict) -> Optional[str]:
    """尽力而为地写。成功返回 None，失败返回一句给日志看的话。

    写不进去时让调用方保留内存状态并重试：这里还包含待发通知，不能当作已经
    保存成功。探测继续运行，不因存储故障停掉整个监控（铁律 7）。
    """
    tmp = None
    try:
        directory = os.path.dirname(path) or "."
        os.makedirs(directory, exist_ok=True)
        # 独占创建 + 同目录临时文件：固定名 .tmp 会被本地预置的同名软链
        # 引到别处；mkstemp 不跟随已有路径，replace 仍是原子替换。
        fd, tmp = tempfile.mkstemp(prefix=".watch-state-", dir=directory)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
            # 通知必须先记录再发送；仅关闭文件仍可能只写到操作系统缓存。
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)      # 原子替换：中途挂掉也不会留半截文件
        return None
    except (OSError, TypeError, ValueError) as e:
        return str(e)
    finally:
        if tmp is not None and os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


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
