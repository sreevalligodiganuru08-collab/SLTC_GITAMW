import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App.jsx'
import { ActionFeedback } from './components/notifications/ActionFeedback.jsx'
import './styles.css'
import './portal.css'
import './posters.css'
import './hackathon-status.css'
import './status-colors.css'
// The shared type scale (tokens + shared component sizes), after the global stylesheets.
import './typography.css'
// Homepage-only rules (scoped to .site-shell).
import './home.css'
import './gita.css'

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <BrowserRouter><App /></BrowserRouter>
    <ActionFeedback />
  </React.StrictMode>,
)
