import React from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/inter/wght.css'
import '@fontsource-variable/jetbrains-mono/wght.css'
import '@fontsource/instrument-serif/400.css'
import '@fontsource/instrument-serif/400-italic.css'
import './index.css'
import App from './App.jsx'
import DomlurView from './domlur/DomlurView.jsx'
import PresentView from './present/PresentView.jsx'
import PresentFx from './present/PresentFx.jsx'
import ExploreView from './explore/ExploreView.jsx'
import DataView from './data/DataView.jsx'

// '#/domlur' = API-backed audit view; '#/present' = presentation view; anything else is the scrollytelling story
function Root() {
  const [hash, setHash] = React.useState(window.location.hash)
  React.useEffect(() => {
    const on = () => setHash(window.location.hash)
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])
  if (hash.startsWith('#/present')) return /[?&]fx\b/.test(hash) ? <PresentFx /> : <PresentView />
  if (hash.startsWith('#/explore')) return <ExploreView />
  if (hash.startsWith('#/data')) return <DataView />
  return hash.startsWith('#/domlur') ? <DomlurView /> : <App />
}

createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <Root />
  </React.StrictMode>,
)
