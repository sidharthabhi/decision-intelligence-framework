import { Component } from 'react'

// Catches render errors and failed lazy-loaded chunks (e.g. the site was
// redeployed while this tab was open) so the app never goes blank.
export default class ErrorBoundary extends Component {
  state = { error: null }

  static getDerivedStateFromError(error) {
    return { error }
  }

  componentDidCatch(error) {
    const chunkFailed = /dynamically imported module|Loading chunk|Importing a module script failed/i
      .test(String(error?.message))
    // a new deploy replaced the old chunks: reload once to fetch the new ones
    if (chunkFailed && !sessionStorage.getItem('dif-chunk-reload')) {
      sessionStorage.setItem('dif-chunk-reload', '1')
      window.location.reload()
    }
  }

  render() {
    if (!this.state.error) return this.props.children
    return (
      <div className="min-h-screen bg-slate-100 flex items-center justify-center p-6">
        <div className="card p-8 max-w-sm text-center animate-fade-in">
          <div className="text-4xl mb-3">⚠️</div>
          <h2 className="text-lg font-bold text-gray-900 mb-2">Something went wrong</h2>
          <p className="text-sm text-gray-500 mb-5">
            The page could not load. This usually happens after an update or a network hiccup.
          </p>
          <button
            className="btn btn-primary w-full"
            onClick={() => { sessionStorage.removeItem('dif-chunk-reload'); window.location.reload() }}
          >
            Reload
          </button>
        </div>
      </div>
    )
  }
}
