import catalog from '../../catalog.json'
import FileTool from '../components/FileTool'
import MediaTool from '../components/MediaTool'
import { unavailable } from '../lib/api'
import type { Capabilities, Tool } from '../lib/api'
import { iconFor } from '../lib/icons'

export default function ToolPage({ tool, caps, connection, slowConnection, onRetry }: {
  tool: Tool
  caps: Capabilities | null
  connection: 'connecting' | 'ready' | 'failed'
  slowConnection: boolean
  onRetry: () => void
}) {
  const Icon = iconFor(tool.icon)
  const category = catalog.categories.find(item => item.id === tool.categoryId)
  const reason = unavailable(tool, caps)

  return (
    <>
      <div className="tool-heading">
        <div className="crumbs">
          <a data-route href="/">Home</a>
          <span>/</span>
          <a data-route href={'/category/' + tool.categoryId}>{category?.label}</a>
        </div>
        <div className="heading-line">
          <span className={'tool-icon tone-' + tool.categoryId}><Icon size={26} /></span>
          <h1>{tool.label}</h1>
        </div>
        <p>{tool.description}</p>
      </div>

      {connection === 'connecting' ? (
        <div className="panel notice" role="status" aria-busy="true">
          <strong>Connecting to the processing server…</strong>
          <p>
            {slowConnection
              ? 'The server is taking longer than usual. Free hosting may be starting up; please keep this page open.'
              : 'Checking which tools are available. This may take a moment.'}
          </p>
        </div>
      ) : connection === 'failed' || !caps ? (
        <div className="panel notice" role="alert">
          <strong>Unable to reach the processing server.</strong>
          <p>It may be starting up or temporarily unavailable. Check your connection and try again.</p>
          <button className="button secondary" type="button" onClick={onRetry}>Retry connection</button>
        </div>
      ) : reason ? (
        <div className="panel notice" role="status">{reason}</div>
      ) : tool.id === 'media' ? (
        <MediaTool />
      ) : (
        <FileTool tool={tool} caps={caps} />
      )}
    </>
  )
}
