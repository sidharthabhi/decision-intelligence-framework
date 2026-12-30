import { lazy, Suspense } from 'react'
import { Routes, Route, Navigate } from 'react-router-dom'
import { useAuth } from './context/AuthContext.jsx'
import { ProtectedRoute, PublicRoute } from './components/ProtectedRoute.jsx'
import Login from './pages/Login.jsx'
import Signup from './pages/Signup.jsx'
import BusinessSetup from './pages/BusinessSetup.jsx'

// chart-heavy pages load on demand so the login page stays small
const Dashboard     = lazy(() => import('./pages/Dashboard.jsx'))
const TeamAnalytics = lazy(() => import('./pages/TeamAnalytics.jsx'))

function PageLoader() {
  return (
    <div className="min-h-screen bg-slate-100 flex items-center justify-center">
      <div className="spinner spinner-dark" style={{ width: 36, height: 36, borderWidth: 3 }} />
    </div>
  )
}

export default function App() {
  const { loading, offline } = useAuth()

  // wait for auth to resolve before rendering routes
  // prevents flash of login page when user is already logged in
  if (loading) {
    return (
      <div className="min-h-screen bg-slate-100 flex items-center justify-center">
        <div className="flex flex-col items-center gap-4">
          <div className="spinner spinner-dark" style={{ width: 36, height: 36, borderWidth: 3 }} />
          <p className="text-sm text-slate-500 font-medium">Loading...</p>
        </div>
      </div>
    )
  }

  if (offline) {
    return (
      <div className="min-h-screen bg-slate-100 flex flex-col items-center justify-center gap-4 p-6 text-center">
        <p className="text-sm text-slate-600 font-medium">
          The server isn't answering yet. It may be waking up, which takes about a minute.
        </p>
        <button onClick={() => window.location.reload()} className="btn btn-primary">Try again</button>
      </div>
    )
  }

  return (
    <>
      <Routes>
        {/* public routes — redirect to dashboard if already logged in */}
        <Route path="/login"  element={<PublicRoute><Login /></PublicRoute>} />
        <Route path="/signup" element={<PublicRoute><Signup /></PublicRoute>} />

        {/* needs auth but no business yet */}
        <Route path="/setup" element={
          <ProtectedRoute requireBusiness={false}>
            <BusinessSetup />
          </ProtectedRoute>
        } />

        {/* needs auth + business */}
        <Route path="/dashboard" element={
          <ProtectedRoute requireBusiness={true}>
            <Suspense fallback={<PageLoader />}><Dashboard /></Suspense>
          </ProtectedRoute>
        } />

        <Route path="/analytics" element={
          <ProtectedRoute requireBusiness={true}>
            <Suspense fallback={<PageLoader />}><TeamAnalytics /></Suspense>
          </ProtectedRoute>
        } />

        {/* catch-all */}
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>

      {/* global toast container — rendered here so it's always on top */}
      <div id="toast-root" className="toast-container" />
    </>
  )
}