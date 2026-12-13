import { useState } from 'react'
import { ArrowRight, Search } from 'lucide-react'
import catalog from '../../catalog.json'
import type { Category, Tool } from '../lib/api'
import { iconFor } from '../lib/icons'

const categories = catalog.categories
const tools = catalog.tools

export default function HomePage({ home, category, recent }: {
  home: boolean
  category: Category | undefined
  recent: string[]
}) {
  const [query, setQuery] = useState('')
  const normalized = query.trim().toLowerCase()

  if (home) {
    const popular = catalog.popular.map(id => tools.find(tool => tool.id === id)!).filter(Boolean)
    const recentTools = recent.map(id => tools.find(tool => tool.id === id)).filter((item): item is Tool => Boolean(item))
    const matching = normalized
      ? tools.filter(tool => {
          const catLabel = categories.find(item => item.id === tool.categoryId)?.label || ''
          return (tool.label + ' ' + tool.description + ' ' + catLabel).toLowerCase().includes(normalized)
        })
      : recentTools.length > 0 ? recentTools : popular

    const heading = normalized
      ? `Results (${matching.length})`
      : recentTools.length > 0 ? 'Recently used' : 'Popular tools'

    return (
      <section className="landing">
        <div className="landing-header">
          <h1>Everything your files need<span>.</span></h1>
          <p>Download. Convert. Compress. Enhance.</p>
        </div>

        <label className="search landing-search">
          <span className="sr-only">Search tools</span>
          <input
            type="search"
            value={query}
            onChange={event => setQuery(event.target.value)}
            placeholder="Search tools, formats, or tasks…"
            autoFocus
          />
          <Search size={20} aria-hidden="true" />
        </label>

        <div className="landing-results">
          <h2 role="status">{heading}</h2>
          {matching.length > 0 ? (
            <div className="result-rows">
              {matching.map(item => {
                const Icon = iconFor(item.icon)
                const catLabel = categories.find(entry => entry.id === item.categoryId)?.label
                return (
                  <a data-route href={'/tools/' + item.id} key={item.id} className="result-row">
                    <span className={'tool-icon tone-' + item.categoryId}><Icon size={19} /></span>
                    <span className="tool-text">
                      <strong>{item.label}</strong>
                      <span>{item.description}</span>
                    </span>
                    {catLabel && <small className="row-category">{catLabel}</small>}
                    <ArrowRight size={16} className="row-arrow" aria-hidden="true" />
                  </a>
                )
              })}
            </div>
          ) : (
            <p className="empty">No tools match &ldquo;{query.trim()}&rdquo;. Try another keyword or pick a category on the left.</p>
          )}
        </div>
      </section>
    )
  }

  const items = category ? tools.filter(tool => tool.categoryId === category.id) : tools
  const filtered = normalized
    ? items.filter(tool => (tool.label + ' ' + tool.description).toLowerCase().includes(normalized))
    : items
  const CategoryIcon = category ? iconFor(category.icon) : null

  return (
    <section className="category-view">
      <div className="page-heading">
        <div className="heading-line">
          {CategoryIcon && category && (
            <span className={'tool-icon tone-' + category.id}><CategoryIcon size={24} /></span>
          )}
          <h1>{category?.label || 'All Tools'}</h1>
        </div>
        {category && <p>{category.description}</p>}
        <label className="search directory-search">
          <span className="sr-only">Filter tools in this category</span>
          <input
            type="search"
            value={query}
            onChange={event => setQuery(event.target.value)}
            placeholder={category ? `Filter ${category.label.toLowerCase()}…` : 'Filter all tools…'}
          />
          <Search size={19} aria-hidden="true" />
        </label>
      </div>

      <div className="section-heading">
        <h2>Available tools</h2>
        <span role="status">{filtered.length} {filtered.length === 1 ? 'tool' : 'tools'}</span>
      </div>

      {filtered.length > 0 ? (
        <div className="tool-grid">
          {filtered.map(item => {
            const Icon = iconFor(item.icon)
            return (
              <a data-route href={'/tools/' + item.id} key={item.id} className="tool-card">
                <span className={'tool-icon tone-' + item.categoryId}><Icon size={22} /></span>
                <span className="tool-text">
                  <strong>{item.label}</strong>
                  <span>{item.description}</span>
                </span>
              </a>
            )
          })}
        </div>
      ) : (
        <p className="empty">No tools match your filter.</p>
      )}
    </section>
  )
}
