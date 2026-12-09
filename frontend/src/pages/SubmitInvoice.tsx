import { useEffect, useRef, useState, type DragEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  AlertCircle,
  CheckCircle2,
  FileText,
  LoaderCircle,
  Trash2,
  Upload,
} from 'lucide-react'
import { useEvaluation } from '../hooks/useEvaluation'
import { useEvaluations } from '../context/EvaluationContext'
import { getCompanies, getVendors } from '../services/invoices'
import type { CompanyOption, VendorOption } from '../types/invoice'

interface ExtractedInvoiceFields {
  invoiceNumber: string
  supplierName: string
  invoiceDate: string
  dueDate: string
  purchaseOrderNumber: string
  subtotal: string
  taxAmount: string
  totalAmount: string
  currency: string
}

const emptyExtractedFields: ExtractedInvoiceFields = {
  invoiceNumber: '',
  supplierName: '',
  invoiceDate: '',
  dueDate: '',
  purchaseOrderNumber: '',
  subtotal: '',
  taxAmount: '',
  totalAmount: '',
  currency: 'USD',
}

export function SubmitInvoice() {
  const navigate = useNavigate()
  const fileInputRef = useRef<HTMLInputElement>(null)
  const { isLoading, error, submit } = useEvaluation()
  const { addRecord } = useEvaluations()

  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [fileError, setFileError] = useState<string | null>(null)
  const [isDragging, setIsDragging] = useState(false)
  const [extracted, setExtracted] = useState<ExtractedInvoiceFields>(emptyExtractedFields)
  const [reviewing, setReviewing] = useState(false)
  const [confirmed, setConfirmed] = useState(false)
  const [isExtracting, setIsExtracting] = useState(false)
  const [extractionError, setExtractionError] = useState<string | null>(null)
  const [companies, setCompanies] = useState<CompanyOption[]>([])
  const [vendors, setVendors] = useState<VendorOption[]>([])
  const [companyId, setCompanyId] = useState<number | null>(null)
  const [vendorId, setVendorId] = useState<number | null>(null)
  const [optionsLoading, setOptionsLoading] = useState(true)
  const [submissionError, setSubmissionError] = useState<string | null>(null)

  const documentFieldsValid =
    Boolean(selectedFile) &&
    extracted.invoiceNumber.trim() !== '' &&
    extracted.supplierName.trim() !== '' &&
    extracted.invoiceDate.trim() !== '' &&
    extracted.currency.trim() !== '' &&
    extracted.totalAmount.trim() !== '' &&
    Number(extracted.totalAmount) > 0

  function selectFile(file?: File) {
    setFileError(null)
    setConfirmed(false)
    setReviewing(false)

    if (!file) return
    if (file.type !== 'application/pdf' && !file.name.toLowerCase().endsWith('.pdf')) {
      setFileError('Only PDF invoice documents are supported.')
      return
    }

    void uploadInvoice(file)

    setSelectedFile(file)
  }

  function removeFile() {
    setSelectedFile(null)
    setFileError(null)
    setReviewing(false)
    setConfirmed(false)
    if (fileInputRef.current) fileInputRef.current.value = ''
  }


    
    async function uploadInvoice(file: File) {
        setFileError(null)
        setExtractionError(null)
        setConfirmed(false)
        setReviewing(false)
        setExtracted(emptyExtractedFields)
        setSelectedFile(file)
        setIsExtracting(true)

        try {
            const formData = new FormData()
            formData.append('file', file)

            const response = await fetch(
            'http://127.0.0.1:8000/api/invoices/extract',
            {
                method: 'POST',
                body: formData,
            }
            )

            if (!response.ok) {
            throw new Error(`Extraction failed (${response.status})`)
            }

            const data = await response.json()
            const fields = data.extracted_fields

            setExtracted({
            invoiceNumber: fields.invoice_number ?? '',
            supplierName: fields.supplier_name ?? '',
            invoiceDate: fields.invoice_date ?? '',
            dueDate: fields.due_date ?? '',
            purchaseOrderNumber: fields.po_number ?? '',
            subtotal: fields.subtotal ?? '',
            taxAmount: fields.tax_amount ?? '',
            totalAmount: fields.total_amount ?? '',
            currency: fields.currency ?? '',
            })

        } catch (err) {
            setExtractionError(
            err instanceof Error ? err.message : 'Unable to extract invoice.'
            )
            setExtracted(emptyExtractedFields)
        } finally {
            setIsExtracting(false)
        }
    }

    


  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault()
    setIsDragging(false)
    selectFile(event.dataTransfer.files?.[0])
  }

  function updateExtracted(field: keyof ExtractedInvoiceFields, value: string) {
    setExtracted((current) => ({ ...current, [field]: value }))
    setConfirmed(false)
    setSubmissionError(null)
  }

  function openReview() {
    setConfirmed(false)
    setSubmissionError(null)
    setReviewing(documentFieldsValid && companyId !== null && vendorId !== null)
  }

  
