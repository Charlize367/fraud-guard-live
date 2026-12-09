import { Link, useParams } from 'react-router-dom'
import {
  AlertTriangle,
  CheckCircle2,
  CircleHelp,
  FileText,
  Info,
  ShieldCheck,
  UserCheck,
} from 'lucide-react'
import { useEvaluations } from '../context/EvaluationContext'

export function EvaluationResults() {
  const { invoiceId } = useParams()
  const { records } = useEvaluations()
  const record = records.find((item) => item.invoice_id === Number(invoiceId))

  if (!record) {
    return (
      <div className="mx-auto max-w-2xl rounded-lg border border-slate-200 bg-white px-6 py-14 text-center shadow-sm">
        <Info className="mx-auto text-slate-400" size={28} />
        <h1 className="mt-3 text-lg font-semibold">Evaluation result unavailable</h1>
        <p className="mt-2 text-sm text-slate-500">
          This page is available after a successful evaluation. It also cannot restore a result after a full page refresh because evaluation history is currently held in application memory.
        </p>
        <Link to="/submit" className="mt-5 inline-block rounded-md bg-slate-900 px-4 py-2 text-sm font-semibold text-white">
          New evaluation
        </Link>
      </div>
    )
  }

  const flaggedReasons = record.flagged_reasons ?? []
  const summary = record.summary
  const kmeans = record.predictions?.kmeans
  const logistic = record.predictions?.logistic_regression
  const decisionTree = record.predictions?.decision_tree

  return (
    <div className="mx-auto max-w-6xl space-y-6 pb-10">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-slate-500">Evaluation result</p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight">
            Invoice {summary?.invoice_number ? `#${summary.invoice_number}` : `#${record.invoice_id}`}
          </h1>
        </div>

        <span className="inline-flex items-center rounded-full border border-amber-200 bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-800">
          <UserCheck size={14} className="mr-1.5" />
          Human review mandatory
        </span>
      </div>

      <section className="rounded-lg border border-slate-200 bg-white shadow-sm">
        <div className="border-b border-slate-200 px-5 py-4">
          <h2 className="text-sm font-semibold">Invoice summary</h2>
        </div>
        <div className="grid gap-px bg-slate-200 sm:grid-cols-2 lg:grid-cols-4">
          <SummaryItem label="Invoice number" value={summary?.invoice_number ?? 'Not provided'} />
          <SummaryItem label="Supplier" value={summary?.supplier_name ?? 'Not provided'} />
          <SummaryItem
            label="Invoice amount"
            value={formatAmount(summary?.invoice_amount, summary?.currency)}
          />
          <SummaryItem label="Invoice ID" value={String(record.invoice_id)} />
        </div>
      </section>

      <section className="grid gap-4 lg:grid-cols-[1fr_280px]">
        <div className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-start justify-between gap-4">
            <div>
              <p className="text-sm font-medium text-slate-500">Overall evaluation</p>
              <p className="mt-2 text-3xl font-semibold tracking-tight">
                {(record.risk_score * 100).toFixed(2)}%
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Logistic Regression fraud probability
              </p>
            </div>
            <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-slate-100">
              <ShieldCheck size={20} className="text-slate-700" />
            </div>
          </div>

          <p className="mt-4 text-xs leading-5 text-slate-500">
            This percentage is a model probability, not an approved risk category or a composite score.
          </p>
        </div>

        <div className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center text-sm font-semibold">
            <UserCheck size={17} className="mr-2 text-slate-700" />
            Review status
          </div>
          <p className="mt-4 text-sm text-slate-700">Human review is required</p>
          <p className="mt-1 text-xs leading-5 text-slate-500">
            No model prediction is an automatic final decision.
          </p>
        </div>
      </section>

      <section className="rounded-lg border border-slate-200 bg-white shadow-sm">
        <div className="border-b border-slate-200 px-5 py-4">
          <h2 className="text-sm font-semibold">Flagged reasons</h2>
        </div>
        {flaggedReasons.length === 0 ? (
          <div className="flex items-center px-5 py-5 text-sm text-slate-600">
            <CheckCircle2 size={17} className="mr-2 text-emerald-600" />
            No flagged reasons were returned.
          </div>
        ) : (
          <ul className="divide-y divide-slate-100">
            {flaggedReasons.map((reason, index) => (
              <li key={`${reason}-${index}`} className="flex items-start px-5 py-4 text-sm text-slate-700">
                <AlertTriangle size={16} className="mr-3 mt-0.5 shrink-0 text-amber-600" />
                {reason}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="space-y-3">
        <div>
          <h2 className="text-sm font-semibold">Individual model predictions</h2>
          <p className="mt-1 text-xs text-slate-500">
            The outputs below are separate and are not combined into one score.
          </p>
        </div>

        <div className="grid gap-4 lg:grid-cols-3">
          <ModelCard
            title="K-Means"
            subtitle="Anomaly pattern detection"
            icon={<CircleHelp size={18} />}
          >
            {kmeans ? (
              <>
                <Metric label="Cluster" value={String(kmeans.cluster[0])} />
                <Metric label="Anomaly distance" value={formatFixed(kmeans.anomaly_distance[0], 6)} />
                <Metric label="Saved threshold" value={formatFixed(kmeans.anomaly_threshold[0], 6)} />
                <StatusMetric
                  label="Anomaly status"
                  value={kmeans.is_anomaly[0] ? 'Anomaly detected' : 'Within saved threshold'}
                  tone={kmeans.is_anomaly[0] ? 'warning' : 'success'}
                />
                <Explanation>
                  K-Means compares this invoice’s assigned-cluster distance with the saved threshold for that cluster.
                </Explanation>
              </>
            ) : (
              <MissingModelData modelName="K-Means" />
            )}
          </ModelCard>

          <ModelCard
            title="Logistic Regression"
            subtitle="Fraud probability classifier"
            icon={<ShieldCheck size={18} />}
          >
            {logistic ? (
              <>
                <Metric
                  label="Predicted class"
                  value={formatPredictedClass(logistic.predicted_class[0])}
                />
                <Metric
                  label="Fraud probability"
                  value={formatProbability(logistic.fraud_probability[0])}
                />
                <Explanation>
                  Logistic Regression predicts a fraud-class probability. This output is not presented as an approved risk category.
                </Explanation>
              </>
            ) : (
              <MissingModelData modelName="Logistic Regression" />
            )}
          </ModelCard>

          <ModelCard
            title="Decision Tree"
            subtitle="Separate classification model"
            icon={<FileText size={18} />}
          >
            {decisionTree ? (
              <>
                <Metric
                  label="Predicted class"
                  value={formatPredictedClass(decisionTree.predicted_class[0])}
                />
                <Metric
                  label="Fraud probability"
                  value={formatProbability(decisionTree.fraud_probability[0])}
                />
                <Explanation>
                  Decision Tree provides its own predicted class and probability. It does not modify or combine with the other model outputs.
                </Explanation>
              </>
            ) : (
              <MissingModelData modelName="Decision Tree" />
            )}
          </ModelCard>
        </div>
      </section>

      <div className="flex items-start rounded-lg border border-slate-300 bg-slate-50 p-4 text-sm text-slate-700">
        <AlertTriangle size={18} className="mr-3 shrink-0" />
        <p>
          <strong>Human review is required.</strong> The model outputs provide investigation support and do not replace a reviewer’s decision.
        </p>
      </div>
    </div>
  )
}

function SummaryItem({ label, value }: { label: string; value: string }) {
  return (
    <div className="bg-white px-5 py-4">
      <p className="text-xs text-slate-500">{label}</p>
      <p className="mt-1 text-sm font-semibold text-slate-900">{value}</p>
    </div>
  )
}

function ModelCard({
  title,
  subtitle,
  icon,
  children,
}: {
  title: string
  subtitle: string
  icon: React.ReactNode
  children: React.ReactNode
}) {
  return (
    <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
      <div className="flex items-start">
        <div className="mr-3 flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-slate-100 text-slate-700">
          {icon}
        </div>
        <div>
          <h3 className="text-sm font-semibold">{title}</h3>
          <p className="mt-1 text-xs text-slate-500">{subtitle}</p>
        </div>
      </div>
      <div className="mt-5 space-y-3">{children}</div>
    </section>
  )
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="border-t border-slate-100 pt-3">
      <p className="text-xs text-slate-500">{label}</p>
      <p className="mt-1 text-sm font-semibold text-slate-900">{value}</p>
    </div>
  )
}

function StatusMetric({
  label,
  value,
  tone,
}: {
  label: string
  value: string
  tone: 'warning' | 'success'
}) {
  return (
    <div className="border-t border-slate-100 pt-3">
      <p className="text-xs text-slate-500">{label}</p>
      <span className={`mt-1 inline-flex rounded-full px-2 py-1 text-xs font-medium ${tone === 'warning' ? 'bg-amber-50 text-amber-800' : 'bg-emerald-50 text-emerald-700'}`}>
        {value}
      </span>
    </div>
  )
}

function Explanation({ children }: { children: React.ReactNode }) {
  return <p className="border-t border-slate-100 pt-3 text-xs leading-5 text-slate-500">{children}</p>
}

function MissingModelData({ modelName }: { modelName: string }) {
  return (
    <div className="rounded-md border border-slate-200 bg-slate-50 p-4">
      <p className="text-sm font-medium text-slate-700">{modelName} data unavailable</p>
      <p className="mt-1 text-xs leading-5 text-slate-500">
        The backend response did not include this model’s output.
      </p>
    </div>
  )
}

function formatAmount(amount?: number, currency?: string) {
  if (amount === undefined || !Number.isFinite(amount)) return 'Not provided'
  return `${currency?.trim() || ''} ${amount.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`.trim()
}

function formatProbability(probability: number | null | undefined) {
  if (probability === null || probability === undefined) return 'Not returned'

  const numeric = Number(probability)
  return Number.isFinite(numeric) ? `${(numeric * 100).toFixed(2)}%` : 'Not returned'
}

function formatPredictedClass(predictedClass: number) {
  return predictedClass === 1 ? 'Fraud (1)' : predictedClass === 0 ? 'Legitimate (0)' : `Unknown (${predictedClass})`
}

function formatFixed(value: unknown, decimals: number) {
  if (Array.isArray(value)) value = value[0]
  const numeric = Number(value)
  return Number.isFinite(numeric) ? numeric.toFixed(decimals) : 'Not returned'
}
