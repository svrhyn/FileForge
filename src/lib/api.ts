import catalog from '../../catalog.json'

export type Tool = typeof catalog.tools[number]
export type Category = typeof catalog.categories[number]
export type Options = Record<string, string | number | boolean>
export type CodecSet = { video: string[]; audio: string[] }

export type Capabilities = {
  imageFormats: string[]
  videoFormats: Record<string, CodecSet>
  audioFormats: string[]
  documentFormats: Record<string, string[]>
  ffmpeg: boolean
  media: boolean
  office: boolean
  ocr: boolean
  stabilize: boolean
  interpolate: boolean
  aiImage: boolean
  aiVideo: boolean
  limits: { uploadBytes: number; files: number; ttlSeconds: number }
}

export type Result = {
  name: string
  bytes: number
  url: string
  preview: string
  sourceBytes?: number
  sourceIndex?: number
  note?: string
}

export type Media = {
  platform: string
  title: string
  caption?: string
  kind: 'video' | 'photos'
  duration?: number
  thumbnailIndex?: number
  heights?: number[]
  audio?: boolean
  photoCount?: number
}

export type Job = {
  id: string
  status: 'queued' | 'running' | 'completed' | 'failed' | 'cancelled'
  stage: string
  done?: number
  total?: number
  etaSeconds?: number | null
  results?: Result[]
  warnings?: string[]
  error?: string
  detail?: Media
  bundle?: Pick<Result, 'name' | 'bytes' | 'url'>
}

export const extensions: Record<string, string> = {
  image: '.jpg,.jpeg,.png,.webp,.avif,.gif,.heic,.heif,.bmp,.tif,.tiff,.ico,.svg',
  video: '.mp4,.mov,.avi,.mkv,.webm,.mpeg,.mpg,.wmv,.flv,.gif,.m4v',
  audio: '.mp3,.wav,.aac,.flac,.ogg,.opus,.m4a,.wma,.aiff,.aif,.mp4,.mov,.avi,.webm,.mkv,.mpeg,.mpg,.wmv,.flv,.m4v',
  pdf: '.pdf',
  zip: '.zip',
}

export function fileSize(bytes: number) {
  if (bytes < 1024) return bytes + ' B'
  if (bytes < 1024 ** 2) return (bytes / 1024).toFixed(1) + ' KiB'
  if (bytes < 1024 ** 3) return (bytes / 1024 ** 2).toFixed(1) + ' MiB'
  return (bytes / 1024 ** 3).toFixed(2) + ' GiB'
}

export function extension(name: string) {
  return name.toLowerCase().split('.').at(-1) || ''
}

export function unavailable(tool: Tool, caps: Capabilities | null) {
  if (!caps) return 'Checking tool availability.'
  if (tool.id === 'media' && !caps.media) return 'The media downloader is disabled on this server.'
  if (tool.id === 'pdf-ocr' && !caps.ocr) return 'Install Tesseract with English language data to enable OCR.'
  if (['audio', 'video'].includes(tool.kind) && !caps.ffmpeg) return 'Install FFmpeg to enable audio and video processing.'
  if (tool.id === 'audio-merge' && !caps.audioFormats.includes('mp3')) return 'The FFmpeg build does not include MP3 encoding.'
  if (['video-merge', 'gif-video'].includes(tool.id) && !caps.videoFormats.mp4?.video.includes('libx264')) {
    return 'This tool requires H.264 encoding in FFmpeg.'
  }
  if (tool.id === 'video-gif' && !caps.videoFormats.gif) return 'The FFmpeg build does not include GIF encoding.'
  return ''
}

export async function request<T>(url: string, options?: RequestInit): Promise<T> {
  const result = await fetch(url, options)
  if (!result.ok) {
    const error = await result.json().catch(() => null) as { detail?: unknown } | null
    throw new Error(typeof error?.detail === 'string' ? error.detail : 'The processing server could not complete the request.')
  }
  return result.json() as Promise<T>
}
