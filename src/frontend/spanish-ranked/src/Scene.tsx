import { useEffect, useState, type CSSProperties } from 'react'
import { skyAt } from './sky'

type SceneDef = {
  id: string
  place: string
  title: string
  /** Photographer / licence line shown under the caption once a photo exists. */
  credit?: string
  /** Gradient tints used until (or if) the photo is missing. */
  s1: string
  s2: string
  s3: string
}

// Photos live at public/scenes/<id>.webp. Until a file exists the tinted gradient shows instead.
const SCENES: SceneDef[] = [
  { id: 'granada', place: 'Granada', title: 'The Alhambra', credit: 'Photo: GrandCelinien, CC BY-SA 3.0, Wikimedia Commons', s1: '#2b2f3a', s2: '#8a6a4a', s3: '#c28a5a' },
  { id: 'tonanes', place: 'Cantabria', title: 'Cliffs at Toñanes on the coast path', credit: 'Photo: Hotelpalacion, CC BY-SA 4.0, Wikimedia Commons', s1: '#1f2a33', s2: '#5d6f78', s3: '#c9b48f' },
  { id: 'salamanca', place: 'Salamanca', title: 'The cathedral and the Roman bridge', credit: 'Photo: liakada-web, CC BY 2.0, Wikimedia Commons', s1: '#2a1f18', s2: '#6b4a2f', s3: '#b88a4f' },
  { id: 'cantabria', place: 'Cantabria', title: 'Estuary and green hills on the coast', credit: 'Photo: Pexels, free to use', s1: '#18262a', s2: '#3f6a5c', s3: '#9fb59a' },
  { id: 'sevilla', place: 'Sevilla', title: 'The Torre del Oro', credit: 'Photo: Benjamin Smith, CC BY-SA 4.0, Wikimedia Commons', s1: '#2a2218', s2: '#7c6a3a', s3: '#d0a95c' },
]

/** One scene per calendar day, the same all day. */
function todaysScene(): SceneDef {
  const now = new Date()
  const day = Math.floor(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()) / 86_400_000)
  return SCENES[day % SCENES.length]
}

function hourNow() {
  const now = new Date()
  return now.getHours() + now.getMinutes() / 60
}

/** The learner's own time of day. Kept up to date, since the app may stay open from afternoon into the evening. */
function useHour() {
  const [hour, setHour] = useState(hourNow)
  useEffect(() => {
    const update = () => setHour(hourNow())
    const timer = setInterval(update, 5 * 60_000)
    document.addEventListener('visibilitychange', update)
    return () => {
      clearInterval(timer)
      document.removeEventListener('visibilitychange', update)
    }
  }, [])
  return hour
}

/** sceneId pins one scene (a theme's); otherwise the scene changes daily. night keeps it night whatever the clock says. */
export default function Scene({ sceneId, night = false }: { sceneId?: string | null; night?: boolean }) {
  const [daily] = useState(todaysScene)
  const hour = useHour()
  const scene = SCENES.find((s) => s.id === sceneId) ?? daily
  const src = `/scenes/${scene.id}.webp`
  const [loaded, setLoaded] = useState<string | null>(null)
  const hasPhoto = loaded === src

  // Preload so a missing file falls back silently and the caption only claims a photo that is really there.
  useEffect(() => {
    const img = new Image()
    img.onload = () => setLoaded(src)
    img.src = src
    return () => {
      img.onload = null
    }
  }, [src])

  const style = {
    ...skyAt(night ? 0 : hour),
    '--s1': scene.s1,
    '--s2': scene.s2,
    '--s3': scene.s3,
    ...(hasPhoto ? { '--photo': `url(${src})` } : {}),
  } as CSSProperties

  if (!hasPhoto) return <div className="scene" style={style} aria-hidden="true" />

  return (
    <figure className="scene" style={style} role="img" aria-label={`${scene.place}: ${scene.title}`}>
      <figcaption className="scene-cap">
        <span className="cap-place">{scene.place}</span> {scene.title}
        {scene.credit && <span className="cap-credit">{scene.credit}</span>}
      </figcaption>
    </figure>
  )
}
