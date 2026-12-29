import '@fontsource-variable/anek-devanagari'
import '@fontsource-variable/anek-latin'
import 'maplibre-gl/dist/maplibre-gl.css'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './App'
import './index.css'

// Opening a link for a rider while the page is already open changes only the part after the #.
addEventListener('hashchange', () => location.reload())

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
