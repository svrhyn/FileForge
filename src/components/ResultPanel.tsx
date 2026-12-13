import { useEffect, useState } from 'react'
import type { CSSProperties } from 'react'
import { Download } from 'jiggicons-react'
import { Check } from 'lucide-react'
import { extension, fileSize } from '../lib/api'
import type { Job, Result } from '../lib/api'

export type Selection = { file: File; url: string; id: number }

const PREVIEW_IMAGES = ['jpg', 'jpeg', 'png', 'gif', 'webp', 'avif']
const PREVIEW_VIDEOS = ['mp4', 'webm']
const PREVIEW_AUDIO = ['mp3', 'wav', 'm4a', 'ogg', 'flac']

export function OriginalPreview({ files }: { files: Selection[] }) {
  const file = files[0]
  if (!file) {
    return (
      <div className="panel waiting">
        <Download sound size={27} />
        <h2>Results</h2>
        <p>Processed files will appear here.</p>
      </div>
    )
  }
  const kind = extension(file.file.name)
  if (!PREVIEW_IMAGES.includes(kind) && !PREVIEW_VIDEOS.includes(kind) && !PREVIEW_AUDIO.includes(kind)) {
    return null
  }
  return (
    <div className="panel results">
      <h2>Original preview</h2>
      <Preview url={file.url} name={file.file.name} />
    </div>
  )
}

export function JobStatus({ job, error }: { job: Job | null; error: string }) {
  if (error || job?.error) return <p role="alert" className="error panel">{error || job?.error}</p>
  if (!job || job.status === 'completed') return null
  const progress = job.total && typeof job.done === 'number' ? Math.min(job.done, job.total) : undefined
  return (
    <div className="panel job-status" role="status">
      <strong>{job.stage}</strong>
      {typeof job.etaSeconds === 'number' && job.etaSeconds > 0 && (
        <p className="muted">
          About {job.etaSeconds < 60 ? job.etaSeconds + ' seconds' : Math.ceil(job.etaSeconds / 60) + ' min'} remaining
        </p>
      )}
      {job.status !== 'cancelled' && <progress aria-label="Processing progress" value={progress} max={job.total || 1} />}
    </div>
  )
}

function Preview({ url, name, poster, label }: {
  url: string
  name: string
  poster?: string | undefined
  label?: string | undefined
}) {
  const [failed, setFailed] = useState(false)
  useEffect(() => setFailed(false), [url])
  const kind = extension(name)

  if (PREVIEW_IMAGES.includes(kind)) {
    return <img className="result-preview" src={url} alt={name} loading="lazy" />
  }
  if (PREVIEW_VIDEOS.includes(kind)) {
    return (
      <>
        <video
          key={url}
          className="result-preview"
          controls
          playsInline
          preload="metadata"
          src={url}
          poster={poster}
          aria-label={label || name}
          onError={() => setFailed(true)}
        />
        {failed && (
          <p role="alert">
            The preview could not play. Try downloading the prepared file, or prepare it again if it has expired.
          </p>
        )}
      </>
    )
  }
  if (PREVIEW_AUDIO.includes(kind)) {
    return <audio controls preload="metadata" src={url} aria-label={name} />
  }
  return null
}

function Compare({ original, result }: { original: Selection; result: Result }) {
  const [position, setPosition] = useState(50)
  return (
    <div className="compare">
      <div className="compare-images" style={{ '--position': position + '%' } as CSSProperties}>
        <img src={result.preview} alt="Processed image" />
        <img src={original.url} alt="Original image" />
      </div>
      <label>
        Before / after
        <input type="range" min="0" max="100" value={position} onChange={event => setPosition(Number(event.target.value))} />
      </label>
    </div>
  )
}

export function Results({ job, files, mediaPreview, poster }: {
  job: Job
  files?: Selection[]
  mediaPreview?: boolean
  poster?: string | undefined
}) {
  return (
    <section className={'panel results' + (mediaPreview ? ' media-result' : '')} aria-label="Results">
      <h2><Check size={20} /> {mediaPreview ? 'Preview and download' : 'Results'}</h2>
      <p role="status">{job.results?.length || 0} {job.results?.length === 1 ? 'file' : 'files'} ready</p>
      {job.warnings?.map(warning => <p className="error" key={warning}>{warning}</p>)}
      {job.results?.map(item => {
        const original = files && item.sourceIndex !== undefined ? files[item.sourceIndex] : undefined
        const comparison = original
          && PREVIEW_IMAGES.includes(extension(original.file.name))
          && PREVIEW_IMAGES.includes(extension(item.name))
        const originalPlayable = original
          && [...PREVIEW_VIDEOS, ...PREVIEW_AUDIO].includes(extension(original.file.name))
          && [...PREVIEW_VIDEOS, ...PREVIEW_AUDIO].includes(extension(item.name))
        const saved = item.sourceBytes ? (100 * (1 - item.bytes / item.sourceBytes)) : undefined
        return (
          <article className="result" key={item.url}>
            {comparison ? (
              <Compare original={original} result={item} />
            ) : (
              <>
                {originalPlayable && (
                  <details className="original-media">
                    <summary>Original preview</summary>
                    <Preview url={original.url} name={original.file.name} />
                  </details>
                )}
                <Preview
                  url={item.preview}
                  name={item.name}
                  poster={poster}
                  label={mediaPreview ? 'Prepared MP4 preview' : undefined}
                />
              </>
            )}
            <strong>{item.name}</strong>
            <p>
              {item.sourceBytes ? fileSize(item.sourceBytes) + ' → ' : ''}{fileSize(item.bytes)}
              {saved !== undefined && <span> · {Math.abs(saved).toFixed(1)}% {saved >= 0 ? 'smaller' : 'larger'}</span>}
            </p>
            {item.note && <p>{item.note}</p>}
            <a className="button secondary" href={item.url} download={item.name}><Download sound size={17} />Download</a>
          </article>
        )
      })}
      {job.bundle && (
        <a className="button primary" href={job.bundle.url} download={job.bundle.name}>
          <Download sound size={17} />Download all as ZIP
        </a>
      )}
    </section>
  )
}
