import type { ReactNode } from 'react'
import { extension } from '../lib/api'
import type { Capabilities, Options, Tool } from '../lib/api'

type Choice = string | [string, string]
type SettingsProps = {
  tool: Tool
  caps: Capabilities
  files: File[]
  options: Options
  set: (key: string, value: string | number | boolean) => void
  setMany: (values: Options) => void
  onWatermark: (file: File | null) => void
}

const audioLabels: Record<string, string> = {
  libmp3lame: 'MP3', libopus: 'Opus', libvorbis: 'Vorbis', pcm_s16le: 'PCM',
  aac: 'AAC', flac: 'FLAC', mp2: 'MP2', wmav2: 'WMA',
}
const videoLabels: Record<string, string> = {
  libx264: 'H.264', libx265: 'H.265', 'libvpx-vp9': 'VP9', 'libsvtav1': 'AV1 (SVT)', 'libaom-av1': 'AV1 (AOM)',
  mpeg4: 'MPEG-4', mpeg2video: 'MPEG-2', wmv2: 'WMV', gif: 'GIF', flv: 'Flash Video',
}
const specialFormats: Record<string, string> = {
  'ocr-txt': 'Editable text (OCR)',
  'searchable-pdf': 'Searchable PDF (OCR)',
}
const formats = (values: string[]): Choice[] => values.map(value => [value, specialFormats[value] || value.toUpperCase()])

export function documentOutputs(files: File[], caps: Capabilities) {
  const [first, ...otherTypes] = [...new Set(files.map(file => extension(file.name)))]
  return first ? (caps.documentFormats[first] || []).filter(output =>
    otherTypes.every(type => caps.documentFormats[type]?.includes(output))) : []
}

export function submittedOptions(tool: Tool, caps: Capabilities, files: File[], options: Options): Options {
  const settings = { ...options }
  if (tool.id === 'document-convert' && !settings.format) settings.format = documentOutputs(files, caps)[0] || ''
  if (tool.id === 'image-convert' && !settings.format) settings.format = caps.imageFormats.includes('webp') ? 'webp' : caps.imageFormats[0] || ''
  if (tool.id === 'audio-convert' && !settings.format) settings.format = caps.audioFormats.includes('mp3') ? 'mp3' : caps.audioFormats[0] || ''
  if (tool.id === 'video-convert' && !settings.format) settings.format = caps.videoFormats.mp4 ? 'mp4' : Object.keys(caps.videoFormats)[0] || ''
  if (settings.targetImageSize) settings.targetKB = Number(settings.targetImageSize) * (settings.imageUnit === 'MiB' ? 1024 : 1)
  if (settings.targetVideoSize) settings.targetMB = Number(settings.targetVideoSize) * (settings.videoUnit === 'GiB' ? 1024 : 1)
  return settings
}

