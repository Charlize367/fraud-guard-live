import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AppLayout } from './components/layout/AppLayout'
import { EvaluationProvider } from './context/EvaluationContext'
import { Dashboard } from './pages/Dashboard'
import { SubmitInvoice } from './pages/SubmitInvoice'
import { EvaluationResults } from './pages/EvaluationResults'
import { EvaluationHistory } from './pages/EvaluationHistory'

export default function App() {
  return (
    <EvaluationProvider>
      <BrowserRouter>
        <Routes>
          <Route element={<AppLayout />}>
            <Route index element={<Dashboard />} />
            <Route path="submit" element={<SubmitInvoice />} />
            <Route path="results/:invoiceId" element={<EvaluationResults />} />
            <Route path="history" element={<EvaluationHistory />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </EvaluationProvider>
  )
}
