import { useState } from 'react'
import { Download, Globe } from 'jiggicons-react'
import { useJob } from '../lib/useJob'
import { JobStatus, Results } from './ResultPanel'

function detectPlatform(url: string) {
  try {
    const host = new URL(url).hostname.toLowerCase()
    if (/(^|\.)(youtube\.com|youtu\.be)$/.test(host)) return 'YouTube'
    if (/(^|\.)tiktok\.com$/.test(host)) return 'TikTok'
    if (/(^|\.)instagram\.com$/.test(host)) return 'Instagram'
    return ''
  } catch {
    return ''
  }
}

export default function MediaTool() {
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
  const choices = isPhotos
    ? [['photo', 'Individual photo'], ['zip', 'Photo collection (ZIP)']]
    : [
        ...(detail?.heights?.length ? [['mp4', 'MP4 video with audio']] : []),
        ...(detail?.audio ? [['mp3', 'MP3 audio']] : []),
      ]
  const output = choices.some(([key]) => key === format) ? format : choices[0]?.[0]
  const detected = detectPlatform(url)
  const thumbnail = detail?.thumbnailIndex !== undefined ? analysis.job?.results?.[detail.thumbnailIndex] : null

  return (
    <div className="workspace">
      <div className="panel form-panel">
        <form
          onSubmit={event => {
            event.preventDefault()
            setAnalyzed(url)
            setFormat('')
            setHeight('')
            setPhotos('')
            download.reset()
            void analysis.start('media', { url, action: 'analyze' })
          }}
        >
          <label className="media-label">
            Media URL
            <div className="url-row">
              <Globe sound size={21} />
              <input
                type="url"
                placeholder="Paste a YouTube, TikTok or Instagram link"
                required
                value={url}
                disabled={analysis.busy || download.busy}
                onChange={event => { setUrl(event.target.value); analysis.reset(); download.reset() }}
              />
            </div>
          </label>
          {detected && <p role="status" className="muted">Detected: {detected}</p>}
          <p className="muted">Use a public post you have permission to download.</p>
          <button className="button primary" type="submit" disabled={analysis.busy || download.busy}>Analyze link</button>
          {analysis.busy && (
            <button className="button secondary spaced" type="button" onClick={() => void analysis.cancel()}>Cancel</button>
          )}
        </form>

        <JobStatus job={analysis.job} error={analysis.error} />

        {detail && (
          <div className="media-summary">
            {thumbnail && <img src={thumbnail.preview} alt="Media thumbnail" />}
            <h2>{detail.title}</h2>
            <p>
              {detail.platform} · {isPhotos ? detail.photoCount + ' photos' : detail.duration ? Math.round(detail.duration) + ' seconds' : 'Video'}
            </p>
            {detail.caption && <details><summary>Caption</summary><p>{detail.caption}</p></details>}

            {choices.length ? (
              <form
                onSubmit={event => {
                  event.preventDefault()
                  if (output) {
                    void download.start('media', {
                      url,
                      action: 'download',
                      format: output,
                      height,
                      audioBitrate: bitrate,
                      pages: output === 'photo' ? photos || '1' : photos,
                    })
                  }
                }}
              >
                <div className="fields">
                  <label>
                    Format
                    <select aria-label="Format" value={output} disabled={download.busy} onChange={event => { setFormat(event.target.value); download.reset() }}>
                      {choices.map(([key, label]) => <option value={key} key={key}>{label}</option>)}
                    </select>
                  </label>
                  {output === 'mp4' && (
                    <label>
                      Resolution
                      <select aria-label="Resolution" value={height} disabled={download.busy} onChange={event => { setHeight(event.target.value); download.reset() }}>
                        <option value="">Best Available</option>
                        {detail.heights?.map(value => <option key={value} value={value}>{value}p{value === 2160 ? ' (4K)' : ''}</option>)}
                      </select>
                    </label>
                  )}
                  {output === 'mp3' && (
                    <label>
                      Encoding bitrate
                      <select aria-label="Encoding bitrate" value={bitrate} disabled={download.busy} onChange={event => { setBitrate(event.target.value); download.reset() }}>
                        {[128, 192, 256, 320].map(value => <option key={value} value={value}>{value} kbps</option>)}
                      </select>
                    </label>
                  )}
                  {isPhotos && (
                    <label>
                      {output === 'photo' ? 'Photo number' : 'Photos (optional)'}
                      <input
                        value={photos}
                        disabled={download.busy}
                        onChange={event => { setPhotos(event.target.value); download.reset() }}
                        placeholder={output === 'photo' ? '1' : 'All photos, or e.g. 1,3-5'}
                      />
                    </label>
                  )}
                </div>
                {output === 'mp3' && <p className="muted">A higher encoding bitrate cannot improve the original recording.</p>}
                <button className="button primary" type="submit" disabled={download.busy}>
                  {output === 'mp4' ? 'Prepare video preview' : 'Prepare download'}
                </button>
                {download.busy && (
                  <button className="button secondary spaced" type="button" onClick={() => void download.cancel()}>Cancel</button>
                )}
              </form>
            ) : (
              <p className="error">This post has no supported downloadable formats.</p>
            )}
          </div>
        )}
      </div>

      <div className="side-results">
        <JobStatus job={download.job} error={download.error} />
        {download.job?.status === 'completed' ? (
          <Results job={download.job} mediaPreview={output === 'mp4'} poster={thumbnail?.preview} />
        ) : (
          <div className="panel waiting">
            <Download sound size={27} />
            <h2>Download</h2>
            <p>Your prepared media will appear here.</p>
          </div>
        )}
      </div>
    </div>
  )
}
