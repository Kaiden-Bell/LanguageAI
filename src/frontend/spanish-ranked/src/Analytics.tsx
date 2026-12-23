import { useEffect, useState, type KeyboardEvent, type PointerEvent } from 'react'
import { api, ApiError, type AnalyticsPeriod, type AnalyticsPoint, type AnalyticsReport } from './api'
import RankProgress from './RankProgress'
import SkillProfile from './SkillProfile'
import './Analytics.css'

const PERIODS: { value: AnalyticsPeriod; label: string }[] = [
  { value: '7d', label: 'Last 7 days' },
  { value: '30d', label: 'Last 30 days' },
  { value: 'all', label: 'All time' },
]

// Calendar dates already belong to the app's timezone. Don't shift them to the browser's day.
function dateLabel(iso: string, monthly: boolean, full = false) {
  return new Date(iso).toLocaleDateString(undefined, {
    timeZone: 'UTC', month: 'short', day: monthly ? undefined : 'numeric',
    year: full || monthly ? 'numeric' : undefined,
  })
}

function duration(minutes: number) {
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  if (!hours) return `${rest} min`
  return rest ? `${hours.toLocaleString()}h ${rest}m` : `${hours.toLocaleString()}h`
}

function Overview({ summary }: { summary: AnalyticsReport['summary'] }) {
  return (
    <dl className="analytics-totals num">
      <div><dt>XP earned</dt><dd>{summary.xp.toLocaleString()}</dd></div>
      <div><dt>Time studied</dt><dd>{duration(summary.study_minutes)}</dd></div>
      <div><dt>Study sessions</dt><dd>{summary.sessions.toLocaleString()}</dd></div>
      <div><dt>Average session</dt><dd>{summary.average_minutes === null ? '—' : duration(Math.round(summary.average_minutes))}</dd></div>
    </dl>
  )
}

type ChartProps = {
  metric: 'xp' | 'study_minutes'
  series: AnalyticsPoint[]
  monthly: boolean
  selected: number
  onSelect: (index: number) => void
}

function ActivityChart({ metric, series, monthly, selected, onSelect }: ChartProps) {
  const isXP = metric === 'xp'
  const title = `${monthly ? 'Monthly' : 'Daily'} ${isXP ? 'XP' : 'study time'}`
  const peak = Math.max(...series.map((point) => point[metric]))
  // Two equal intervals with whole-number labels, switching to hours on longer sessions.
  const step = isXP ? 10 ** Math.floor(Math.log10(Math.max(1, peak / 2))) : peak >= 120 ? 60 : peak >= 30 ? 15 : 1
  const top = Math.ceil(peak / (2 * step)) * 2 * step
  const tick = (n: number) => isXP ? n.toLocaleString() : duration(n)
  const count = series.length
  const current = series[selected]
  const label = dateLabel(current.start, monthly, true)
  const value = isXP ? `${tick(current.xp)} XP` : duration(current.study_minutes)
  const width = Math.min(70 / count, 10)

  function selectAt(event: PointerEvent<HTMLDivElement>) {
    const bounds = event.currentTarget.getBoundingClientRect()
    const index = Math.floor((event.clientX - bounds.left) / bounds.width * count)
    onSelect(Math.max(0, Math.min(index, count - 1)))
  }

  function move(event: KeyboardEvent<HTMLDivElement>) {
    const keys: Record<string, number> = {
      ArrowLeft: selected - 1, ArrowDown: selected - 1, ArrowRight: selected + 1, ArrowUp: selected + 1,
      Home: 0, End: count - 1,
    }
    if (!(event.key in keys)) return
    event.preventDefault()
    onSelect(Math.max(0, Math.min(keys[event.key], count - 1)))
  }

  return (
    <section className="card analytics-chart" aria-label={title}>
      <div className="card-head"><h2>{title}</h2></div>
      {peak === 0 ? (
        <p className="meta">{isXP ? 'No XP earned in this period.' : 'No study time logged in this period.'}</p>
      ) : (
        <>
          <div className="chart-grid num">
            <div className="chart-scale" aria-hidden="true">
              <span>{tick(top)}</span><span>{tick(top / 2)}</span><span>0</span>
            </div>
            <div className="chart-plot" role="slider" tabIndex={0} aria-label={title}
              aria-valuemin={1} aria-valuemax={count} aria-valuenow={selected + 1} aria-valuetext={`${label}, ${value}`}
              onKeyDown={move} onPointerDown={selectAt} onPointerMove={selectAt}>
              <svg width="100%" height="100%" aria-hidden="true">
                {[0, 50, 100].map((y) => <line key={y} x2="100%" y1={y + '%'} y2={y + '%'} />)}
                {series.map((p, i) => {
                  const center = (i + 0.5) * 100 / count
                  const height = p[metric] / top * 100
                  return (
                    <g key={p.start} className={i === selected ? 'chart-selected' : undefined}>
                      {i === selected && <rect className="chart-guide" x={center - width / 2 + '%'} width={width + '%'} height="100%" rx="2" />}
                      <rect x={center - width / 2 + '%'} y={100 - height + '%'} width={width + '%'} height={height + '%'} rx="2" />
                    </g>
                  )
                })}
              </svg>
            </div>
            <div className="chart-dates" aria-hidden="true">
              {count <= 3 ? series.map((p) => (
                <span className="chart-month" key={p.start}>{dateLabel(p.start, monthly)}</span>
              )) : (
                <>
                  <span>{dateLabel(series[0].start, monthly)}</span>
                  <span>{dateLabel(series[Math.floor(count / 2)].start, monthly)}</span>
                  <span>{dateLabel(series[count - 1].start, monthly)}</span>
                </>
              )}
            </div>
          </div>
          <div className="chart-reading num">
            <time dateTime={current.start}>{label}</time>
            <strong>{value}</strong>
          </div>
        </>
      )}
    </section>
  )
}