async function evaluate() {
  setSubmissionError(null)

  if (!confirmed) {
    setSubmissionError('Confirm the invoice details before submitting.')
    return
  }
  if (!documentFieldsValid) {
    setSubmissionError('Complete the required invoice fields before submitting.')
    return
  }
  if (companyId === null || vendorId === null) {
    setSubmissionError('Select a buyer company and supplier before submitting.')
    return
  }
  if (!extracted.invoiceDate || !extracted.currency.trim()) {
    setSubmissionError('Invoice date and currency are required before submission.')
    return
  }

  const request = {
    company_id: companyId,
    vendor_id: vendorId,
    invoice_number: extracted.invoiceNumber.trim(),
    supplier_name: extracted.supplierName.trim(),
    invoice_date: extracted.invoiceDate,
    due_date: extracted.dueDate || undefined,
    subtotal: extracted.subtotal.trim() ? Number(extracted.subtotal) : undefined,
    tax_amount: extracted.taxAmount.trim() ? Number(extracted.taxAmount) : undefined,
    invoice_amount: Number(extracted.totalAmount),
    currency: extracted.currency.trim().toUpperCase(),
  }

  if (
    ![request.company_id, request.vendor_id, request.invoice_amount]
      .every((value) => Number.isFinite(value) && value > 0)
  ) {
    setSubmissionError('Company, vendor, and invoice amount must be valid positive values.')
    return
  }

  if (
    (request.subtotal !== undefined &&
      (!Number.isFinite(request.subtotal) || request.subtotal < 0)) ||
    (request.tax_amount !== undefined &&
      (!Number.isFinite(request.tax_amount) || request.tax_amount < 0))
  ) {
    setSubmissionError('Subtotal and tax amount must be valid non-negative values.')
    return
  }

  const result = await submit(request)

  if (result) {
    addRecord(result, {
      invoice_number: extracted.invoiceNumber,
      supplier_name: extracted.supplierName,
      invoice_amount: Number(extracted.totalAmount),
      currency: extracted.currency,
    })
    navigate(`/results/${result.invoice_id}`)
  }
}


  useEffect(() => {
    let active = true
    setOptionsLoading(true)

    getCompanies()
      .then((items) => {
        if (active) setCompanies(items)
      })
      .catch((caughtError) => {
        if (active) {
          setFileError(caughtError instanceof Error ? caughtError.message : 'Could not load companies.')
        }
      })
      .finally(() => {
        if (active) setOptionsLoading(false)
      })

    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    if (companyId === null) {
      setVendors([])
      setVendorId(null)
      return
    }

    let active = true
    setOptionsLoading(true)
    setVendorId(null)

    getVendors(companyId)
      .then((items) => {
        if (active) setVendors(items)
      })
      .catch((caughtError) => {
        if (active) {
          setFileError(caughtError instanceof Error ? caughtError.message : 'Could not load vendors.')
        }
      })
      .finally(() => {
        if (active) setOptionsLoading(false)
      })

    return () => {
      active = false
    }
  }, [companyId])

  return (
    <div className="mx-auto max-w-5xl space-y-6 pb-8">
      <div>
        <p className="text-sm font-medium text-slate-500">Accounts Payable / Invoice intake</p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight">Submit invoice for evaluation</h1>
      </div>

      <section className="rounded-lg border border-slate-200 bg-white shadow-sm">
        <SectionHeader
          step="1"
          title="Invoice document"
          description="Upload the supplier-issued PDF for structured field extraction."
        />
        <div className="p-6">
          <input
            ref={fileInputRef}
            type="file"
            accept="application/pdf,.pdf"
            onChange={(event) => {
                selectFile(event.target.files?.[0])
                event.target.value = ''
                }}
            className="hidden"
          />

          {!selectedFile ? (
            <div
              onDragEnter={(event) => { event.preventDefault(); setIsDragging(true) }}
              onDragOver={(event) => event.preventDefault()}
              onDragLeave={() => setIsDragging(false)}
              onDrop={onDrop}
              className={`flex min-h-52 flex-col items-center justify-center rounded-lg border-2 border-dashed px-6 text-center transition-colors ${isDragging ? 'border-slate-500 bg-slate-100' : 'border-slate-300 bg-slate-50'}`}
            >
              <div className="flex h-11 w-11 items-center justify-center rounded-lg border border-slate-200 bg-white shadow-sm">
                <Upload size={20} className="text-slate-600" />
              </div>
              <p className="mt-4 text-sm font-semibold text-slate-800">Drop an invoice PDF here</p>
              <p className="mt-1 text-xs text-slate-500">PDF only</p>
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                className="mt-4 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-800 shadow-sm hover:bg-slate-50"
              >
                Browse files
              </button>
            </div>
          ) : (
            <div className="flex items-center justify-between gap-4 rounded-lg border border-slate-200 bg-slate-50 p-4">
              <div className="flex min-w-0 items-center">
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-md bg-white border border-slate-200">
                  <FileText size={18} className="text-slate-600" />
                </div>
                <div className="ml-3 min-w-0">
                  <p className="truncate text-sm font-semibold text-slate-800">{selectedFile.name}</p>
                  <p className="mt-0.5 text-xs text-slate-500">
                    {formatFileSize(selectedFile.size)} · Selected locally
                  </p>
                </div>
              </div>
              <div className="flex shrink-0 gap-2">
                <button type="button" onClick={() => fileInputRef.current?.click()} className="rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-medium">Replace</button>
                <button type="button" aria-label="Remove PDF" onClick={removeFile} className="rounded-md border border-slate-300 bg-white p-2 text-slate-600 hover:text-red-600"><Trash2 size={16} /></button>
              </div>
            </div>
          )}

          {isExtracting && selectedFile && (
            <div className="mt-4 flex items-start rounded-md border border-blue-200 bg-blue-50 p-3 text-sm text-blue-800">
              <LoaderCircle size={16} className="mr-2 mt-0.5 shrink-0 animate-spin" />
              <p><strong>Extracting invoice details.</strong> Review and correct the returned values before submission.</p>
            </div>
          )}

          {extractionError && (
            <div className="mt-4 flex items-start rounded-md border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
              <AlertCircle size={16} className="mr-2 mt-0.5 shrink-0" />
              <p><strong>Extraction unavailable.</strong> {extractionError} You can enter and verify the visible invoice fields manually.</p>
            </div>
          )}

          {fileError && (
            <div className="mt-4 flex items-start rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-700">
              <AlertCircle size={16} className="mr-2 mt-0.5 shrink-0" /> {fileError}
            </div>
          )}
        </div>
      </section>

      <section className="rounded-lg border border-slate-200 bg-white shadow-sm">
        <SectionHeader
          step="2"
          title="Extracted invoice information"
          description="Values may require manual verification until document extraction is available."
        />
        <div className="p-6">
          {!selectedFile ? (
            <div className="rounded-md border border-slate-200 bg-slate-50 px-4 py-8 text-center">
              <p className="text-sm font-medium text-slate-700">Upload a PDF to begin invoice verification</p>
              <p className="mt-1 text-xs text-slate-500">Extracted values will appear here in the future.</p>
            </div>
          ) : (
            <div className="grid gap-5 sm:grid-cols-2">
              <ExtractedField label="Invoice number" value={extracted.invoiceNumber} onChange={(value) => updateExtracted('invoiceNumber', value)} required />
              <ExtractedField label="Supplier / vendor name" value={extracted.supplierName} onChange={(value) => updateExtracted('supplierName', value)} required />
              <ExtractedField label="Invoice date" type="date" value={extracted.invoiceDate} onChange={(value) => updateExtracted('invoiceDate', value)} />
              <ExtractedField label="Due date" type="date" value={extracted.dueDate} onChange={(value) => updateExtracted('dueDate', value)} />
              <ExtractedField label="Purchase order number" value={extracted.purchaseOrderNumber} onChange={(value) => updateExtracted('purchaseOrderNumber', value)} />
              <ExtractedField label="Currency" value={extracted.currency} onChange={(value) => updateExtracted('currency', value)} />
              <ExtractedField label="Invoice subtotal" type="number" value={extracted.subtotal} onChange={(value) => updateExtracted('subtotal', value)} />
              <ExtractedField label="Tax amount" type="number" value={extracted.taxAmount} onChange={(value) => updateExtracted('taxAmount', value)} />
              <div className="sm:col-span-2">
                <ExtractedField label="Total invoice amount" type="number" value={extracted.totalAmount} onChange={(value) => updateExtracted('totalAmount', value)} required />
              </div>
            </div>
          )}
        </div>
      </section>

      <section className="rounded-lg border border-slate-200 bg-white shadow-sm">
        <SectionHeader
          step="3"
          title="Buyer company and supplier"
          description="Select the existing company and vendor that will receive this invoice."
        />
        <div className="p-6">
          <div className="grid gap-5 sm:grid-cols-2">
            <label className="block text-sm font-medium text-slate-700">
              Buyer company <span className="text-slate-400">*</span>
              <select
                value={companyId ?? ''}
                onChange={(event) => setCompanyId(event.target.value ? Number(event.target.value) : null)}
                className="mt-2 block w-full rounded-md border border-slate-300 bg-white px-3 py-2.5 text-sm outline-none focus:border-slate-500"
              >
                <option value="">Select a company</option>
                {companies.map((company) => (
                  <option key={company.company_id} value={company.company_id}>{company.company_name}</option>
                ))}
              </select>
            </label>

            <label className="block text-sm font-medium text-slate-700">
              Supplier / vendor <span className="text-slate-400">*</span>
              <select
                value={vendorId ?? ''}
                disabled={companyId === null || vendors.length === 0}
                onChange={(event) => setVendorId(event.target.value ? Number(event.target.value) : null)}
                className="mt-2 block w-full rounded-md border border-slate-300 bg-white px-3 py-2.5 text-sm outline-none focus:border-slate-500 disabled:bg-slate-50"
              >
                <option value="">{companyId === null ? 'Select a company first' : 'Select a vendor'}</option>
                {vendors.map((vendor) => (
                  <option key={vendor.vendor_id} value={vendor.vendor_id}>{vendor.vendor_name}</option>
                ))}
              </select>
            </label>
          </div>

          {optionsLoading && (
            <p className="mt-4 flex items-center text-xs text-slate-500"><LoaderCircle size={14} className="mr-2 animate-spin" />Loading company and vendor records.</p>
          )}
          {fileError && (
            <p className="mt-4 flex items-center text-xs text-red-700"><AlertCircle size={14} className="mr-2" />{fileError}</p>
          )}

          <div className="mt-5 grid gap-3 sm:grid-cols-2">
            <StatusRow label="Vendor" value={vendorId === null ? 'Not selected' : 'Selected'} state={vendorId === null ? 'neutral' : 'matched'} />
            <StatusRow
              label="Purchase order"
              value={extracted.purchaseOrderNumber ? 'Referenced in extracted invoice' : 'Not provided'}
              state={extracted.purchaseOrderNumber ? 'pending' : 'neutral'}
            />
          </div>
        </div>
      </section>

      <div className="flex justify-end">
        <button
          type="button"
          onClick={openReview}
          disabled={!documentFieldsValid || companyId === null || vendorId === null}
          className="rounded-md bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-40"
        >
          Review invoice
        </button>
      </div>

      {(!documentFieldsValid || companyId === null || vendorId === null) && selectedFile && (
        <p className="text-right text-xs text-slate-500">Complete the extracted fields, company, and vendor to continue.</p>
      )}

      {reviewing && (
        <section className="rounded-lg border border-slate-300 bg-white p-6 shadow-sm">
          <div className="flex items-center">
            <CheckCircle2 size={18} className="mr-2 text-slate-700" />
            <h2 className="text-sm font-semibold">Review and confirm</h2>
          </div>

          <div className="mt-5 grid gap-4 text-sm sm:grid-cols-2 lg:grid-cols-3">
            <ReviewValue label="Invoice number" value={extracted.invoiceNumber} />
            <ReviewValue label="Supplier" value={extracted.supplierName} />
            <ReviewValue label="Invoice date" value={extracted.invoiceDate || 'Not provided'} />
            <ReviewValue label="Due date" value={extracted.dueDate || 'Not provided'} />
          </div>

          {error && (
            <div className="mt-5 flex items-start rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-700">
              <AlertCircle size={16} className="mr-2 mt-0.5 shrink-0" /> {error}
            </div>
          )}

          {submissionError && (
            <div className="mt-5 flex items-start rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-700">
              <AlertCircle size={16} className="mr-2 mt-0.5 shrink-0" /> {submissionError}
            </div>
          )}

          <label className="mt-5 flex items-start rounded-md border border-slate-200 bg-slate-50 p-4 text-sm">
            <input
              type="checkbox"
              checked={confirmed}
              onChange={(event) => {
                setConfirmed(event.target.checked)
                setSubmissionError(null)
              }}
              className="mt-0.5 h-4 w-4 rounded border-slate-300"
            />
            <span className="ml-3">
              <strong>Confirm invoice details.</strong> I have reviewed the extracted invoice information before evaluation.
            </span>
          </label>

          <div className="mt-5 flex justify-end gap-3">
            <button type="button" onClick={() => setReviewing(false)} className="rounded-md border border-slate-300 px-4 py-2 text-sm font-medium">Edit</button>
            <button type="button" onClick={evaluate} disabled={!confirmed || isLoading} className="rounded-md bg-slate-900 px-4 py-2 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-50">
              {isLoading ? 'Evaluating…' : 'Submit for evaluation'}
            </button>
          </div>
        </section>
      )}
    </div>
  )
}