export default function ToolSettings({ tool, caps, files, options, set, setMany, onWatermark }: SettingsProps) {
  const id = tool.id
  const numeric = (key: string, label: string, min: number, max: number, defaultValue: number | string = '', step = 1) => (
    <label>
      {label}
      <input
        type="number"
        min={min}
        max={max}
        step={step}
        value={String(options[key] ?? defaultValue)}
        onChange={event => set(key, event.target.value)}
      />
    </label>
  )
  const dropdown = (key: string, label: string, values: Choice[], initial = '', changed?: (value: string) => void) => (
    <label>
      {label}
      <select
        value={String(options[key] ?? initial)}
        onChange={event => (changed || ((value: string) => set(key, value)))(event.target.value)}
      >
        {values.map(item => {
          const [value, text] = typeof item === 'string' ? [item, item] : item
          return <option key={value} value={value}>{text}</option>
        })}
      </select>
    </label>
  )
  const toggle = (key: string, label: string, initial = false) => (
    <label className="toggle">
      <input
        type="checkbox"
        checked={Boolean(options[key] ?? initial)}
        onChange={event => set(key, event.target.checked)}
      />
      {label}
    </label>
  )
  const textfield = (key: string, label: string, placeholder = '', type = 'text') => (
    <label>
      {label}
      <input
        type={type}
        placeholder={placeholder}
        value={String(options[key] ?? '')}
        onChange={event => set(key, event.target.value)}
      />
    </label>
  )
  const slider = (key: string, label: string, defaultValue: number, min = 10, max = 100) => (
    <label>
      {label} <output>{String(options[key] ?? defaultValue)}</output>
      <input
        type="range"
        min={min}
        max={max}
        value={Number(options[key] ?? defaultValue)}
        onChange={event => set(key, Number(event.target.value))}
      />
    </label>
  )
  const dimensions = <>{numeric('width', 'Width (px)', 1, 8192)}{numeric('height', 'Height (px)', 1, 8192)}{toggle('lock', 'Lock aspect ratio', true)}</>
  const duration = <>{numeric('start', 'Start (seconds)', 0, 21600, 0, .01)}{numeric('end', 'End (seconds)', 0, 21600, '', .01)}</>
  const position = <>{numeric('left', 'Left (px)', 0, 8192, 0)}{numeric('top', 'Top (px)', 0, 8192, 0)}</>
  const resolutions: Choice[] = [
    ['', 'Keep original'],
    ...[480, 720, 1080, 1440, 2160].map(value => [String(value), value === 2160 ? '2160p (4K)' : value + 'p'] as [string, string]),
  ]

  let basic: ReactNode
  let advanced: ReactNode
  let helper: ReactNode

  if (id.startsWith('image-')) {
    const outputChoices = id === 'image-convert' ? formats(caps.imageFormats) : [['', 'Automatic'] as Choice, ...formats(caps.imageFormats)]
    const format = dropdown('format', 'Output format', outputChoices, id === 'image-convert' ? (caps.imageFormats.includes('webp') ? 'webp' : caps.imageFormats[0]) : '')
    basic = format
    if (id === 'image-compress') {
      basic = <>{dropdown('preset', 'Compression', [['low', 'Low'], ['medium', 'Medium'], ['high', 'High'], ['custom', 'Custom']], 'medium',
        value => setMany({ preset: value, quality: { low: 92, medium: 80, high: 58, custom: 80 }[value] ?? 80 }))}
        {format}{slider('quality', 'Quality', 80)}</>
      advanced = <>{numeric('targetImageSize', 'Target size', 1, 99999, '', .01)}{dropdown('imageUnit', 'Size unit', ['KiB', 'MiB'], 'KiB')}
        {numeric('minimumQuality', 'Minimum quality', 10, Number(options.quality ?? 80), Math.min(35, Number(options.quality ?? 80)))}
        {dimensions}{toggle('strip', 'Remove metadata', true)}</>
      helper = 'Target size applies to JPEG, WebP, AVIF, and HEIC. Lossless formats may not get smaller.'
    } else if (id === 'image-enhance') {
      basic = <>{dropdown('scale', 'Upscale', ['1', '2', '4', '8'].map(value => [value, value + '×'] as [string, string]), '2')}{format}
        {slider('sharpen', 'Sharpen and reduce blur', 45, 0, 250)}</>
      advanced = <>{dimensions}{numeric('denoise', 'Denoise / artifact reduction (0–3)', 0, 3, 0)}
        {slider('brightness', 'Brightness', 100, 0, 250)}{slider('contrast', 'Contrast', 100, 0, 250)}
        {slider('saturation', 'Saturation', 100, 0, 250)}{toggle('autocontrast', 'Automatic color correction')}</>
      helper = 'Uses conventional resizing and filters. AI super-resolution and face restoration are not available; resizing cannot recover missing detail.'
    } else if (id === 'image-crop') {
      basic = <>{position}{numeric('width', 'Crop width (px)', 1, 8192)}{numeric('height', 'Crop height (px)', 1, 8192)}{format}</>
    } else if (id === 'image-rotate') {
      basic = <>{numeric('angle', 'Clockwise rotation (°)', -360, 360, 90)}{format}{toggle('flipX', 'Flip horizontally')}{toggle('flipY', 'Flip vertically')}</>
    } else if (id === 'image-background') {
      basic = <>{position}{slider('tolerance', 'Color tolerance', 28, 0, 255)}</>
      helper = 'Samples a pixel from a solid background. PNG output preserves transparency; this is not AI segmentation.'
    } else {
      basic = <>{format}{dimensions}</>
      advanced = <>{slider('quality', 'Quality', 80)}{textfield('background', 'Solid background color', '#ffffff', 'color')}{toggle('strip', 'Remove metadata')}{toggle('firstFrame', 'Export first frame only')}</>
    }
  } else if (tool.kind === 'video' && id !== 'video-merge') {
    const output = id === 'video-gif' ? 'gif' : String(options.format || (caps.videoFormats.mp4 ? 'mp4' : Object.keys(caps.videoFormats)[0]))
    const codec = caps.videoFormats[output]
    basic = <>{!['video-gif', 'gif-video'].includes(id) && dropdown('format', 'Container', formats(Object.keys(caps.videoFormats)), output,
      value => setMany({ format: value, videoCodec: '', audioCodec: '' }))}
      {dropdown('resolution', 'Height', resolutions)}
      {id === 'video-compress' && slider('compression', 'Compression (higher = smaller)', 27, 10, 48)}
      {id === 'video-trim' && duration}
      {id === 'video-crop' && <>{position}{numeric('width', 'Crop width (px)', 2, 8192)}{numeric('height', 'Crop height (px)', 2, 8192)}</>}</>
    advanced = <>{codec?.video.length && dropdown('videoCodec', 'Video codec', [['', 'Automatic'], ...codec.video.map(value => [value, videoLabels[value] || value] as [string, string])])}
      {codec?.audio.length ? dropdown('audioCodec', 'Audio codec', [['', 'Automatic'], ...codec.audio.map(value => [value, audioLabels[value] || value] as [string, string])]) : null}
      {numeric('fps', 'Frames per second', 1, 120)}
      {id !== 'video-crop' && numeric('width', 'Custom width (requires height)', 120, 3840)}
      {numeric('videoBitrate', 'Video bitrate (kbps)', 25, 70000)}{numeric('audioBitrate', 'Audio bitrate (kbps)', 16, 512, 128)}
      {toggle('mute', 'Remove audio')}
      {id === 'video-compress' && <>{numeric('targetVideoSize', 'Approximate target size', .05, 4096, '', .01)}{dropdown('videoUnit', 'Size unit', ['MiB', 'GiB'], 'MiB')}</>}
      {id === 'video-enhance' && <>{numeric('sharpen', 'Sharpen / blur reduction', 0, 2, 0, .1)}
        {numeric('denoise', 'Noise reduction', 0, 12, 0, .1)}{numeric('brightness', 'Brightness', -1, 1, 0, .1)}
        {numeric('contrast', 'Contrast', .1, 3, 1, .1)}{numeric('saturation', 'Saturation', 0, 3, 1, .1)}
        {caps.stabilize && toggle('stabilize', 'Stabilize video')}{caps.interpolate && toggle('interpolate', 'Interpolate frames (set 30 or 60 fps)')}</>}</>
    if (id === 'video-enhance') helper = 'Uses conventional FFmpeg filters. AI video upscaling is unavailable. Higher resolutions and interpolation can take substantially longer.'
  } else if (tool.kind === 'audio' && id !== 'audio-merge') {
    basic = <>{dropdown('format', 'Output format', formats(caps.audioFormats), caps.audioFormats.includes('mp3') ? 'mp3' : caps.audioFormats[0])}
      {id === 'audio-trim' && duration}</>
    advanced = <>{numeric('audioBitrate', 'Audio bitrate (kbps)', 8, 512, 192)}
      {dropdown('sampleRate', 'Sample rate', [['', 'Keep original'], ...[22050, 32000, 44100, 48000, 96000].map(value => [String(value), value + ' Hz'] as [string, string])])}
      {dropdown('channels', 'Channels', [['', 'Keep original'], ['1', 'Mono'], ['2', 'Stereo']])}
      {numeric('volume', 'Volume (%)', 0, 300, 100)}{toggle('normalize', 'Normalize loudness')}
      {id !== 'audio-trim' && duration}</>
  } else if (id === 'document-convert') {
    const outputs = documentOutputs(files, caps)
    basic = <>{outputs.length > 0 && dropdown('format', 'Convert to', formats(outputs), outputs[0])}
      {files.length > 1 && files.every(file => ['jpg', 'jpeg', 'png'].includes(extension(file.name))) && toggle('combine', 'Combine images into one PDF')}</>
    helper = files.length && !outputs.length ? 'No common conversion is available for the selected files. Try another format or process each source separately.' :
      'Complex layouts and OCR output may need manual corrections.' + (caps.office ? '' : ' Install LibreOffice to enable more Office conversions.')
  } else if (tool.kind === 'pdf') {
    const selections = ['split', 'extract', 'delete', 'reorder', 'rotate', 'number', 'watermark', 'crop', 'text', 'images']
    const pages = textfield('pages', id === 'pdf-reorder' ? 'Page order' : 'Pages (optional)', id === 'pdf-reorder' ? '3,1,2' : '1,3–5')
    const password = textfield('password', 'Source password (if required)', '', 'password')
    basic = <>{selections.includes(id.slice(4)) && pages}
      {id === 'pdf-rotate' && dropdown('angle', 'Rotation', [['90', '90° clockwise'], ['-90', '90° counterclockwise'], ['180', '180°']], '90')}
      {id === 'pdf-watermark' && <>{textfield('text', 'Text watermark', 'FileForge')}<label>Or upload a PNG or JPEG watermark<input type="file" accept="image/png,image/jpeg" onChange={event => onWatermark(event.target.files?.[0] || null)} /></label></>}
      {id === 'pdf-crop' && <>{['left', 'top', 'right', 'bottom'].map(side => <span key={side}>{numeric(side, side.charAt(0).toUpperCase() + side.slice(1) + ' margin (pt)', 0, 2000, 12, .1)}</span>)}</>}
      {id === 'pdf-unlock' && password}{id === 'pdf-protect' && textfield('newPassword', 'New password', '4–40 UTF-8 bytes', 'password')}
      {id === 'pdf-compress' && dropdown('preset', 'Compression', [['low', 'Low'], ['medium', 'Medium'], ['high', 'High'], ['custom', 'Custom']], 'medium')}</>
    advanced = <>{id !== 'pdf-unlock' && password}
      {id === 'pdf-compress' && <>{options.preset === 'custom' && <>{numeric('dpi', 'Target image DPI', 50, 600, 150)}{slider('quality', 'Image quality', 74, 20)}</>}{toggle('strip', 'Remove metadata', true)}</>}
      {id === 'pdf-ocr' && numeric('dpi', 'Recognition DPI', 72, 400, 200)}</>
  }

  if (!basic && !advanced && !helper) return null
  return (
    <>
      {helper && <p className="muted settings-help">{helper}</p>}
      {basic && <div className="fields">{basic}</div>}
      {advanced && <details className="advanced"><summary>Advanced settings</summary><div className="fields">{advanced}</div></details>}
    </>
  )
}