function Trends({ report }: { report: AnalyticsReport }) {
  const { series, summary, period } = report
  // Remember the selected date, not its position: a refresh after midnight shifts the window by a day.
  const [selected, setSelected] = useState<string | null>(null)
  if (!summary.sessions && !summary.xp) {
    return <p className="meta analytics-empty">{period === 'all' || report.progress.total_xp === 0
      ? 'Log a study session or earn XP to see your first trends.'
      : 'No study sessions or XP in this period. Select All time to check your full history.'}</p>
  }
  const found = series.findIndex((p) => p.start === selected)
  const index = found === -1 ? series.length - 1 : found
  return (
    <div className="analytics-charts">
      {(['xp', 'study_minutes'] as const).map((metric) => (
        <ActivityChart key={metric} metric={metric} series={series} monthly={period === 'all'}
          selected={index} onSelect={(i) => setSelected(series[i].start)} />
      ))}
    </div>
  )
}

function RankHistory({ report, onBoss }: { report: AnalyticsReport; onBoss: () => void }) {
  const { progress, milestones } = report
  return (
    <section className="card analytics-rank" aria-labelledby="rank-history">
      <div className="card-head">
        <h2 id="rank-history">Rank progression</h2>
        <span className="cap">All time</span>
      </div>
      <div className="rank-history">
        <div className="rank-card">
          <p className="meta num">Current rank · {progress.total_xp.toLocaleString()} XP total</p>
          <h3>{progress.rank.name}</h3>
          <RankProgress progress={progress} onBoss={onBoss} showRemaining />
        </div>
        <ol className="milestones" aria-label="Rank milestones">
          {milestones.map((rank, i) => (
            <li key={rank.name} className={rank.earned ? 'earned' : undefined}
              aria-current={rank.name === progress.rank.name ? 'step' : undefined}>
              <span>{rank.name}</span>
              <span className="num">
                {rank.promoted_on ? <time dateTime={rank.promoted_on}>{dateLabel(rank.promoted_on, false, true)}</time>
                  : i === 0 ? 'Starting rank' : rank.earned ? 'Earned' : `${rank.min_xp.toLocaleString()} XP`}
              </span>
            </li>
          ))}
        </ol>
      </div>
    </section>
  )
}

export default function Analytics({ refresh, onBack, onBoss }: {
  refresh: number
  onBack: () => void
  onBoss: () => void
}) {
  const [period, setPeriod] = useState<AnalyticsPeriod>('30d')
  const [report, setReport] = useState<AnalyticsReport | null>(null)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    api.analytics(period, controller.signal)
      .then((data) => {
        if (controller.signal.aborted) return
        setReport(data)
        setError('')
      })
      .catch((err) => {
        if (!controller.signal.aborted) setError(err instanceof ApiError ? err.message : 'Could not load analytics.')
      })
    return () => controller.abort()
  }, [period, refresh, retry])

  const data = report?.period === period ? report : null
  return (
    <>
      <header className="page-head">
        <button className="btn ghost back" onClick={onBack}>← Today</button>
        <div className="analytics-header">
          <h1>Analytics</h1>
          <div className="seg" role="group" aria-label="Analytics period">
            {PERIODS.map(({ value, label }) => (
              <button key={value} aria-pressed={period === value} onClick={() => {
                if (value !== period) {
                  setError('')
                  setPeriod(value)
                }
              }}>
                {label}
              </button>
            ))}
          </div>
        </div>
      </header>
      {error && (
        <div className="error" role="alert">
          <p>{error}{data && ' Showing the figures loaded earlier.'}</p>
          <button className="btn" onClick={() => { setError(''); setRetry(retry + 1) }}>Retry</button>
        </div>
      )}
      {/* A failed refresh keeps the report already on screen. */}
      {data ? (
        <>
          <Overview summary={data.summary} />
          <Trends key={period} report={data} />
          <SkillProfile refresh={refresh} />
          <RankHistory report={data} onBoss={onBoss} />
        </>
      ) : !error && <p className="status" role="status">Loading analytics…</p>}
    </>
  )
}
