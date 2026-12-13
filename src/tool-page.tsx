import { useEffect, useRef, useState } from 'react'
import { Check, ChevronDown, ChevronUp, Download, FilePlus2, GripVertical, Link2, UploadCloud, X } from 'lucide-react'
import catalog from '../catalog.json'
import { iconFor } from './icons'
import Settings, { documentOutputs, submittedOptions } from './settings'
import { extension, extensions, fileSize, request, unavailable } from './types'
import type { Capabilities, Job, Options, Result, Tool } from './types'

type Selection = { file: File; url: string; id: number }
const terminal = ['completed', 'failed', 'cancelled']
const images = ['jpg', 'jpeg', 'png', 'gif', 'webp', 'avif']
const videos = ['mp4', 'webm']
const audio = ['mp3', 'wav', 'm4a', 'ogg', 'flac']

function useJob() {
  const [job, setJob] = useState<Job | null>(null)
  const [error, setError] = useState('')
  const [sending, setSending] = useState(false)
  const submitting = useRef<AbortController | null>(null)
  const busy = sending || Boolean(job && !terminal.includes(job.status))

  useEffect(() => () => submitting.current?.abort(), [])
  useEffect(() => {
    if (!job || terminal.includes(job.status)) return
    const controller = new AbortController()
    const timer = window.setTimeout(() => {
      request<Job>('/api/jobs/' + job.id, { signal: controller.signal }).then(setJob).catch(problem => {
        if (controller.signal.aborted) return
        setError(problem.message)
        setJob(previous => previous ? { ...previous, status: 'failed', stage: 'Status unavailable' } : previous)
      })
    }, 650)
    return () => { clearTimeout(timer); controller.abort() }
  }, [job])

  async function start(tool: string, options: Options, files: File[] = [], watermark?: File | null) {
    if (submitting.current) return
    const controller = new AbortController()
    submitting.current = controller
    setSending(true)
    setError('')
    setJob(null)
    const data = new FormData()
    data.append('tool', tool)
    data.append('options', JSON.stringify(options))
    files.forEach(file => data.append('files', file))
    if (watermark) data.append('watermark', watermark)
    try { setJob(await request<Job>('/api/jobs', { method: 'POST', body: data, signal: controller.signal })) }
    catch (problem) { if (!controller.signal.aborted) setError(problem instanceof Error ? problem.message : 'Upload failed.') }
    finally { submitting.current = null; setSending(false) }
  }

  async function cancel() {
    if (submitting.current) { submitting.current.abort(); return }
    if (!job) return
    try { setJob(await request<Job>('/api/jobs/' + job.id, { method: 'DELETE' })) }
    catch (problem) { setError(problem instanceof Error ? problem.message : 'Could not cancel.') }
  }

  function reset() {
    setJob(null)
    setError('')
  }

  return { job, error, sending, busy, start, cancel, reset }
}

export default function ToolPage({ tool, caps, connection, slowConnection, onRetry }: {
  tool: Tool; caps: Capabilities | null; connection: 'connecting' | 'ready' | 'failed';
  slowConnection: boolean; onRetry: () => void
}) {
  const Icon = iconFor(tool.icon)
  const category = catalog.categories.find(item => item.id === tool.categoryId)
  const reason = unavailable(tool, caps)
  return <>
    <div className="tool-heading">
      <div className="crumbs"><a data-route href="/">Home</a><span>/</span><a data-route href={'/category/' + tool.categoryId}>{category?.label}</a></div>
      <div className="heading-line"><span className={'tool-icon tone-' + tool.categoryId}><Icon size={26} /></span><h1>{tool.label}</h1></div>
      <p>{tool.description}</p>
    </div>
    {connection === 'connecting' ? <div className="panel notice" role="status" aria-busy="true">
      <strong>Connecting to the processing server…</strong>
      <p>{slowConnection ? 'The server is taking longer than usual. Free hosting may be starting up; please keep this page open.' : 'Checking which tools are available. This may take a moment.'}</p>
    </div> : connection === 'failed' || !caps ? <div className="panel notice" role="alert">
      <strong>Unable to reach the processing server.</strong>
      <p>It may be starting up or temporarily unavailable. Check your connection and try again.</p>
      <button className="button secondary" type="button" onClick={onRetry}>Retry connection</button>
    </div> : reason ? <div className="panel notice" role="status">{reason}</div> :
      tool.id === 'media' ? <MediaTool /> : <FileTool tool={tool} caps={caps} />}
  </>
}

