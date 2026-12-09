import { createContext, useContext, useState, type ReactNode } from 'react'
import type { EvaluationRecord, InvoiceEvaluationResponse, InvoiceSummary } from '../types/invoice'

interface EvaluationContextValue {
  records: EvaluationRecord[]
  addRecord: (result: InvoiceEvaluationResponse, summary?: InvoiceSummary) => void
}

const EvaluationContext = createContext<EvaluationContextValue | null>(null)

export function EvaluationProvider({ children }: { children: ReactNode }) {
  const [records, setRecords] = useState<EvaluationRecord[]>([])

  function addRecord(result: InvoiceEvaluationResponse, summary?: InvoiceSummary) {
    setRecords((current) => [
      { ...result, summary, evaluated_at: new Date().toISOString() },
      ...current,
    ])
  }

  return (
    <EvaluationContext.Provider value={{ records, addRecord }}>
      {children}
    </EvaluationContext.Provider>
  )
}

export function useEvaluations() {
  const context = useContext(EvaluationContext)
  if (!context) throw new Error('useEvaluations must be used within EvaluationProvider')
  return context
}
