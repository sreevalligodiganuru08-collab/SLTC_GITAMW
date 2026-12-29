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
// Last, so its minimum text sizes win over each module's own stylesheet.
import './readability.css'

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <BrowserRouter><App /></BrowserRouter>
    <ActionFeedback />
  </React.StrictMode>,
)
