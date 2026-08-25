import { FormEvent, useEffect, useState } from 'react'
import type { Repository } from '../types/chat'
import { createRepository, fetchRepositories } from '../services/api'

interface RepositorySelectorProps {
  selected: Repository | null
  onChange: (repository: Repository | null) => void
}

export function RepositorySelector({ selected, onChange }: RepositorySelectorProps) {
  const [repositories, setRepositories] = useState<Repository[]>([])
  const [name, setName] = useState('')
  const [path, setPath] = useState('')
  const [error, setError] = useState<string | null>(null)

  const refresh = async () => {
    try {
      setRepositories(await fetchRepositories())
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load repositories')
    }
  }

  useEffect(() => {
    // AbortController keeps StrictMode's dev double-mount from issuing two
    // live requests; the first attempt is cancelled on cleanup.
    const controller = new AbortController()
    void (async () => {
      try {
        const data = await fetchRepositories(controller.signal)
        if (controller.signal.aborted) return
        setRepositories(data)
        setError(null)
      } catch (err) {
        if (controller.signal.aborted) return
        setError(err instanceof Error ? err.message : 'Could not load repositories')
      }
    })()
    return () => controller.abort()
  }, [])

  const onConnect = async (event: FormEvent) => {
    event.preventDefault()
    if (!name.trim() || !path.trim()) return
    try {
      const repository = await createRepository(name, path)
      await refresh()
      onChange(repository)
      setName('')
      setPath('')
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not connect repository')
    }
  }

  return (
    <section className="repo-panel">
      <h2>Repository Explorer</h2>

      <label htmlFor="repo-select">Repository</label>
      <select
        id="repo-select"
        value={selected?.id ?? ''}
        onChange={(event) =>
          onChange(repositories.find((r) => r.id === event.target.value) ?? null)
        }
      >
        <option value="">— none —</option>
        {repositories.map((repository) => (
          <option key={repository.id} value={repository.id}>
            {repository.name} ({repository.status})
          </option>
        ))}
      </select>

      {selected && (
        <p className="repo-path">
          <code>{selected.path}</code>
        </p>
      )}

      <form className="connect-form" onSubmit={(event) => void onConnect(event)}>
        <input
          value={name}
          onChange={(event) => setName(event.target.value)}
          placeholder="Repository name"
        />
        <input
          value={path}
          onChange={(event) => setPath(event.target.value)}
          placeholder="Local path, e.g. D:\projects\my-app"
        />
        <button type="submit">Connect</button>
      </form>

      {error && <p className="error-banner">{error}</p>}
    </section>
  )
}
