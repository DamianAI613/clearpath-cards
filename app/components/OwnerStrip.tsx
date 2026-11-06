'use client'

/* The card owner's own controls. Deliberately small and visually quieter than
 * the card itself: the card is for the person being handed it, these are for
 * the one holding the phone. */

import { AddToHomeNote, useAddToHome } from './AddToHome'

export default function OwnerStrip({
  editHref,
  qrHref,
}: {
  /** Omitted when there is nothing editable (a card defined in source). */
  editHref?: string
  /** A dedicated full-screen QR page, when the card has one. */
  qrHref?: string
}) {
  const { installed, os, said, add } = useAddToHome()

  return (
    <div className="cc-owner">
      <span className="cc-owner-label">Yours</span>
      <div className="cc-owner-row">
        {editHref && <a className="cc-chip cc-chip-hot" href={editHref}>Edit card</a>}
        {qrHref && <a className="cc-chip" href={qrHref}>Show QR</a>}
        {!installed && (
          <button className="cc-chip" onClick={add} type="button">Add to Home Screen</button>
        )}
      </div>
      <AddToHomeNote os={os} said={said} />
    </div>
  )
}
