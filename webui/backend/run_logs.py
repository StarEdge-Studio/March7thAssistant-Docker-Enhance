"""WebUI 任务日志的回收和增量预览，独立于各账号的上游日志。"""

import logging
import os
import re
from pathlib import Path

from webui.backend.storage import LOGS_DIR

LOG_LIMIT = 256 * 1024
ANSI_ESCAPE_RE = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")
# 与前端 logParser 的时间和级别字段一致，正文提及 DEBUG 仍应显示。
DEBUG_RE = re.compile(
    r"^\s*(?:\[\s*)?(?:\d{4}-\d{2}-\d{2}[T\s]+)?\d{2}:\d{2}:\d{2}(?:[.,]\d+)?"
    r"(?:Z|[+-]\d{2}:?\d{2})?\s*(?:\]\s*)?\|\s*DEBUG\s*\|",
    re.IGNORECASE,
)
# 兼容旧版的秒级时间戳和联网失败记录。启动时只回收可识别的任务文件。
RUN_FILE_RE = re.compile(r"(?:\d{8}_\d{6}_[A-Za-z0-9_-]+|net_fail_\d+)\.log")


def prune_logs(history, expired=None):
    """启动时清理遗留日志，正常运行只处理刚淘汰的记录。"""
    keep = {item.get("log_file") for item in history}
    try:
        if LOGS_DIR.is_symlink() or LOGS_DIR.is_junction() or not LOGS_DIR.is_dir():
            return
        if expired is None:
            files = (p for p in LOGS_DIR.iterdir() if RUN_FILE_RE.fullmatch(p.name))
        else:
            files = (LOGS_DIR / item["log_file"] for item in expired if item.get("log_file"))
        for path in files:
            if path.parent != LOGS_DIR or path.suffix != ".log" or path.name in keep:
                continue
            try:
                if not path.is_symlink() and path.is_file():
                    path.unlink(missing_ok=True)
            except OSError:
                logging.exception("无法清理已过期的任务日志 %s", path)
    except OSError:
        logging.exception("无法读取任务日志目录 %s", LOGS_DIR)


def _reverse_lines(stream, start, end):
    """从文件末尾按块回读，跨块拼接整行，同时保留原文件的字节位置。"""
    suffix = b""
    line_end = end
    while end > start:
        size = min(end - start, 64 * 1024)
        end -= size
        stream.seek(end)
        block = stream.read(size)
        right = len(block)
        while (nl := block.rfind(b"\n", 0, right)) >= 0:
            if nl + 1 < right or suffix:
                pos = end + nl + 1
                yield pos, line_end, block[nl + 1 : right] + suffix
                line_end = pos
            suffix = b"\n"
            right = nl
        # 异常超长行只需要行首判断级别，必要时单独取行尾。
        suffix = (block[:right] + suffix)[: LOG_LIMIT + 1]
    if suffix:
        yield start, line_end, suffix


def read_log_tail(path: Path, offset: int, max_bytes: int, include_debug: bool, running: bool):
    """过滤后取最近的可见内容。游标始终按原文件计数，纯 DEBUG 增量也能前进。"""
    limit = min(max_bytes, LOG_LIMIT)
    lines = []
    remaining = limit
    truncated = False
    start = max(0, offset)
    try:
        stream = path.open("rb")
    except FileNotFoundError:
        return dict(log_file=path.name, content="", offset=0, next_offset=0, total_size=0, truncated=False)

    with stream:
        total = next_offset = stream.seek(0, os.SEEK_END)
        # 超长行可能只保留了行首，按文件实际末字节判断最后一行是否写完。
        partial = False
        if running and total > start:
            stream.seek(total - 1)
            partial = stream.read(1) != b"\n"
        for pos, end, raw in _reverse_lines(stream, start, total):
            if partial and end == total:
                next_offset = pos
                continue
            line = ANSI_ESCAPE_RE.sub("", raw.decode("utf-8", errors="replace"))
            if not include_debug and DEBUG_RE.match(line):
                continue
            length = len(line.encode("utf-8"))
            if length > remaining or end - pos > len(raw):
                truncated = True
                start = end
                if not lines:
                    start = max(pos, end - limit)
                    stream.seek(start)
                    tail = stream.read(end - start).decode("utf-8", errors="ignore")
                    lines.append(ANSI_ESCAPE_RE.sub("", tail))
                break
            remaining -= length
            lines.append(line)
    return {
        "log_file": path.name,
        "content": "".join(reversed(lines)),
        "offset": min(start, total),
        "next_offset": next_offset,
        "total_size": total,
        "truncated": truncated,
    }
