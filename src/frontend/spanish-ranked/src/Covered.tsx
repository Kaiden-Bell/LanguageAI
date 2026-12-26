import { useState } from 'react'

/** A meaning kept covered until it is asked for. The same button covers it again. */
export function Covered({ word, meaning }: { word: string; meaning: string }) {
  const [shown, setShown] = useState(false)
  return (
    <button className={`n-cover${shown ? ' shown' : ''}`} aria-label={shown ? `${word}: ${meaning}. Hide` : `Reveal what ${word} means`}
      onClick={() => setShown(!shown)}>{shown ? meaning : 'Reveal'}</button>
  )
}

export function HideTranslations({ covered, onCover }: { covered: boolean; onCover: (covered: boolean) => void }) {
  return (
    <label className="n-hide">
      <input type="checkbox" checked={covered} onChange={(e) => onCover(e.target.checked)} />
      Hide translations
    </label>
  )
}
