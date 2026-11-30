import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import Demo from './pages/Demo.tsx'
import { IS_CLOUD_DEMO } from './lib/api'

// VITE_APP_MODE=cloud-demo renders the static hosted-demo experience:
// no API calls, no SSE, no fabricated data. Everything else is the full
// local founder application, unchanged.
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {IS_CLOUD_DEMO ? <Demo /> : <App />}
  </StrictMode>,
)
