import { useState, useEffect, useCallback } from 'react'
import { Link } from 'react-router-dom'
import { Bar, Line } from 'react-chartjs-2'
import {
  Chart as ChartJS, BarElement, LineElement, PointElement,
  CategoryScale, LinearScale, Filler, Tooltip, Legend,
} from 'chart.js'
import { analyticsApi } from '../services/api.js'
import { useAuth } from '../context/AuthContext.jsx'
import { ToastContainer, toast } from '../components/Toast.jsx'
import EmployeePanel from '../components/EmployeePanel.jsx'
import { BIZ_META, SUG_CONFIG, titleCase } from '../constants.js'

ChartJS.register(BarElement, LineElement, PointElement, CategoryScale, LinearScale, Filler, Tooltip, Legend)

const TREND_STYLE = {
  Improving:           { bar: 'bg-green-500', text: 'text-green-700', icon: '↗' },
  Stable:              { bar: 'bg-blue-500',  text: 'text-blue-700',  icon: '→' },
  Declining:           { bar: 'bg-red-500',   text: 'text-red-700',   icon: '↘' },
  'Insufficient Data': { bar: 'bg-gray-300',  text: 'text-gray-500',  icon: '?' },
}

// ── small pieces ──────────────────────────────────────────────
function Kpi({ label, value, sub, tone = 'text-gray-900', delay = 0 }) {
  return (
    <div className="card p-5 animate-fade-in" style={{ animationDelay: `${delay}ms` }}>
      <p className="text-xs font-semibold text-gray-400 uppercase tracking-wide">{label}</p>
      <p className={`text-3xl font-extrabold mt-1 ${tone}`}>{value}</p>
      {sub && <p className="text-xs text-gray-500 mt-1">{sub}</p>}
    </div>
  )
}

function GrowBar({ pct, className }) {
  const [w, setW] = useState(0)
  useEffect(() => {
    const t = setTimeout(() => setW(pct), 80)
    return () => clearTimeout(t)
  }, [pct])
  return <div className={`h-full ${className}`} style={{ width: `${w}%`, transition: 'width 0.7s ease-out' }} />
}

function PersonRow({ p, i, onOpen }) {
  const cfg = SUG_CONFIG[p.suggestion] || {}
  return (
    <button
      onClick={() => onOpen(p.employee_id)}
      className="w-full flex items-center justify-between gap-3 py-2.5 px-2 rounded-lg hover:bg-slate-50 transition-colors duration-150 text-left animate-fade-in"
      style={{ animationDelay: `${i * 50}ms` }}
    >
      <div className="min-w-0">
        <p className="text-sm font-semibold text-gray-900 truncate">{p.name}</p>
        <p className="text-xs text-gray-400">{p.employee_id} · {titleCase(p.role)}</p>
      </div>
      <div className="flex items-center gap-2 flex-shrink-0">
        {p.suggestion && (
          <span className={`text-[11px] px-2 py-0.5 rounded-full font-semibold ${cfg.badge || 'bg-gray-100 text-gray-600'}`}>
            {p.suggestion}
          </span>
        )}
        <span className="text-sm font-bold text-gray-900 w-12 text-right">{p.score.toFixed(1)}</span>
      </div>
    </button>
  )
}

function Skeleton() {
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {[0, 1, 2, 3].map(i => <div key={i} className="skeleton" style={{ height: 104 }} />)}
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="skeleton" style={{ height: 300 }} />
        <div className="skeleton" style={{ height: 300 }} />
      </div>
      <div className="skeleton" style={{ height: 240 }} />
    </div>
  )
}

