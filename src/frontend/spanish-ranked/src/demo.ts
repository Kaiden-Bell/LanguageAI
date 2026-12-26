import { createContext, useContext } from 'react'

export const REPO_URL = 'https://github.com/Kaiden-Bell/LanguageAI'

/** Whether this is the public demo: no account, sample data, and Claude instead of the local model. */
export const DemoContext = createContext(false)
export const useDemo = () => useContext(DemoContext)