function FileTool({ tool, caps }: { tool: Tool; caps: Capabilities }) {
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
  const accept = tool.kind === 'doc' ? Object.keys(caps.documentFormats).map(value => '.' + value).join(',') :
    tool.id === 'gif-video' ? '.gif' :
    tool.kind === 'image' && tool.id !== 'image-convert' ? extensions.image?.replace(',.svg', '') : extensions[tool.kind]

  useEffect(() => () => activeUrls.current.forEach(url => URL.revokeObjectURL(url)), [])

  function useFiles(incoming: FileList | File[]) {
    const all = [...incoming]
    const eligible = accept ? all.filter(file => accept.split(',').includes('.' + extension(file.name))) : all
    const nonEmpty = eligible.filter(file => file.size > 0)
    if (files.length + nonEmpty.length > caps.limits.files ||
      [...selection, ...nonEmpty].reduce((sum, file) => sum + file.size, 0) > caps.limits.uploadBytes) {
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
  return <div className="workspace">
    <form className="panel form-panel" onSubmit={event => {
      event.preventDefault()
      if (selection.length) void processing.start(tool.id, submittedOptions(tool, caps, selection, options), selection, watermark)
    }}>
      <div className={drag ? 'drop dragging' : 'drop'} onDragOver={event => { event.preventDefault(); if (!processing.busy) setDrag(true) }}
        onDragLeave={() => setDrag(false)} onDrop={event => { event.preventDefault(); setDrag(false); if (!processing.busy) useFiles(event.dataTransfer.files) }}>
        <UploadCloud size={34} strokeWidth={1.5} />
        <h2>Drop files here</h2>
        <p>{accept ? accept.replaceAll('.', '').toUpperCase().split(',').slice(0, 10).join(', ') + (accept.split(',').length > 10 ? ' and more' : '') : 'Choose files from your device'}</p>
        <input className="sr-only file-input" ref={fileInput} type="file" aria-label="Select files" tabIndex={-1} multiple accept={accept}
          disabled={processing.busy} onChange={event => { if (event.target.files) useFiles(event.target.files); event.target.value = '' }} />
        <button className="button secondary" type="button" disabled={processing.busy} onClick={() => fileInput.current?.click()}><FilePlus2 size={18} /> Browse files</button>
        <small>Up to {caps.limits.files} files · {fileSize(caps.limits.uploadBytes)} per batch</small>
      </div>
      {selectionError && <p className="error" role="alert">{selectionError}</p>}
      {files.length > 0 && <ul className="file-list">{files.map(({ file, id }, index) =>
        <li key={id}><span><strong>{file.name}</strong><small>{fileSize(file.size)}</small></span>
          {orderedFiles && <><button className="icon-button" disabled={index === 0 || processing.busy} aria-label={'Move ' + file.name + ' up'} type="button" onClick={() => move(index, index - 1)}><ChevronUp size={17} /></button>
            <button className="icon-button" disabled={index === files.length - 1 || processing.busy} aria-label={'Move ' + file.name + ' down'} type="button" onClick={() => move(index, index + 1)}><ChevronDown size={17} /></button></>}
          <button className="icon-button" disabled={processing.busy} aria-label={'Remove ' + file.name} type="button" onClick={() => remove(index)}><X size={17} /></button>
        </li>)}</ul>}
      {hasPreview && files.length === 1 && <div className="pdf-previews">
        <button className="button secondary" type="button" disabled={thumbnails.busy || processing.busy}
          onClick={() => { setPageOrder([]); void thumbnails.start('pdf-preview', { password: String(options.password || '') }, selection) }}>
          {thumbnails.busy ? 'Rendering pages…' : 'Preview PDF pages'}</button>
        {(thumbnails.error || thumbnails.job?.error) && <p className="error" role="alert">{thumbnails.error || thumbnails.job?.error}</p>}
        {previewPages.length > 0 && <div className="page-grid">{order.map((page, index) => <div key={page}
          draggable={tool.id === 'pdf-reorder'} onDragStart={() => { draggedPage.current = index }}
          onDragOver={event => { if (tool.id === 'pdf-reorder') event.preventDefault() }} onDrop={event => {
            event.preventDefault()
            if (draggedPage.current !== null) movePage(draggedPage.current, index)
            draggedPage.current = null
          }}><img loading="lazy" src={previewPages[page - 1]?.preview} alt={'PDF page ' + page} />
          <span>Page {page}</span>{tool.id === 'pdf-reorder' && <div className="page-controls"><GripVertical size={14} />
          <button className="icon-button" type="button" aria-label={'Move page ' + page + ' earlier'} disabled={index === 0} onClick={() => movePage(index, index - 1)}><ChevronUp size={16} /></button>
          <button className="icon-button" type="button" aria-label={'Move page ' + page + ' later'} disabled={index === order.length - 1} onClick={() => movePage(index, index + 1)}><ChevronDown size={16} /></button></div>}</div>)}</div>}
      </div>}
      <fieldset disabled={processing.busy} className="settings">
        <Settings tool={tool} caps={caps} files={selection} options={options} set={(key, value) => setOptions(previous => ({ ...previous, [key]: value }))}
          setMany={values => setOptions(previous => ({ ...previous, ...values }))} onWatermark={setWatermark} />
      </fieldset>
      <div className="form-actions">
        <button className="button primary" type="submit" disabled={!files.length || cannotConvert || processing.busy || (orderedFiles && files.length < 2)}>
          {processing.sending ? 'Uploading…' : processing.busy ? 'Processing…' : result?.status === 'failed' || result?.status === 'cancelled' ? 'Retry' : 'Process files'}</button>
        {processing.busy && <button className="button secondary" type="button" onClick={() => void processing.cancel()}>Cancel</button>}
      </div>
    </form>
    <div className="side-results">
      <JobStatus job={result} error={processing.error} />
      {result?.status === 'completed' ? <Results job={result} files={files} /> : <OriginalPreview files={files} />}
      <p className="privacy">Results expire after {caps.limits.ttlSeconds / 60} minutes. Download anything you want to keep.</p>
    </div>
  </div>
}

function OriginalPreview({ files }: { files: Selection[] }) {
  const file = files[0]
  if (!file) return <div className="panel waiting"><Download size={27} /><h2>Results</h2><p>Processed files will appear here.</p></div>
  const kind = extension(file.file.name)
  if (!images.includes(kind) && !videos.includes(kind) && !audio.includes(kind)) return null
  return <div className="panel results"><h2>Original preview</h2><Preview url={file.url} name={file.file.name} /></div>
}

function JobStatus({ job, error }: { job: Job | null; error: string }) {
  if (error || job?.error) return <p role="alert" className="error panel">{error || job?.error}</p>
  if (!job || job.status === 'completed') return null
  const progress = job.total && typeof job.done === 'number' ? Math.min(job.done, job.total) : undefined
  return <div className="panel job-status" role="status"><strong>{job.stage}</strong>
    {typeof job.etaSeconds === 'number' && job.etaSeconds > 0 && <p className="muted">
      About {job.etaSeconds < 60 ? job.etaSeconds + ' seconds' : Math.ceil(job.etaSeconds / 60) + ' min'} remaining
    </p>}
    {job.status !== 'cancelled' && <progress aria-label="Processing progress" value={progress} max={job.total || 1} />}</div>
}

function Preview({ url, name, poster, label }: { url: string; name: string; poster?: string | undefined; label?: string | undefined }) {
  const [failed, setFailed] = useState(false)
  useEffect(() => setFailed(false), [url])
  const kind = extension(name)
  if (images.includes(kind)) return <img className="result-preview" src={url} alt={name} loading="lazy" />
  if (videos.includes(kind)) return <>
    <video key={url} className="result-preview" controls playsInline preload="metadata" src={url} poster={poster}
      aria-label={label || name} onError={() => setFailed(true)} />
    {failed && <p role="alert">The preview could not play. Try downloading the prepared file, or prepare it again if it has expired.</p>}
  </>
  if (audio.includes(kind)) return <audio controls preload="metadata" src={url} aria-label={name} />
  return null
}

function Compare({ original, result }: { original: Selection; result: Result }) {
  const [position, setPosition] = useState(50)
  return <div className="compare">
    <div className="compare-images" style={{ '--position': position + '%' } as React.CSSProperties}>
      <img src={result.preview} alt="Processed image" />
      <img src={original.url} alt="Original image" />
    </div>
    <label>Before / after <input type="range" min="0" max="100" value={position} onChange={event => setPosition(Number(event.target.value))} /></label>
  </div>
}

function Results({ job, files, mediaPreview, poster }: { job: Job; files?: Selection[]; mediaPreview?: boolean; poster?: string | undefined }) {
  return <section className={'panel results' + (mediaPreview ? ' media-result' : '')} aria-label="Results">
    <h2><Check size={20} /> {mediaPreview ? 'Preview and download' : 'Results'}</h2>
    <p role="status">{job.results?.length || 0} {job.results?.length === 1 ? 'file' : 'files'} ready</p>
    {job.warnings?.map(warning => <p className="error" key={warning}>{warning}</p>)}
    {job.results?.map(item => {
      const original = files && item.sourceIndex !== undefined ? files[item.sourceIndex] : undefined
      const comparison = original && images.includes(extension(original.file.name)) && images.includes(extension(item.name))
      const originalPlayable = original && [...videos, ...audio].includes(extension(original.file.name))
        && [...videos, ...audio].includes(extension(item.name))
      const saved = item.sourceBytes ? (100 * (1 - item.bytes / item.sourceBytes)) : undefined
      return <article className="result" key={item.url}>
        {comparison ? <Compare original={original} result={item} /> : <>
          {originalPlayable && <details className="original-media"><summary>Original preview</summary>
            <Preview url={original.url} name={original.file.name} /></details>}
          <Preview url={item.preview} name={item.name} poster={poster} label={mediaPreview ? 'Prepared MP4 preview' : undefined} />
        </>}
        <strong>{item.name}</strong>
        <p>{item.sourceBytes ? fileSize(item.sourceBytes) + ' → ' : ''}{fileSize(item.bytes)}
          {saved !== undefined && <span> · {Math.abs(saved).toFixed(1)}% {saved >= 0 ? 'smaller' : 'larger'}</span>}</p>
        {item.note && <p>{item.note}</p>}
        <a className="button secondary" href={item.url} download={item.name}><Download size={17} />Download</a>
      </article>
    })}
    {job.bundle && <a className="button primary" href={job.bundle.url} download={job.bundle.name}><Download size={17} />Download all as ZIP</a>}
  </section>
}

function MediaTool() {
  const [url, setUrl] = useState('')
  const [analyzed, setAnalyzed] = useState('')
  const [format, setFormat] = useState('')
  const [height, setHeight] = useState('')
  const [bitrate, setBitrate] = useState('192')
  const [photos, setPhotos] = useState('')
  const analysis = useJob()
  const download = useJob()
  const detail = analyzed === url ? analysis.job?.detail : undefined
  const isPhotos = detail?.kind === 'photos'
  const choices = isPhotos ? [['photo', 'Individual photo'], ['zip', 'Photo collection (ZIP)']] : [
    ...(detail?.heights?.length ? [['mp4', 'MP4 video with audio']] : []), ...(detail?.audio ? [['mp3', 'MP3 audio']] : []),
  ]
  const output = choices.some(([key]) => key === format) ? format : choices[0]?.[0]
  const detected = (() => {
    try {
      const host = new URL(url).hostname.toLowerCase()
      return /(^|\.)(youtube\.com|youtu\.be)$/.test(host) ? 'YouTube' : /(^|\.)tiktok\.com$/.test(host) ? 'TikTok' :
        /(^|\.)instagram\.com$/.test(host) ? 'Instagram' : ''
    } catch { return '' }
  })()
  const thumbnail = detail?.thumbnailIndex !== undefined ? analysis.job?.results?.[detail.thumbnailIndex] : null
  return <div className="workspace">
    <div className="panel form-panel">
      <form onSubmit={event => { event.preventDefault(); setAnalyzed(url); setFormat(''); setHeight(''); setPhotos(''); download.reset(); void analysis.start('media', { url, action: 'analyze' }) }}>
        <label className="media-label">Media URL<div className="url-row"><Link2 size={21} /><input type="url" placeholder="Paste a YouTube, TikTok or Instagram link" required value={url}
          disabled={analysis.busy || download.busy} onChange={event => { setUrl(event.target.value); analysis.reset(); download.reset() }} /></div></label>
        {detected && <p role="status" className="muted">Detected: {detected}</p>}
        <p className="muted">Use a public post you have permission to download.</p>
        <button className="button primary" type="submit" disabled={analysis.busy || download.busy}>Analyze link</button>
        {analysis.busy && <button className="button secondary spaced" type="button" onClick={() => void analysis.cancel()}>Cancel</button>}
      </form>
      <JobStatus job={analysis.job} error={analysis.error} />
      {detail && <div className="media-summary">
        {thumbnail && <img src={thumbnail.preview} alt="Media thumbnail" />}
        <h2>{detail.title}</h2>
        <p>{detail.platform} · {isPhotos ? detail.photoCount + ' photos' : detail.duration ? Math.round(detail.duration) + ' seconds' : 'Video'}</p>
        {detail.caption && <details><summary>Caption</summary><p>{detail.caption}</p></details>}
        {choices.length ? <form onSubmit={event => {
          event.preventDefault()
          if (output) void download.start('media', { url, action: 'download', format: output, height, audioBitrate: bitrate,
            pages: output === 'photo' ? photos || '1' : photos })
        }}><div className="fields">
          <label>Format<select aria-label="Format" value={output} disabled={download.busy} onChange={event => { setFormat(event.target.value); download.reset() }}>{choices.map(([key, label]) => <option value={key} key={key}>{label}</option>)}</select></label>
          {output === 'mp4' && <label>Resolution<select aria-label="Resolution" value={height} disabled={download.busy} onChange={event => { setHeight(event.target.value); download.reset() }}><option value="">Best Available</option>
            {detail.heights?.map(value => <option key={value} value={value}>{value}p{value === 2160 ? ' (4K)' : ''}</option>)}</select></label>}
          {output === 'mp3' && <label>Encoding bitrate<select aria-label="Encoding bitrate" value={bitrate} disabled={download.busy} onChange={event => { setBitrate(event.target.value); download.reset() }}>{[128, 192, 256, 320].map(value => <option key={value} value={value}>{value} kbps</option>)}</select></label>}
          {isPhotos && <label>{output === 'photo' ? 'Photo number' : 'Photos (optional)'}<input value={photos} disabled={download.busy} onChange={event => { setPhotos(event.target.value); download.reset() }} placeholder={output === 'photo' ? '1' : 'All photos, or e.g. 1,3-5'} /></label>}
        </div>
        {output === 'mp3' && <p className="muted">A higher encoding bitrate cannot improve the original recording.</p>}
        <button className="button primary" type="submit" disabled={download.busy}>{output === 'mp4' ? 'Prepare video preview' : 'Prepare download'}</button>
        {download.busy && <button className="button secondary spaced" type="button" onClick={() => void download.cancel()}>Cancel</button>}</form> :
          <p className="error">This post has no supported downloadable formats.</p>}
      </div>}
    </div>
    <div className="side-results"><JobStatus job={download.job} error={download.error} />
      {download.job?.status === 'completed' ? <Results job={download.job} mediaPreview={output === 'mp4'} poster={thumbnail?.preview} /> :
        <div className="panel waiting"><Download size={27} /><h2>Download</h2><p>Your prepared media will appear here.</p></div>}</div>
  </div>
}
