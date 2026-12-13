import { lazy, Suspense, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Clock3, Command, FileImage, FileText, Grid2X2, Home, Menu, Moon, Search, Sun, X } from 'lucide-react'
import catalog from '../catalog.json'
import { iconFor } from './icons'
import { request } from './types'
import type { Capabilities, Tool } from './types'
import '@fontsource-variable/inter'
import './styles.css'

const ToolPage = lazy(() => import('./tool-page'))
const categories = catalog.categories
const tools = catalog.tools

function getStorage<T,>(key: string, fallback: T): T {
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

  const navigation = [
    { label: 'Home', url: '/', Icon: Home },
    ...categories.slice(0, 5).map(item => ({ label: item.label, url: item.id === 'download' ? '/tools/media' : '/category/' + item.id, Icon: iconFor(item.icon) })),
    { label: 'All Tools', url: '/tools', Icon: Grid2X2 },
  ]

  return (
    <div onClick={event => {
      if (event.button || event.ctrlKey || event.shiftKey || event.altKey || event.metaKey) return
      const anchor = (event.target as HTMLElement).closest<HTMLAnchorElement>('a[data-route]')
      if (anchor) { event.preventDefault(); navigate(anchor.pathname) }
    }}>
      <a className="skip" href="#main">Skip to content</a>
      <header className="bar">
        <div className="bar-inner">
          <a className="brand" data-route href="/"><img src="/forge.svg" width="34" height="34" alt="" />File<span>Forge</span></a>
          <nav className={menu ? 'top-nav open' : 'top-nav'} aria-label="Main navigation" id="top-nav">
            {navigation.map(({ label, url }) => <a key={url} href={url} data-route aria-current={path === url ? 'page' : undefined}>{label}</a>)}
          </nav>
          <div className="bar-actions">
            <button className="icon-button" type="button" onClick={() => setDark(!dark)} aria-label={dark ? 'Switch to light mode' : 'Switch to dark mode'}>{dark ? <Sun size={19} /> : <Moon size={19} />}</button>
            <button className="icon-button mobile-menu" type="button" aria-label={menu ? 'Close navigation' : 'Open navigation'} aria-controls="top-nav" aria-expanded={menu} onClick={() => setMenu(!menu)}>{menu ? <X size={22} /> : <Menu size={22} />}</button>
          </div>
        </div>
      </header>
      <main id="main" tabIndex={-1} className="container">
        {tool ? <Suspense fallback={<p role="status">Loading tool…</p>}><ToolPage key={tool.id} tool={tool} caps={caps}
          connection={connection} slowConnection={slowConnection} onRetry={() => setConnectionAttempt(value => value + 1)} /></Suspense> : knownRoute ?
          <Directory key={path} home={home} category={category} recent={recent} /> :
          <div className="page-heading"><h1>Page not found</h1><a href="/tools" data-route>Browse all tools</a></div>}
      </main>
      <footer className="footer">
        <div><a className="brand" href="/" data-route><img src="/forge.svg" width="29" height="29" alt="" />File<span>Forge</span></a>
        <span>Download. Convert. Compress. Enhance.</span><a href="/tools" data-route>All tools</a></div>
      </footer>
    </div>
  )
}

