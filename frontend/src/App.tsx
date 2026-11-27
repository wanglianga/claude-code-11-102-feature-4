import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider, useAuth } from './auth'
import { ToastProvider } from './ui'
import { LoginPage } from './pages/Login'
import { DispatchPage } from './pages/Dispatch'
import { DisputesPage } from './pages/Disputes'
import { QualificationsPage } from './pages/Qualifications'
import { ReviewerPage } from './pages/Reviewer'
import { ReviewTaskPage } from './pages/ReviewTask'
import { AdjudicatePage, AdjudicateDetailPage } from './pages/Adjudicate'
import { PublishPage } from './pages/Publish'
import { ResultsPage } from './pages/Results'
import { RecheckPage } from './pages/Recheck'
import { RecheckWorkbench } from './pages/RecheckWorkbench'

function Guard({ roles, children }: { roles: string[]; children: React.ReactNode }) {
  const { user, loading } = useAuth()
  if (loading) return <div className="empty">加载中…</div>
  if (!user) return <Navigate to="/login" replace />
  if (!roles.includes(user.role)) return <Navigate to="/" replace />
  return <>{children}</>
}

function Landing() {
  const { user } = useAuth()
  if (!user) return <Navigate to="/login" replace />
  const map: Record<string, string> = {
    DISPATCHER: '/dispatch',
    REVIEWER: '/review',
    ADJUDICATOR: '/adjudicate',
    PUBLICATION_REVIEWER: '/publish',
    CANDIDATE: '/results',
    RECHECK_OFFICER: '/recheck-work',
    RECHECKER: '/recheck-work',
  }
  return <Navigate to={map[user.role] ?? '/login'} replace />
}

export default function App() {
  return (
    <AuthProvider>
      <ToastProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/" element={<Landing />} />
            <Route path="/login" element={<LoginPage />} />
            <Route path="/dispatch" element={<Guard roles={['DISPATCHER']}><DispatchPage /></Guard>} />
            <Route path="/dispatch/qualifications" element={<Guard roles={['DISPATCHER']}><QualificationsPage /></Guard>} />
            <Route path="/dispatch/disputes" element={<Guard roles={['DISPATCHER']}><DisputesPage /></Guard>} />
            <Route path="/review" element={<Guard roles={['REVIEWER']}><ReviewerPage /></Guard>} />
            <Route path="/review/:taskId" element={<Guard roles={['REVIEWER']}><ReviewTaskPage /></Guard>} />
            <Route path="/adjudicate" element={<Guard roles={['ADJUDICATOR']}><AdjudicatePage /></Guard>} />
            <Route path="/adjudicate/:disputeId" element={<Guard roles={['ADJUDICATOR']}><AdjudicateDetailPage /></Guard>} />
            <Route path="/publish" element={<Guard roles={['PUBLICATION_REVIEWER']}><PublishPage /></Guard>} />
            <Route path="/results" element={<Guard roles={['CANDIDATE']}><ResultsPage /></Guard>} />
            <Route path="/recheck" element={<Guard roles={['CANDIDATE']}><RecheckPage /></Guard>} />
            <Route
              path="/recheck-work"
              element={<Guard roles={['RECHECK_OFFICER', 'RECHECKER']}><RecheckWorkbench /></Guard>}
            />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </ToastProvider>
    </AuthProvider>
  )
}