function SectionHeader({ step, title, description }: { step: string; title: string; description: string }) {
  return (
    <div className="flex items-start border-b border-slate-200 px-6 py-4">
      <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-slate-900 text-xs font-semibold text-white">{step}</span>
      <div className="ml-3">
        <h2 className="text-sm font-semibold">{title}</h2>
        <p className="mt-1 text-xs text-slate-500">{description}</p>
      </div>
    </div>
  )
}

function ExtractedField({ label, value, onChange, type = 'text', required = false }: { label: string; value: string; onChange: (value: string) => void; type?: string; required?: boolean }) {
  return (
    <label className="block text-sm font-medium text-slate-700">
      <span>{label}{required ? ' *' : ''}</span>
      <input
        type={type}
        required={required}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className="mt-2 block w-full rounded-md border border-slate-300 bg-white px-3 py-2.5 text-sm outline-none focus:border-slate-500"
      />
    </label>
  )
}

function StatusRow({ label, value, state }: { label: string; value: string; state: 'neutral' | 'pending' | 'matched' }) {
  const stateStyle = state === 'matched'
    ? 'text-emerald-700'
    : state === 'pending'
      ? 'text-amber-700'
      : 'text-slate-500'

  return (
    <div className="flex items-center justify-between rounded-md border border-slate-200 px-4 py-3">
      <span className="text-sm text-slate-600">{label}</span>
      <span className={`text-xs font-medium ${stateStyle}`}>{value}</span>
    </div>
  )
}

function ReviewValue({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-md border border-slate-200 px-4 py-3">
      <p className="text-xs text-slate-500">{label}</p>
      <p className="mt-1 font-medium text-slate-800">{value}</p>
    </div>
  )
}

function formatFileSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}
