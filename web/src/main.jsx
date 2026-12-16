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
import { AppNav, NavSlotContext } from './design/AppNav.jsx'

// '#/domlur' = API-backed audit view; '#/present' = presentation view; anything else is the scrollytelling story
function Root() {
  const [hash, setHash] = React.useState(window.location.hash)
  const [slot, setSlot] = React.useState(null)
  React.useEffect(() => {
    if ('scrollRestoration' in history) history.scrollRestoration = 'manual'
    const on = () => {
      window.scrollTo(0, 0) // every route starts at the top
      setHash(window.location.hash)
    }
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])
  let view
  if (hash.startsWith('#/present')) view = /[?&]fx/.test(hash) ? <PresentFx /> : <PresentView />
  else if (hash.startsWith('#/explore')) view = <ExploreView />
  else if (hash.startsWith('#/data')) view = <DataView />
  else view = hash.startsWith('#/domlur') ? <DomlurView /> : <App />
  return (
    <NavSlotContext.Provider value={slot}>
      <AppNav hash={hash} setSlot={setSlot} />
      {view}
    </NavSlotContext.Provider>
  )
}

createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <Root />
  </React.StrictMode>,
)
