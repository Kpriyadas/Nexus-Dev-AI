import { useCallback, useEffect, useState } from 'react'
import type { ChatMessage } from '../types/chat'
import { ingestRepository, sendChatMessage } from '../services/api'

export function useChat(repositoryId: string | null) {
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setMessages([])
    setError(null)
  }, [repositoryId])

  const ask = useCallback(
    async (question: string) => {
      if (!question.trim() || loading) return

      setError(null)
      setLoading(true)
      setMessages((prev) => [...prev, { role: 'user', content: question }])

      try {
        const response = await sendChatMessage(question, repositoryId)
        setMessages((prev) => [
          ...prev,
          {
            role: 'assistant',
            content: response.answer,
            sources: response.sources,
          },
        ])
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Something went wrong')
      } finally {
        setLoading(false)
      }
    },
    [repositoryId, loading],
  )

  const ingest = useCallback(
    async (id: string | null): Promise<string> => {
      if (!id) return 'Select a repository first.'
      setError(null)
      setLoading(true)
      try {
        const result = await ingestRepository(id)
        return `Ingested ${result.files_discovered} files into ${result.chunks_created} chunks.`
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Ingestion failed')
        return ''
      } finally {
        setLoading(false)
      }
    },
    [],
  )

  return { messages, loading, error, ask, ingest }
}