function Directory({ home, category, recent }: { home: boolean; category: typeof categories[number] | undefined; recent: string[] }) {
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('all')
  const selected = category?.id || filter
  const normalized = query.trim().toLowerCase()
  const filtered = tools.filter(tool => (selected === 'all' || tool.categoryId === selected) &&
    (!normalized || (tool.label + ' ' + tool.description + ' ' + tool.categoryId).toLowerCase().includes(normalized)))
  const popular = catalog.popular.map(id => tools.find(tool => tool.id === id)!).filter(Boolean)
  const recentTools = recent.map(id => tools.find(tool => tool.id === id)).filter((item): item is Tool => Boolean(item))
  const showingFeatured = home && !normalized && selected === 'all'
  return (
    <>
      {home ? <section className="hero">
        <div className="hero-content">
          <h1>Everything your<br className="hero-break" /> files need<span>.</span></h1>
          <p>Download. Convert. Compress. Enhance.</p>
          <label className="search hero-search"><Search size={21} /><span className="sr-only">Search tools</span><input type="search" value={query} onChange={event => setQuery(event.target.value)} placeholder="Search tools, formats, or tasks…" /></label>
        </div>
        <div className="hero-art" aria-hidden="true">
          <div className="artifact artifact-left"><FileImage size={32} /><span>WEBP</span></div>
          <div className="artifact artifact-right"><FileText size={31} /><span>PDF</span></div>
          <div className="artifact artifact-main"><Command size={49} strokeWidth={1.5} /><span>FILEFORGE</span></div>
          <i className="plot plot-one" /><i className="plot plot-two" /><i className="plot plot-three" />
        </div>
      </section> : <div className="page-heading"><a className="breadcrumb" data-route href="/">Home</a><h1>{category?.label || 'All tools'}</h1>
        {category && <p>{category.description}</p>}
        <label className="search directory-search"><Search size={20} /><span className="sr-only">Search tools</span><input value={query} type="search" onChange={event => setQuery(event.target.value)} placeholder="Search tools, formats, or tasks…" /></label>
      </div>}
      {!category && <nav className="filters" aria-label="Filter tools">
        {[{ id: 'all', label: 'All Tools', icon: '' }, ...categories].map(item => {
          const Icon = item.icon ? iconFor(item.icon) : Grid2X2
          return <button className={selected === item.id ? 'filter active' : 'filter'} key={item.id} type="button" aria-pressed={selected === item.id} onClick={() => setFilter(item.id)}><Icon size={16} />{item.label}</button>
        })}
      </nav>}
      {showingFeatured && recentTools.length > 0 && <section className="recent"><h2><Clock3 size={18} /> Recently used</h2><div>{recentTools.map(item => <a data-route href={'/tools/' + item.id} key={item.id}>{item.label}</a>)}</div></section>}
      {showingFeatured ? <>
        <ToolGrid title="Popular tools" items={popular} />
        <div className="category-directory"><div className="section-heading"><h2>Browse by category</h2><a data-route href="/tools">View all tools</a></div>
          <div className="category-list">{categories.map(item => { const Icon = iconFor(item.icon); return <a key={item.id} data-route href={'/category/' + item.id}><Icon size={20} /><span>{item.label}</span><small>{tools.filter(tool => tool.categoryId === item.id).length} tools</small></a> })}</div>
        </div>
      </> : normalized || selected !== 'all' ?
        <ToolGrid title={normalized ? 'Search results' : category ? 'Tools' : categories.find(item => item.id === selected)?.label || 'Tools'} items={filtered} count /> :
        categories.map(item => <ToolGrid key={item.id} title={item.label} items={filtered.filter(tool => tool.categoryId === item.id)} />)}
    </>
  )
}

function ToolGrid({ title, items, count }: { title: string; items: Tool[]; count?: boolean }) {
  return <section className="tool-section">
    <div className="section-heading"><h2>{title}</h2>{count && <span role="status">{items.length} {items.length === 1 ? 'tool' : 'tools'}</span>}</div>
    {items.length ? <div className="tool-grid">{items.map(item => {
      const Icon = iconFor(item.icon)
      return <a data-route href={'/tools/' + item.id} key={item.id} className="tool-card">
        <span className={'tool-icon tone-' + item.categoryId}><Icon size={22} strokeWidth={1.8} /></span>
        <span className="tool-text"><strong>{item.label}</strong><span>{item.description}</span></span>
      </a>
    })}</div> : <p className="empty">No tools match. Try a shorter search or another category.</p>}
  </section>
}

createRoot(document.getElementById('root')!).render(<App />)
