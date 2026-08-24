import type { SourceReference } from '../types/chat'

interface SourceReferencesProps {
  sources: SourceReference[]
}

export function SourceReferences({ sources }: SourceReferencesProps) {
  if (!sources.length) return null

  return (
    <div className="sources">
      <div className="sources-title">Sources</div>
      {sources.map((source, index) => (
        <div key={index} className="source-item">
          <span className="source-file">{source.file_path}</span>
          <span className="source-lines">
            lines {source.start_line}-{source.end_line}
            {source.score !== null && (
              <span className="source-score"> ({Math.round(source.score * 100)}%)</span>
            )}
          </span>
        </div>
      ))}
    </div>
  )
}
