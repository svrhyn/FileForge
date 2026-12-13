import { useEffect, useRef, useState } from 'react'
import { Folder, Upload } from 'jiggicons-react'
import { ChevronDown, ChevronUp, GripVertical, X } from 'lucide-react'
import { extension, extensions, fileSize } from '../lib/api'
import type { Capabilities, Options, Tool } from '../lib/api'
import { useJob } from '../lib/useJob'
import { JobStatus, OriginalPreview, Results } from './ResultPanel'
import type { Selection } from './ResultPanel'
import ToolSettings, { documentOutputs, submittedOptions } from './ToolSettings'

export default function FileTool({ tool, caps }: { tool: Tool; caps: Capabilities }) {
  const [files, setFiles] = useState<Selection[]>([])
  const [options, setOptions] = useState<Options>({})
  const [watermark, setWatermark] = useState<File | null>(null)
  const [selectionError, setSelectionError] = useState('')
  const [drag, setDrag] = useState(false)
  const [pageOrder, setPageOrder] = useState<number[]>([])
  const activeUrls = useRef(new Set<string>())
  const nextId = useRef(1)
  const fileInput = useRef<HTMLInputElement>(null)
  const draggedPage = useRef<number | null>(null)
  const processing = useJob()
  const thumbnails = useJob()

  const hasPreview = tool.kind === 'pdf' && tool.id !== 'pdf-merge'
  const selection = files.map(item => item.file)
  const accept = tool.kind === 'doc'
    ? Object.keys(caps.documentFormats).map(value => '.' + value).join(',')
    : tool.id === 'gif-video'
      ? '.gif'
      : tool.kind === 'image' && tool.id !== 'image-convert'
        ? extensions.image?.replace(',.svg', '')
        : extensions[tool.kind]

  useEffect(() => () => activeUrls.current.forEach(url => URL.revokeObjectURL(url)), [])

  function useFiles(incoming: FileList | File[]) {
    const all = [...incoming]
    const eligible = accept ? all.filter(file => accept.split(',').includes('.' + extension(file.name))) : all
    const nonEmpty = eligible.filter(file => file.size > 0)
    if (
      files.length + nonEmpty.length > caps.limits.files ||
      [...selection, ...nonEmpty].reduce((sum, file) => sum + file.size, 0) > caps.limits.uploadBytes
    ) {
      setSelectionError('This selection exceeds the batch or upload limit shown below.')
      return
    }
    setSelectionError(nonEmpty.length !== all.length ? 'Unsupported or empty files were not added.' : '')
    if (nonEmpty.length) {
      setFiles(previous => [...previous, ...nonEmpty.map(file => {
        const url = URL.createObjectURL(file)
        activeUrls.current.add(url)
        return { file, url, id: nextId.current++ }
      })])
      setPageOrder([])
      thumbnails.reset()
      processing.reset()
      if (tool.id === 'document-convert') setOptions(previous => ({ ...previous, format: '', combine: false }))
    }
  }

  function remove(index: number) {
    const removed = files[index]
    if (!removed) return
    URL.revokeObjectURL(removed.url)
    activeUrls.current.delete(removed.url)
    setFiles(files.filter((_, offset) => offset !== index))
    setPageOrder([])
    thumbnails.reset()
    processing.reset()
    if (tool.id === 'document-convert') setOptions(previous => ({ ...previous, format: '', combine: false }))
  }

  function move(from: number, to: number) {
    if (to < 0 || to >= files.length) return
    const next = [...files]
    const [item] = next.splice(from, 1)
    if (!item) return
    next.splice(to, 0, item)
    setFiles(next)
    setPageOrder([])
  }

  const previewPages = thumbnails.job?.results || []
  const order = pageOrder.length ? pageOrder : previewPages.map((_, index) => index + 1)

  function movePage(from: number, to: number) {
    if (to < 0 || to >= order.length || to === from) return
    const next = [...order]
    const [page] = next.splice(from, 1)
    if (page === undefined) return
    next.splice(to, 0, page)
    setPageOrder(next)
    setOptions(previous => ({ ...previous, pages: next.join(',') }))
  }

  const orderedFiles = ['pdf-merge', 'video-merge', 'audio-merge'].includes(tool.id)
  const cannotConvert = tool.id === 'document-convert' && files.length > 0 && !documentOutputs(selection, caps).length
  const result = processing.job

  return (
    <div className="workspace">
      <form
        className="panel form-panel"
        onSubmit={event => {
          event.preventDefault()
          if (selection.length) void processing.start(tool.id, submittedOptions(tool, caps, selection, options), selection, watermark)
        }}
      >
        <div
          className={drag ? 'drop dragging' : 'drop'}
          onDragOver={event => { event.preventDefault(); if (!processing.busy) setDrag(true) }}
          onDragLeave={() => setDrag(false)}
          onDrop={event => { event.preventDefault(); setDrag(false); if (!processing.busy) useFiles(event.dataTransfer.files) }}
        >
          <Upload sound size={34} />
          <h2>Drop files here</h2>
          <p>
            {accept
              ? accept.replaceAll('.', '').toUpperCase().split(',').slice(0, 10).join(', ') + (accept.split(',').length > 10 ? ' and more' : '')
              : 'Choose files from your device'}
          </p>
          <input
            className="sr-only file-input"
            ref={fileInput}
            type="file"
            aria-label="Select files"
            tabIndex={-1}
            multiple
            accept={accept}
            disabled={processing.busy}
            onChange={event => { if (event.target.files) useFiles(event.target.files); event.target.value = '' }}
          />
          <button className="button secondary" type="button" disabled={processing.busy} onClick={() => fileInput.current?.click()}>
            <Folder sound size={18} /> Browse files
          </button>
          <small>Up to {caps.limits.files} files · {fileSize(caps.limits.uploadBytes)} per batch</small>
        </div>

        {selectionError && <p className="error" role="alert">{selectionError}</p>}

        {files.length > 0 && (
          <ul className="file-list">
            {files.map(({ file, id }, index) => (
              <li key={id}>
                <span><strong>{file.name}</strong><small>{fileSize(file.size)}</small></span>
                {orderedFiles && (
                  <>
                    <button className="icon-button" disabled={index === 0 || processing.busy} aria-label={'Move ' + file.name + ' up'} type="button" onClick={() => move(index, index - 1)}>
                      <ChevronUp size={17} />
                    </button>
                    <button className="icon-button" disabled={index === files.length - 1 || processing.busy} aria-label={'Move ' + file.name + ' down'} type="button" onClick={() => move(index, index + 1)}>
                      <ChevronDown size={17} />
                    </button>
                  </>
                )}
                <button className="icon-button" disabled={processing.busy} aria-label={'Remove ' + file.name} type="button" onClick={() => remove(index)}>
                  <X size={17} />
                </button>
              </li>
            ))}
          </ul>
        )}

        {hasPreview && files.length === 1 && (
          <div className="pdf-previews">
            <button
              className="button secondary"
              type="button"
              disabled={thumbnails.busy || processing.busy}
              onClick={() => { setPageOrder([]); void thumbnails.start('pdf-preview', { password: String(options.password || '') }, selection) }}
            >
              {thumbnails.busy ? 'Rendering pages…' : 'Preview PDF pages'}
            </button>
            {(thumbnails.error || thumbnails.job?.error) && <p className="error" role="alert">{thumbnails.error || thumbnails.job?.error}</p>}
            {previewPages.length > 0 && (
              <div className="page-grid">
                {order.map((page, index) => (
                  <div
                    key={page}
                    draggable={tool.id === 'pdf-reorder'}
                    onDragStart={() => { draggedPage.current = index }}
                    onDragOver={event => { if (tool.id === 'pdf-reorder') event.preventDefault() }}
                    onDrop={event => {
                      event.preventDefault()
                      if (draggedPage.current !== null) movePage(draggedPage.current, index)
                      draggedPage.current = null
                    }}
                  >
                    <img loading="lazy" src={previewPages[page - 1]?.preview} alt={'PDF page ' + page} />
                    <span>Page {page}</span>
                    {tool.id === 'pdf-reorder' && (
                      <div className="page-controls">
                        <GripVertical size={14} />
                        <button className="icon-button" type="button" aria-label={'Move page ' + page + ' earlier'} disabled={index === 0} onClick={() => movePage(index, index - 1)}>
                          <ChevronUp size={16} />
                        </button>
                        <button className="icon-button" type="button" aria-label={'Move page ' + page + ' later'} disabled={index === order.length - 1} onClick={() => movePage(index, index + 1)}>
                          <ChevronDown size={16} />
                        </button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        <fieldset disabled={processing.busy} className="settings">
          <ToolSettings
            tool={tool}
            caps={caps}
            files={selection}
            options={options}
            set={(key, value) => setOptions(previous => ({ ...previous, [key]: value }))}
            setMany={values => setOptions(previous => ({ ...previous, ...values }))}
            onWatermark={setWatermark}
          />
        </fieldset>

        <div className="form-actions">
          <button className="button primary" type="submit" disabled={!files.length || cannotConvert || processing.busy || (orderedFiles && files.length < 2)}>
            {processing.sending ? 'Uploading…' : processing.busy ? 'Processing…' : result?.status === 'failed' || result?.status === 'cancelled' ? 'Retry' : 'Process files'}
          </button>
          {processing.busy && (
            <button className="button secondary" type="button" onClick={() => void processing.cancel()}>Cancel</button>
          )}
        </div>
      </form>

      <div className="side-results">
        <JobStatus job={result} error={processing.error} />
        {result?.status === 'completed' ? <Results job={result} files={files} /> : <OriginalPreview files={files} />}
        <p className="privacy">Results expire after {caps.limits.ttlSeconds / 60} minutes. Download anything you want to keep.</p>
      </div>
    </div>
  )
}
