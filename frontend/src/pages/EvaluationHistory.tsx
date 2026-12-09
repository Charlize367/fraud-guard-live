import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import axios from 'axios'
import { AlertCircle, History, LoaderCircle } from 'lucide-react'
import { getAnalysisHistory } from '../services/invoices'
import type { AnalysisHistoryRecord } from '../types/invoice'

export function EvaluationHistory() {
  const [records, setRecords] = useState<AnalysisHistoryRecord[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  async function loadHistory() {
    setLoading(true)
    setError(null)

    try {
      const history = await getAnalysisHistory()
      setRecords(history)
    } catch (caughtError) {
      if (axios.isAxiosError(caughtError)) {
        const detail = caughtError.response?.data?.detail
        setError(typeof detail === 'string' ? detail : 'Could not load analysis history.')
      } else {
        setError('Could not load analysis history.')
      }
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void loadHistory()
  }, [])

  return (
    <div className="space-y-6">
      <div>
        <p className="text-sm font-medium text-slate-500">Review archive</p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight">Analysis history</h1>
      </div>

      <section className="overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
        {loading ? (
          <div className="flex items-center justify-center px-5 py-16 text-sm text-slate-500">
            <LoaderCircle size={18} className="mr-2 animate-spin" />
            Loading analysis history...
          </div>
        ) : error ? (
          <div className="px-5 py-12 text-center">
            <AlertCircle className="mx-auto text-red-500" size={28} />
            <p className="mt-3 text-sm font-medium text-slate-800">Unable to load history</p>
            <p className="mt-1 text-sm text-slate-500">{error}</p>
            <button
              type="button"
              onClick={() => void loadHistory()}
              className="mt-5 rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800"
            >
              Try again
            </button>
          </div>
        ) : records.length === 0 ? (
          <div className="px-5 py-16 text-center">
            <History className="mx-auto text-slate-300" size={28} />
            <p className="mt-3 text-sm font-medium">No analysis history</p>
            <p className="mt-1 text-sm text-slate-500">Saved invoice assessments will appear here.</p>
            <Link to="/submit" className="mt-5 inline-block rounded-md bg-slate-900 px-4 py-2 text-sm font-semibold text-white">
              Submit an invoice
            </Link>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-500">
                <tr>
                  <th className="px-5 py-3 font-medium">Invoice</th>
                  <th className="px-5 py-3 font-medium">Supplier</th>
                  <th className="px-5 py-3 font-medium">Risk score</th>
                  <th className="px-5 py-3 font-medium">Risk level</th>
                  <th className="px-5 py-3 font-medium">Status</th>
                  <th className="px-5 py-3 font-medium">Assessed</th>
                  <th className="px-5 py-3 font-medium">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {records.map((record) => (
                  <tr key={record.risk_assessment_id}>
                    <td className="px-5 py-4 font-semibold">#{record.invoice_number}</td>
                    <td className="px-5 py-4 text-slate-700">{record.supplier_name}</td>
                    <td className="px-5 py-4 font-medium">{formatRiskScore(record.risk_score)}</td>
                    <td className="px-5 py-4">{record.risk_level}</td>
                    <td className="px-5 py-4">{record.assessment_status}</td>
                    <td className="px-5 py-4 text-slate-600">{formatAssessedAt(record.assessed_at)}</td>
                    <td className="px-5 py-4">
                      <Link className="font-medium text-slate-700" to={`/results/${record.invoice_id}`}>
                        View
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}

function formatRiskScore(score: number) {
  const numeric = Number(score)
  return Number.isFinite(numeric) ? `${numeric.toFixed(2)} / 100` : 'Not available'
}

function formatAssessedAt(value: string) {
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleString()
}
