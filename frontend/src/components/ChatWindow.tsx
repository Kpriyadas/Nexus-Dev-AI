import { FormEvent, useState } from 'react'
import type { Repository } from '../types/chat'
import { useChat } from '../hooks/useChat'
import { SourceReferences } from './SourceReferences'

interface ChatWindowProps {
  selectedRepository: Repository | null
}

export function ChatWindow({ selectedRepository }: ChatWindowProps) {
  const [input, setInput] = useState('')
  const { messages, loading, error, ask, ingest } = useChat(
    selectedRepository ? selectedRepository.id : null,
  )

  const onSubmit = (event: FormEvent) => {
    event.preventDefault()
    void ask(input)
    setInput('')
  }

  return (
    <section className="chat-window">
      <header className="chat-header">
        <h2>AI Assistant</h2>
        {selectedRepository && (
          <button
            className="ingest-button"
            disabled={loading}
            onClick={() => void ingest(selectedRepository.id)}
          >
            Ingest repository
          </button>
        )}
      </header>

      <div className="messages">
        {messages.length === 0 && !loading && (
          <p className="empty-state">
            Ask a question about the codebase, e.g. &quot;Where is authentication
            implemented?&quot;
          </p>
        )}

        {messages.map((message, index) => (
          <article key={index} className={`message message-${message.role}`}>
            <div className="message-content">{message.content}</div>
            {'sources' in message && message.sources && (
              <SourceReferences sources={message.sources} />
            )}
          </article>
        ))}

        {loading && <p className="loading">Thinking…</p>}
        {error && <p className="error-banner">{error}</p>}
      </div>

      <form className="chat-form" onSubmit={onSubmit}>
        <input
          value={input}
          onChange={(event) => setInput(event.target.value)}
          placeholder={
            selectedRepository
              ? `Ask about ${selectedRepository.name}…`
              : 'Select a repository first…'
          }
          disabled={loading}
        />
        <button type="submit" disabled={loading || !input.trim()}>
          Send
        </button>
      </form>
    </section>
  )
}
