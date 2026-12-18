export const PUBLISHING_TIME_ZONES: readonly [string, string][] = [
  ["America/New_York", "美国东部时间"],
  ["America/Los_Angeles", "美国太平洋时间"],
  ["Europe/London", "英国时间"],
  ["Europe/Rome", "意大利时间"],
  ["Europe/Paris", "法国时间"],
  ["Europe/Berlin", "德国时间"],
  ["Europe/Amsterdam", "荷兰时间"],
  ["Europe/Warsaw", "波兰时间"],
  ["Europe/Madrid", "西班牙时间"],
  ["Europe/Lisbon", "葡萄牙时间"],
  ["America/Toronto", "加拿大时间"],
  ["Australia/Sydney", "澳大利亚时间"],
  ["Asia/Singapore", "新加坡时间"],
  ["Asia/Kuala_Lumpur", "马来西亚时间"],
  ["Asia/Jakarta", "印度尼西亚时间"],
  ["Asia/Bangkok", "泰国时间"],
  ["Asia/Ho_Chi_Minh", "越南时间"],
  ["Asia/Manila", "菲律宾时间"],
  ["America/Mexico_City", "墨西哥时间"],
  ["America/Sao_Paulo", "巴西时间"],
  ["Asia/Riyadh", "沙特时间"],
  ["Asia/Dubai", "阿联酋时间"],
  ["Asia/Tokyo", "日本时间"],
  ["Asia/Seoul", "韩国时间"],
  ["Asia/Shanghai", "北京时间"],
]

const formatters = new Map<string, Intl.DateTimeFormat>()

function timeFormatter(timeZone: string) {
  const cached = formatters.get(timeZone)
  if (cached) return cached
  const formatter = new Intl.DateTimeFormat("sv-SE", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  })
  formatters.set(timeZone, formatter)
  return formatter
}

export function publishingTimeZoneOffset(timeZone: string, instant?: string | null) {
  try {
    const name = new Intl.DateTimeFormat("en-US", {
      timeZone,
      timeZoneName: "shortOffset",
    })
      .formatToParts(instant ? new Date(instant) : new Date())
      .find((part) => part.type === "timeZoneName")?.value
    if (!name) return ""
    return name === "GMT" ? "UTC+0" : name.replace(/^GMT/, "UTC")
  } catch {
    return ""
  }
}

export function publishingTimeZoneOptions() {
  const nowIso = new Date().toISOString()
  return PUBLISHING_TIME_ZONES.map(([value, name]) => {
    const offset = publishingTimeZoneOffset(value, nowIso)
    return {
      value,
      label: offset ? `${name} · ${offset} (${value})` : `${name} (${value})`,
    }
  })
}

export function publishingLocalTime(time: number, timeZone: string) {
  return timeFormatter(timeZone).format(time).replace(" ", "T")
}

export function publishingInstant(value: string, timeZone: string): string | null {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value)) return null
  const wall = Date.parse(`${value}:00Z`)
  if (!Number.isFinite(wall)) return null
  const format = timeFormatter(timeZone)
  const local = (time: number) => format.format(time).replace(" ", "T")
  const day = 86_400_000
  const offsets = new Set(
    [wall - day, wall, wall + day].map((time) => Date.parse(`${local(time)}:00Z`) - time)
  )
  const matches = [...offsets]
    .map((offset) => wall - offset)
    .filter((time) => local(time) === value)
  return matches.length === 1 ? new Date(matches[0]).toISOString() : null
}

export const PUBLISHING_SCHEDULE_WINDOW = 30 * 86_400_000

export function validPublishingSchedule(time: number, now: number) {
  return Number.isFinite(time) && time > now && time <= now + PUBLISHING_SCHEDULE_WINDOW
}

export function shuffledPublishingMinutes() {
  const windows = [
    [8, 10],
    [18, 22],
  ] as const
  const minutes = windows.flatMap(([start, end]) =>
    Array.from({ length: (end - start) * 60 }, (_, index) => start * 60 + index)
  )
  for (let index = minutes.length - 1; index > 0; index--) {
    const other = Math.floor(Math.random() * (index + 1))
    ;[minutes[index], minutes[other]] = [minutes[other], minutes[index]]
  }
  return minutes
}

export function recommendedPublishingTime(now: number, timeZone: string, minute: number) {
  const localToday = publishingLocalTime(now, timeZone).slice(0, 10)
  const today = Date.parse(`${localToday}T00:00:00Z`)
  for (let day = 1; day <= 2; day++) {
    const wall = today + day * 86_400_000 + minute * 60_000
    const value = new Date(wall).toISOString().slice(0, 16)
    if (publishingInstant(value, timeZone)) return value
  }
  return ""
}

export function displayPublishingTime(value: string, timeZone: string) {
  try {
    return new Intl.DateTimeFormat("zh-CN", {
      timeZone,
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    }).format(new Date(value))
  } catch {
    return value
  }
}

const invalidProductTitleCharacter =
  /[\uFE00-\uFE0F\u20E3\u{E0100}-\u{E01EF}]|[^\p{L}\p{M}\p{Nd} ]/u

export function validAutomaticProductTitle(value: string) {
  return (
    value.trim().length > 0 &&
    value.length <= 30 &&
    !invalidProductTitleCharacter.test(value)
  )
}
