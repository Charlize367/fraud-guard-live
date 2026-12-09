import { api } from './api'
import type {
  CompanyOption,
  InvoiceEvaluationRequest,
  InvoiceEvaluationResponse,
  InvoiceSubmissionRequest,
  VendorOption,
  AnalysisHistoryRecord,
} from '../types/invoice'

export async function evaluateInvoice(
  request: InvoiceEvaluationRequest,
): Promise<InvoiceEvaluationResponse> {
  const response = await api.post<InvoiceEvaluationResponse>(
    '/invoices/evaluate',
    request,
  )
  return response.data
}

export async function getCompanies(): Promise<CompanyOption[]> {
  const response = await api.get<CompanyOption[]>('/invoices/companies')
  return response.data
}

export async function getVendors(companyId: number): Promise<VendorOption[]> {
  const response = await api.get<VendorOption[]>(
    `/invoices/companies/${companyId}/vendors`,
  )
  return response.data
}

export async function submitInvoice(
  request: InvoiceSubmissionRequest,
): Promise<InvoiceEvaluationResponse> {
  const response = await api.post<InvoiceEvaluationResponse>(
    '/invoices/submit',
    request,
  )
  return response.data
}

export async function getAnalysisHistory(): Promise<AnalysisHistoryRecord[]> {
  const response = await api.get<AnalysisHistoryRecord[]>(
    '/invoices/analysis-history',
  )
  return response.data
}
