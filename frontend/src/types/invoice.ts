export interface CompanyOption {
  company_id: number
  company_name: string
}

export interface VendorOption {
  vendor_id: number
  vendor_name: string
}

export interface InvoiceSubmissionRequest {
  company_id: number
  vendor_id: number
  purchase_order_id?: number
  invoice_number: string
  supplier_name: string
  invoice_date: string
  due_date?: string
  subtotal?: number
  tax_amount?: number
  invoice_amount: number
  currency: string
}

export interface InvoiceEvaluationRequest {
  company_id: number
  invoice_id: number
  vendor_id: number
  invoice_amount: number
}

export interface InvoiceSummary {
  invoice_number?: string
  supplier_name?: string
  invoice_amount?: number
  currency?: string
}

export interface KMeansPrediction {
  cluster: number[]
  anomaly_distance: number[]
  anomaly_threshold: number[]
  is_anomaly: boolean[]
}

export interface ClassificationPrediction {
  predicted_class: number[]
  fraud_probability: (number | null)[]
}

export interface InvoicePredictions {
  kmeans?: KMeansPrediction
  logistic_regression?: ClassificationPrediction
  decision_tree?: ClassificationPrediction
}

export interface InvoiceEvaluationResponse {
  invoice_id: number
  risk_score: number
  risk_level?: 'LOW' | 'MEDIUM' | 'HIGH'
  flagged_reasons?: string[]
  requires_human_review: boolean
  predictions?: InvoicePredictions
}

export interface EvaluationRecord extends InvoiceEvaluationResponse {
  evaluated_at: string
  summary?: InvoiceSummary
}

export interface AnalysisHistoryRecord {
  risk_assessment_id: number
  invoice_id: number
  invoice_number: string
  supplier_name: string
  risk_score: number
  risk_level: string
  assessment_status: string
  assessed_at: string
}
