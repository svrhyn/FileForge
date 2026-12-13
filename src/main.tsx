import { lazy, Suspense, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Cube, Lightbulb, WeatherMoon } from 'jiggicons-react'
import { Menu, X } from 'lucide-react'
import catalog from '../catalog.json'
import { request } from './lib/api'
import type { Capabilities } from './lib/api'
import { iconFor } from './lib/icons'
import HomePage from './pages/HomePage'
import '@fontsource-variable/inter'
import './styles.css'

const ToolPage = lazy(() => import('./pages/ToolPage'))
const categories = catalog.categories
const tools = catalog.tools

function getStorage<T>(key: string, fallback: T): T {
  try { return JSON.parse(localStorage.getItem(key) || 'null') as T ?? fallback }
  catch { return fallback }
}

function saveStorage(key: string, value: unknown) {
  try { localStorage.setItem(key, JSON.stringify(value)) } catch { /* Storage can be disabled. */ }
}

function App() {
  const [path, setPath] = useState(location.pathname)
  const [caps, setCaps] = useState<Capabilities | null>(null)
  const [connection, setConnection] = useState<'connecting' | 'ready' | 'failed'>('connecting')
  const [slowConnection, setSlowConnection] = useState(false)
  const [connectionAttempt, setConnectionAttempt] = useState(0)
  const [recent, setRecent] = useState<string[]>(() => getStorage('fileforge-recent', []))
  const [dark, setDark] = useState(() => getStorage('fileforge-dark', matchMedia('(prefers-color-scheme: dark)').matches))
  const [menu, setMenu] = useState(false)

  const tool = tools.find(item => '/tools/' + item.id === path)
  const category = categories.find(item => '/category/' + item.id === path)
  const home = path === '/'
  const directory = path === '/tools'
  const knownRoute = home || directory || category || tool
  const activeCategoryId = category?.id || tool?.categoryId

  useEffect(() => {
    const controller = new AbortController()
    let disposed = false
    setConnection('connecting')
    setSlowConnection(false)
    setCaps(null)
    const slow = window.setTimeout(() => setSlowConnection(true), 10000)
    const deadline = window.setTimeout(() => controller.abort(), 90000)
    request<Capabilities>('/api/capabilities', { signal: controller.signal }).then(result => {
      if (!disposed) { setCaps(result); setConnection('ready') }
    }).catch(() => {
      if (!disposed) setConnection('failed')
    }).finally(() => { clearTimeout(slow); clearTimeout(deadline) })
    return () => { disposed = true; controller.abort(); clearTimeout(slow); clearTimeout(deadline) }
  }, [connectionAttempt])

  useEffect(() => {
    function onPop() { setPath(location.pathname); setMenu(false) }
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])

  useEffect(() => {
    document.documentElement.dataset.theme = dark ? 'dark' : 'light'
    saveStorage('fileforge-dark', dark)
  }, [dark])

  useEffect(() => {
    document.title = tool ? tool.label + ' | FileForge' : category ? category.label + ' | FileForge' : 'FileForge — Everything your files need.'
    if (!tool) return
    setRecent(previous => {
      const next = [tool.id, ...previous.filter(id => id !== tool.id)].slice(0, 6)
      saveStorage('fileforge-recent', next)
      return next
    })
  }, [tool, category])

  function navigate(next: string) {
    if (next !== path) {
      history.pushState(null, '', next)
      setPath(next)
      window.scrollTo(0, 0)
      requestAnimationFrame(() => document.querySelector<HTMLElement>('#main')?.focus({ preventScroll: true }))
    }
    setMenu(false)
  }

  return (
    <div
      className="app-shell"
      onClick={event => {
        if (event.button || event.ctrlKey || event.shiftKey || event.altKey || event.metaKey) return
        const anchor = (event.target as HTMLElement).closest<HTMLAnchorElement>('a[data-route]')
        if (anchor) { event.preventDefault(); navigate(anchor.pathname) }
      }}
    >
      <a className="skip" href="#main">Skip to content</a>

      <header className="mobile-bar">
        <a className="brand" data-route href="/"><img src="/forge.svg" width="30" height="30" alt="" />File<span>Forge</span></a>
        <div className="bar-actions">
          <button className="icon-button" type="button" onClick={() => setDark(!dark)} aria-label={dark ? 'Switch to light mode' : 'Switch to dark mode'}>
            {dark ? <Lightbulb sound size={18} /> : <WeatherMoon sound size={18} />}
          </button>
          <button className="icon-button" type="button" aria-label={menu ? 'Close navigation' : 'Open navigation'} aria-controls="sidebar-nav" aria-expanded={menu} onClick={() => setMenu(!menu)}>
            {menu ? <X size={20} /> : <Menu size={20} />}
          </button>
        </div>
      </header>

      {menu && <div className="sidebar-backdrop" aria-hidden="true" onClick={() => setMenu(false)} />}

      <aside className={menu ? 'sidebar open' : 'sidebar'}>
        <div className="sidebar-top">
          <a className="brand" data-route href="/" aria-current={home ? 'page' : undefined}>
            <img src="/forge.svg" width="32" height="32" alt="" />File<span>Forge</span>
          </a>
        </div>

        <nav className="sidebar-nav" id="sidebar-nav" aria-label="Tool categories">
          <p className="sidebar-label">Tools</p>
          {categories.map(item => {
            const Icon = iconFor(item.icon)
            const count = tools.filter(entry => entry.categoryId === item.id).length
            const url = '/category/' + item.id
            const active = activeCategoryId === item.id
            return (
              <a
                key={item.id}
                href={url}
                data-route
                className={active ? 'nav-item active' : 'nav-item'}
                aria-current={path === url ? 'page' : undefined}
              >
                <Icon size={18} />
                <span>{item.label}</span>
                <small>{count}</small>
              </a>
            )
          })}
          <a
            href="/tools"
            data-route
            className={directory ? 'nav-item active' : 'nav-item'}
            aria-current={directory ? 'page' : undefined}
          >
            <Cube sound size={18} />
            <span>All Tools</span>
            <small>{tools.length}</small>
          </a>
        </nav>

        <div className="sidebar-footer">
          <button
            className="theme-toggle"
            type="button"
            onClick={() => setDark(!dark)}
            aria-label={dark ? 'Switch to light mode' : 'Switch to dark mode'}
          >
            {dark ? <Lightbulb sound size={17} /> : <WeatherMoon sound size={17} />}
            <span>{dark ? 'Light mode' : 'Dark mode'}</span>
          </button>
        </div>
      </aside>

      <main id="main" tabIndex={-1} className="main-area">
        <div className="content">
          {tool ? (
            <Suspense fallback={<p role="status">Loading tool…</p>}>
              <ToolPage
                key={tool.id}
                tool={tool}
                caps={caps}
                connection={connection}
                slowConnection={slowConnection}
                onRetry={() => setConnectionAttempt(value => value + 1)}
              />
            </Suspense>
          ) : knownRoute ? (
            <HomePage key={path} home={home} category={category} recent={recent} />
          ) : (
            <div className="page-heading">
              <h1>Page not found</h1>
              <a href="/" data-route>Back to home</a>
            </div>
          )}
        </div>
      </main>
    </div>
  )
}

createRoot(document.getElementById('root')!).render(<App />)