// ── page ──────────────────────────────────────────────────────
export default function TeamAnalytics() {
  const { business } = useAuth()
  const [team,      setTeam]      = useState(null)
  const [log,       setLog]       = useState(null)
  const [loading,   setLoading]   = useState(true)
  const [selected,  setSelected]  = useState(null)

  const load = useCallback(async () => {
    try {
      const [t, d] = await Promise.all([analyticsApi.team(), analyticsApi.decisions(20)])
      setTeam(t.data)
      setLog(d.data)
    } catch {
      toast.error('Failed to load analytics')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { load() }, [load])

  const biz = BIZ_META[business?.business_type] || { icon: '🏢', name: business?.business_type }
  const latest = team?.team_trend?.at(-1)
  const mom    = team?.month_over_month
  const dstats = team?.decisions
  const trendTotal = team ? Object.values(team.trend_mix).reduce((a, b) => a + b, 0) : 0
  const isEmpty = team && team.roles.length === 0

  const roleChart = team && {
    labels: team.roles.map(r => titleCase(r.role)),
    datasets: [{
      label: 'Average score',
      data: team.roles.map(r => r.avg_score ?? 0),
      backgroundColor: '#3b82f6',
      borderRadius: 6,
      maxBarThickness: 28,
    }],
  }

  const trendChart = team && {
    labels: team.team_trend.map(t => t.month),
    datasets: [{
      label: 'Team average',
      data: team.team_trend.map(t => t.average_score),
      borderColor: '#3b82f6',
      backgroundColor: 'rgba(59,130,246,0.08)',
      tension: 0.4,
      fill: true,
      pointRadius: 4,
    }],
  }

  const chartOpts = horizontal => ({
    responsive: true,
    maintainAspectRatio: false,
    indexAxis: horizontal ? 'y' : 'x',
    animation: { duration: 800, easing: 'easeInOutQuart' },
    plugins: { legend: { display: false } },
    scales: {
      [horizontal ? 'x' : 'y']: { min: 0, max: 100, ticks: { font: { size: 11 } } },
      [horizontal ? 'y' : 'x']: { grid: { display: false }, ticks: { font: { size: 11 } } },
    },
  })

  return (
    <div className="min-h-screen bg-slate-50">
      <ToastContainer />

      {/* ── NAVBAR ───────────────────────────────────────────── */}
      <nav className="bg-white border-b border-gray-200 sticky top-0 z-30 shadow-sm">
        <div className="max-w-7xl mx-auto px-4 h-14 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <Link to="/dashboard" className="text-sm text-gray-500 hover:text-gray-900 px-2 py-1 rounded-lg hover:bg-gray-100 transition-all duration-150">
              ← Dashboard
            </Link>
            <span className="text-gray-300">|</span>
            <span className="text-blue-600 font-bold">Team Analytics</span>
          </div>
          <span className="text-sm bg-blue-50 text-blue-700 px-2.5 py-1 rounded-full font-medium">
            {biz.icon} {business?.business_name}
          </span>
        </div>
      </nav>

      <div className="max-w-7xl mx-auto px-4 py-6">
        {loading ? <Skeleton /> : isEmpty ? (
          <div className="card p-12 text-center animate-fade-in">
            <div className="text-6xl mb-4">📊</div>
            <h3 className="text-lg font-bold text-gray-900 mb-2">No analytics yet</h3>
            <p className="text-gray-500 text-sm mb-6">Upload at least one month of performance data to see team analytics.</p>
            <Link to="/dashboard" className="btn btn-primary">Go to upload</Link>
          </div>
        ) : team && (
          <div className="space-y-5">

            {/* ── KPIs ───────────────────────────────────────── */}
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
              <Kpi
                label="Team average (latest month)"
                value={latest ? latest.average_score.toFixed(1) : '—'}
                sub={latest ? `${latest.month} · ${latest.employees} employees` : 'No data'}
              />
              <Kpi
                label="Change vs previous month"
                value={mom ? `${mom.change > 0 ? '+' : ''}${mom.change.toFixed(1)}` : '—'}
                tone={!mom ? 'text-gray-400' : mom.change >= 0 ? 'text-green-600' : 'text-red-600'}
                sub={mom ? `${mom.previous_month} → ${mom.latest_month}` : 'Needs 2 months of data'}
                delay={50}
              />
              <Kpi
                label="Needs attention"
                value={team.needs_attention.length}
                tone={team.needs_attention.length ? 'text-red-600' : 'text-green-600'}
                sub="Under review or declining"
                delay={100}
              />
              <Kpi
                label="Override rate"
                value={dstats?.override_rate != null ? `${dstats.override_rate}%` : '—'}
                tone="text-amber-600"
                sub={dstats?.total ? `${dstats.overrides} of ${dstats.overrides + dstats.agreements} decisions` : 'No decisions recorded yet'}
                delay={150}
              />
            </div>

            {/* ── charts ─────────────────────────────────────── */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              <div className="card p-5 animate-fade-in" style={{ animationDelay: '200ms' }}>
                <h3 className="text-sm font-bold text-gray-900 mb-4">Average score by role</h3>
                <div style={{ height: Math.max(180, team.roles.length * 48) }}>
                  <Bar data={roleChart} options={chartOpts(true)} />
                </div>
              </div>
              <div className="card p-5 animate-fade-in" style={{ animationDelay: '250ms' }}>
                <h3 className="text-sm font-bold text-gray-900 mb-4">Team trend (last 12 months)</h3>
                <div style={{ height: 220 }}>
                  <Line data={trendChart} options={chartOpts(false)} />
                </div>
                <div className="mt-4">
                  <p className="text-xs font-semibold text-gray-400 uppercase tracking-wide mb-2">Individual trends</p>
                  <div className="flex h-3 rounded-full overflow-hidden bg-gray-100">
                    {Object.entries(team.trend_mix).map(([k, v]) =>
                      v > 0 && <GrowBar key={k} pct={(v / trendTotal) * 100} className={TREND_STYLE[k].bar} />
                    )}
                  </div>
                  <div className="flex flex-wrap gap-x-4 gap-y-1 mt-2">
                    {Object.entries(team.trend_mix).map(([k, v]) => (
                      <span key={k} className={`text-xs font-medium ${TREND_STYLE[k].text}`}>
                        {TREND_STYLE[k].icon} {k}: {v}
                      </span>
                    ))}
                  </div>
                </div>
              </div>
            </div>

            {/* ── role table ─────────────────────────────────── */}
            <div className="card p-5 animate-fade-in" style={{ animationDelay: '300ms' }}>
              <h3 className="text-sm font-bold text-gray-900 mb-4">Suggestions by role</h3>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-xs text-gray-400 border-b border-gray-100 uppercase tracking-wide">
                      <th className="text-left pb-3 font-semibold">Role</th>
                      <th className="text-center pb-3 font-semibold">People</th>
                      <th className="text-center pb-3 font-semibold">Avg score</th>
                      <th className="text-left pb-3 font-semibold w-1/2">Hike / Retain / Under Review</th>
                    </tr>
                  </thead>
                  <tbody>
                    {team.roles.map((r, i) => {
                      const n = r.hike + r.retain + r.under_review || 1
                      return (
                        <tr key={r.role} className="border-b border-gray-50 animate-fade-in" style={{ animationDelay: `${i * 40}ms` }}>
                          <td className="py-3 font-semibold text-gray-900">{titleCase(r.role)}</td>
                          <td className="py-3 text-center text-gray-600">{r.headcount}</td>
                          <td className="py-3 text-center font-bold text-gray-900">{r.avg_score?.toFixed(1) ?? '—'}</td>
                          <td className="py-3">
                            <div className="flex h-2.5 rounded-full overflow-hidden bg-gray-100">
                              <GrowBar pct={(r.hike / n) * 100}         className="bg-green-500" />
                              <GrowBar pct={(r.retain / n) * 100}       className="bg-yellow-400" />
                              <GrowBar pct={(r.under_review / n) * 100} className="bg-red-500" />
                            </div>
                            <p className="text-[11px] text-gray-400 mt-1">{r.hike} / {r.retain} / {r.under_review}</p>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            </div>

            {/* ── people ─────────────────────────────────────── */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              <div className="card p-5 animate-fade-in" style={{ animationDelay: '350ms' }}>
                <h3 className="text-sm font-bold text-gray-900 mb-2">🏆 Top performers</h3>
                {team.top_performers.length === 0
                  ? <p className="text-sm text-gray-400 py-4 text-center">No scored employees yet</p>
                  : team.top_performers.map((p, i) => <PersonRow key={p.employee_id} p={p} i={i} onOpen={setSelected} />)}
              </div>
              <div className="card p-5 animate-fade-in" style={{ animationDelay: '400ms' }}>
                <h3 className="text-sm font-bold text-gray-900 mb-2">⚠️ Needs attention</h3>
                {team.needs_attention.length === 0
                  ? <p className="text-sm text-green-600 py-4 text-center">Nobody is under review or declining 🎉</p>
                  : team.needs_attention.map((p, i) => <PersonRow key={p.employee_id} p={p} i={i} onOpen={setSelected} />)}
              </div>
            </div>

            {/* ── decision log ───────────────────────────────── */}
            <div className="card p-5 animate-fade-in" style={{ animationDelay: '450ms' }}>
              <div className="flex items-center justify-between mb-4">
                <h3 className="text-sm font-bold text-gray-900">Recent decisions</h3>
                {dstats?.total > 0 && (
                  <span className="text-xs text-gray-500">
                    {dstats.agreements} agreed · {dstats.overrides} overridden
                  </span>
                )}
              </div>
              {!log?.items?.length ? (
                <p className="text-sm text-gray-400 text-center py-6">
                  No decisions yet. Open an employee and use <strong>Record Decision</strong> to log what you decided.
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="text-xs text-gray-400 border-b border-gray-100 uppercase tracking-wide">
                        <th className="text-left pb-3 font-semibold">Date</th>
                        <th className="text-left pb-3 font-semibold">Employee</th>
                        <th className="text-center pb-3 font-semibold">System</th>
                        <th className="text-center pb-3 font-semibold">Decided</th>
                        <th className="text-left pb-3 font-semibold">Reason</th>
                      </tr>
                    </thead>
                    <tbody>
                      {log.items.map((d, i) => (
                        <tr
                          key={d.id}
                          onClick={() => setSelected(d.employee_id)}
                          className="border-b border-gray-50 hover:bg-gray-50 cursor-pointer transition-colors duration-150 animate-fade-in"
                          style={{ animationDelay: `${i * 30}ms` }}
                        >
                          <td className="py-2.5 text-xs text-gray-500 whitespace-nowrap">
                            {new Date(d.created_at).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}
                          </td>
                          <td className="py-2.5">
                            <p className="font-semibold text-gray-900">{d.name}</p>
                            <p className="text-xs text-gray-400">{d.employee_id}</p>
                          </td>
                          <td className="py-2.5 text-center text-xs text-gray-600">{d.system_suggestion || '—'}</td>
                          <td className="py-2.5 text-center">
                            <span className={`text-xs px-2 py-0.5 rounded-full font-semibold ${d.is_override ? 'bg-amber-100 text-amber-800' : 'bg-blue-50 text-blue-700'}`}>
                              {d.final_decision}
                            </span>
                          </td>
                          <td className="py-2.5 text-xs text-gray-600 max-w-xs truncate">{d.reason || '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            <p className="text-xs text-gray-400 text-center italic">
              ⚠️ Advisory only. All employment decisions remain with authorised personnel.
            </p>
          </div>
        )}
      </div>

      {selected && (
        <EmployeePanel
          employeeId={selected}
          onClose={() => setSelected(null)}
          onUpdate={load}
        />
      )}
    </div>
  )
}
