import { Link } from 'react-router-dom'
import { ClipboardCheck, SearchCheck, Upload } from 'lucide-react'
import { useEvaluations } from '../context/EvaluationContext'

export function Dashboard() {
  const { records } = useEvaluations()
  const reviewCount = records.filter((record) => record.requires_human_review).length

  return (
    <div className="space-y-6">
      <div>
        <p className="text-sm font-medium text-slate-500">Overview</p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight">Invoice evaluation dashboard</h1>
      </div>

      <div className="grid gap-4 md:grid-cols-3">
        <Metric label="Evaluated invoices" value={records.length} icon={ClipboardCheck} />
        <Metric label="Requiring human review" value={reviewCount} icon={SearchCheck} />
        <div className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
          <p className="text-sm font-medium text-slate-600">New evaluation</p>
          <Link to="/submit" className="mt-4 inline-flex items-center text-sm font-semibold text-slate-950">
            <Upload size={16} className="mr-2" /> Submit invoice
          </Link>
        </div>
      </div>

      <section className="overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
        <div className="border-b border-slate-200 px-5 py-4">
          <h2 className="text-sm font-semibold">Recent evaluation activity</h2>
        </div>
        {records.length === 0 ? (
          <div className="px-5 py-14 text-center">
            <ClipboardCheck className="mx-auto text-slate-300" size={28} />
            <p className="mt-3 text-sm font-medium">No evaluations available</p>
            <p className="mt-1 text-sm text-slate-500">Results will appear here after a successful backend evaluation.</p>
          </div>
        ) : (
          <div className="divide-y divide-slate-100">
            {records.slice(0, 5).map((record) => (
              <Link key={record.invoice_id} to={`/results/${record.invoice_id}`} className="flex items-center justify-between px-5 py-4 hover:bg-slate-50">
                <div>
                  <p className="text-sm font-semibold">Invoice #{record.invoice_id}</p>
                  <p className="mt-1 text-xs text-slate-500">Evaluated {new Date(record.evaluated_at).toLocaleString()}</p>
                </div>
                <span className="rounded-full bg-amber-50 px-2.5 py-1 text-xs font-medium text-amber-700">Human review required</span>
              </Link>
            ))}
          </div>
        )}
      </section>
    </div>
  )
}

function Metric({ label, value, icon: Icon }: { label: string; value: number; icon: typeof ClipboardCheck }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
      <div className="flex items-center justify-between">
        <p className="text-sm font-medium text-slate-600">{label}</p>
        <Icon size={18} className="text-slate-400" />
      </div>
      <p className="mt-5 text-3xl font-semibold tracking-tight">{value}</p>
    </div>
  )
}
