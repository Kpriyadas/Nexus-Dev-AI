import { useState } from 'react'
import type { Repository } from './types/chat'
import { ChatWindow } from './components/ChatWindow'
import { RepositorySelector } from './components/RepositorySelector'
import './App.css'

export default function App() {
  const [selectedRepository, setSelectedRepository] = useState<Repository | null>(null)

  return (
    <div className="app">
      <header className="app-header">
        <h1>Nexus Dev AI</h1>
        <p>AI-powered software engineering assistant (RAG)</p>
      </header>

      <main className="layout">
        <RepositorySelector selected={selectedRepository} onChange={setSelectedRepository} />
        <ChatWindow selectedRepository={selectedRepository} />
      </main>
    </div>
  )
}
