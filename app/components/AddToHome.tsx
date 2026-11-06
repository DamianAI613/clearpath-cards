'use client'

/* "Put this on my home screen", wherever someone is standing when they want
 * it — the card's owner strip, and the builder the moment a card is made.
 *
 * It is one component because it was previously one component's private
 * logic, which meant the builder could not offer the thing people most want
 * to do the second after publishing. */

import { useEffect, useState } from 'react'

type BeforeInstallPromptEvent = Event & {
  prompt: () => Promise<void>
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>
}

declare global {
  interface Window { __cpInstallPrompt?: BeforeInstallPromptEvent | null }
}

type Platform = 'ios' | 'android' | 'desktop'

function platform(): Platform {
  const ua = navigator.userAgent || ''
  if (/iPad|iPhone|iPod/.test(ua)) return 'ios'
  if (/Android/.test(ua)) return 'android'
  return 'desktop'
}

export function useAddToHome() {
  const [canPrompt, setCanPrompt] = useState(false)
  const [installed, setInstalled] = useState(false)
  const [os, setOs] = useState<Platform>('desktop')
  const [said, setSaid] = useState<'' | 'added' | 'dismissed' | 'howto'>('')

  useEffect(() => {
    setOs(platform())
    if (window.matchMedia?.('(display-mode: standalone)').matches) setInstalled(true)
    if (window.__cpInstallPrompt) setCanPrompt(true)
    const onReady = () => setCanPrompt(true)
    const onInstalled = () => { setInstalled(true); setCanPrompt(false); setSaid('added') }
    window.addEventListener('cp:installable', onReady)
    window.addEventListener('appinstalled', onInstalled)
    return () => {
      window.removeEventListener('cp:installable', onReady)
      window.removeEventListener('appinstalled', onInstalled)
    }
  }, [])

  /* Chrome can be asked. Safari cannot - iOS requires the user to go through
   * the Share sheet themselves and no JavaScript changes that - so this does
   * whichever is real and says which. */
  async function add() {
    const deferred = window.__cpInstallPrompt
    if (deferred) {
      setSaid('')
      try {
        await deferred.prompt()
        const { outcome } = await deferred.userChoice
        if (outcome === 'accepted') { setInstalled(true); setSaid('added') }
        else setSaid('dismissed')
      } catch {
        setSaid('howto')
      }
      window.__cpInstallPrompt = null
      setCanPrompt(false)
      return
    }
    /* No prompt available: show this phone's own route. The label stays
     * "Add to Home Screen" either way - calling it "How to add to Home
     * Screen" when Chrome has not offered yet made the feature look absent
     * rather than manual. */
    setSaid(s => (s === 'howto' ? '' : 'howto'))
  }

  return { canPrompt, installed, os, said, add }
}

export function AddToHomeNote({ os, said }: { os: Platform; said: string }) {
  if (said === 'added') {
    return (
      <p className="cc-owner-howto cc-owner-ok">
        ✓ Added as <strong>My Card</strong>. Phones often drop a new icon on a later home-screen
        page or into the app list, so if it is not where you expect, swipe down and search{' '}
        <strong>My Card</strong>, then drag it where you want it.
      </p>
    )
  }
  if (said === 'dismissed') {
    return <p className="cc-owner-howto">Not added. Tap again if you change your mind.</p>
  }
  if (said !== 'howto') return null
  if (os === 'ios') {
    return (
      <p className="cc-owner-howto">
        On iPhone this is a Safari action, not something a page can trigger: tap{' '}
        <strong>Share</strong>, then <strong>Add to Home Screen</strong>. It saves as{' '}
        <strong>My Card</strong>.
      </p>
    )
  }
  if (os === 'android') {
    return (
      <p className="cc-owner-howto">
        Chrome has not offered the install prompt on this page yet. Open the <strong>⋮</strong> menu
        top-right, scroll down, and tap <strong>Install and create shortcut</strong> — older Chrome
        calls the same thing <em>Add to Home screen</em>. It saves as <strong>My Card</strong>.
      </p>
    )
  }
  return (
    <p className="cc-owner-howto">
      This is a phone feature. Open the card on your phone and the button installs it there.
    </p>
  )
}
