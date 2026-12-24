# React Component & Server-State Pattern

## 1. Purpose

Demonstrate clean React + TypeScript separation of server state (TanStack Query), explicit multi-state UI handling, semantic HTML, and accessible Testing Library verification.

## 2. Approved Implementation

```tsx
import { useQuery } from "@tanstack/react-query";

export interface ProjectSummary {
  id: string;
  name: string;
  status: "active" | "archived";
}

interface ProjectListProps {
  fetchProjects: (signal: AbortSignal) => Promise<ProjectSummary[]>;
  onSelect: (projectId: string) => void;
}

export function ProjectList({ fetchProjects, onSelect }: ProjectListProps) {
  const { data, isPending, isError, error, refetch } = useQuery({
    queryKey: ["projects"],
    queryFn: ({ signal }) => fetchProjects(signal),
  });

  if (isPending) {
    return <p role="status" aria-live="polite">Loading projects…</p>;
  }

  if (isError) {
    return (
      <div role="alert" className="alert alert--error">
        <p>Could not load projects: {error instanceof Error ? error.message : "Unknown error"}</p>
        <button type="button" onClick={() => void refetch()}>Retry</button>
      </div>
    );
  }

  if (data.length === 0) {
    return <p className="empty-state">No projects yet. Create one to get started.</p>;
  }

  return (
    <ul className="project-list">
      {data.map((project) => (
        <li key={project.id}>
          <button type="button" onClick={() => onSelect(project.id)}>
            <span>{project.name}</span>
            <span className="badge">{project.status}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}
```
