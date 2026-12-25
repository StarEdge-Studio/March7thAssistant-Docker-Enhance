const PIPE_LOG_RE =
  /^\s*(?:\[?\s*(?:\d{4}-\d{2}-\d{2}[T\s]+)?(\d{2}:\d{2}:\d{2}(?:[.,]\d+)?)(?:Z|[+-]\d{2}:?\d{2})?\s*\]?)\s*\|\s*(INFO|WARNING|WARN|ERROR|DEBUG|CRITICAL)\s*\|\s*(.*)$/i

function normalizePipeLevel(rawLevel) {
  const upper = rawLevel.toUpperCase()
  if (upper === 'WARN') return 'WARNING'
  if (upper === 'CRITICAL') return 'ERROR'
  return upper
}

/**
 * 解析 WebUI 日志单行，仅依据 `| LEVEL |` 字段判定日志级别。
 * 无标准级别字段时默认归为 INFO，不根据正文关键词猜测错误或调试级别。
 */
export function parseLogLine(rawLine, id = 0) {
  const trimmed = rawLine.trim()
  if (!trimmed) return null

  const pipeMatch = rawLine.match(PIPE_LOG_RE)
  if (pipeMatch) {
    const time = pipeMatch[1]
    const normLv = normalizePipeLevel(pipeMatch[2])
    const msgText = pipeMatch[3]
    if (msgText.includes('────────')) {
      return {
        id,
        raw: rawLine,
        isStage: true,
        level: 'INFO',
        time,
        text: msgText.replace(/[─]+/g, '').trim(),
      }
    }
    return {
      id,
      raw: rawLine,
      isStage: false,
      time,
      level: normLv,
      text: msgText,
    }
  }

  if (
    trimmed.includes('────────') ||
    (trimmed.startsWith('==========') && trimmed.endsWith('=========='))
  ) {
    const cleanStage = trimmed.replace(/[─=]+/g, '').trim()
    return {
      id,
      raw: rawLine,
      isStage: true,
      level: 'INFO',
      time: '',
      text: cleanStage || trimmed,
    }
  }

  return {
    id,
    raw: rawLine,
    isStage: false,
    time: '',
    level: 'INFO',
    text: rawLine,
  }
}
