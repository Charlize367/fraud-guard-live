import { useState } from 'react'
import axios from 'axios'
import { submitInvoice } from '../services/invoices'
import type {
  InvoiceEvaluationResponse,
  InvoiceSubmissionRequest,
} from '../types/invoice'

export function useEvaluation() {
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<InvoiceEvaluationResponse | null>(null)

  async function submit(request: InvoiceSubmissionRequest) {
    setIsLoading(true)
    setError(null)

    try {
      const evaluation = await submitInvoice(request)
      setResult(evaluation)
      return evaluation
    } catch (caughtError) {
      if (axios.isAxiosError(caughtError)) {
        const response = caughtError.response
        const status = response?.status
        const detail = response?.data?.detail

        let message: string

        if (typeof detail === 'string') {
          message = detail
        } else if (Array.isArray(detail)) {
          message = detail
            .map((item) => {
              if (typeof item !== 'object' || item === null) return String(item)

              const validation = item as { loc?: (string | number)[]; msg?: string }
              const field = validation.loc
                ?.filter((part) => part !== 'body')
                .join('.')

              return field && validation.msg
                ? `${field}: ${validation.msg}`
                : validation.msg ?? 'Invalid submission data.'
            })
            .join(' ')
        } else {
          message = 'The invoice could not be submitted.'
        }

        setError(status ? `Submission failed (${status}). ${message}` : message)
      } else {
        setError('The invoice could not be evaluated.')
      }

      setResult(null)
      return null
    } finally {
      setIsLoading(false)
    }
  }

  return { isLoading, error, result, submit }
}
