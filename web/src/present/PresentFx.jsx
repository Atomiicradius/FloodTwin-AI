/* #/present?fx : the same presentation view with the landing page's water behind it and the shared page
   transition. Opt-in only; plain #/present never renders this component (its markup and CSS are unchanged). */
import { useEffect } from 'react'
import PresentView from './PresentView.jsx'
import { Backdrop } from '../design/fx.jsx'
import { gsap, prefersReducedMotion } from '../motion/index.js'
import './present-fx.css'

export default function PresentFx() {
  useEffect(() => {
    document.documentElement.classList.add('pr-fx')
    const root = document.querySelector('.pr-root')
    const tw = root && !prefersReducedMotion() ? gsap.fromTo(root, { opacity: 0 }, { opacity: 1, duration: 0.6, ease: 'power3.out', clearProps: 'opacity' }) : null
    return () => {
      tw?.kill()
      document.documentElement.classList.remove('pr-fx')
    }
  }, [])
  return (
    <>
      <Backdrop veil={0.8} />
      <PresentView />
    </>
  )
}
