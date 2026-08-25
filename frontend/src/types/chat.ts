export interface SourceReference {
  file_path: string
  start_line: number
  end_line: number
  score: number | null
}

export interface ChatResponse {
  answer: string
  sources: SourceReference[]
}

export interface Repository {
  id: string
  name: string
  path: string
  status: 'pending' | 'in_progress' | 'ready' | string
}

export interface IngestionResult {
  repository_id: string
  status: string
  files_discovered: number
  chunks_created: number
}

export interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
  sources?: SourceReference[]
}
