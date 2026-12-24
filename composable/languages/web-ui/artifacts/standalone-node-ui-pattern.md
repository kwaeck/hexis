# Standalone Node UI Server & Safe DOM Pattern

## 1. Purpose

Demonstrate a clean, self-contained Node.js + TypeScript web UI architecture: shared Zod contract, same-origin Hono server with graceful shutdown, and XSS-safe DOM rendering.

## 2. Behaviour & Constraints

* Validate all API inputs with Zod before performing side effects.
* Bind local standalone tools to `127.0.0.1` by default and shut down cleanly on `SIGINT`/`SIGTERM`.
* Render dynamic text exclusively via `.textContent` / DOM builders, never `.innerHTML`.

## 3. Approved Implementation

### Shared Contract (`src/shared/item.ts`)

```ts
import { z } from "zod";

export const CreateItemSchema = z.object({
  title: z.string().trim().min(1, "Title is required").max(120),
});

export type CreateItemInput = z.infer<typeof CreateItemSchema>;

export interface Item {
  id: string;
  title: string;
}
```

### Standalone Server (`src/server/index.ts`)

```ts
import { serve } from "@hono/node-server";
import { serveStatic } from "@hono/node-server/serve-static";
import { Hono } from "hono";
import { CreateItemSchema, type Item } from "../shared/item.js";

const items: Item[] = [];
const app = new Hono();

app.get("/api/items", (c) => c.json({ items }));

app.post("/api/items", async (c) => {
  const parsed = CreateItemSchema.safeParse(await c.req.json().catch(() => null));
  if (!parsed.success) {
    return c.json({ error: "validation_failed", issues: parsed.error.issues }, 400);
  }
  const item: Item = { id: crypto.randomUUID(), title: parsed.data.title };
  items.push(item);
  return c.json({ item }, 201);
});

app.use("/*", serveStatic({ root: "./dist/ui" }));

const port = Number(process.env.PORT ?? 3000);
const host = process.env.HOST ?? "127.0.0.1";
const server = serve({ fetch: app.fetch, hostname: host, port });

for (const signal of ["SIGINT", "SIGTERM"] as const) {
  process.on(signal, () => server.close(() => process.exit(0)));
}
```

### Safe DOM Rendering (`src/ui/components/item-list.ts`)

```ts
import type { Item } from "../../shared/item.js";

export function renderItemList(container: HTMLElement, items: readonly Item[]): void {
  container.replaceChildren();

  if (items.length === 0) {
    const empty = document.createElement("p");
    empty.className = "empty-state";
    empty.textContent = "No items yet. Add one above to get started.";
    container.append(empty);
    return;
  }

  const list = document.createElement("ul");
  list.className = "item-list";
  for (const item of items) {
    const li = document.createElement("li");
    li.className = "item-list__row";
    li.textContent = item.title; // Safe: never uses innerHTML
    list.append(li);
  }
  container.append(list);
}
```

## 4. Tests & Verification

* Run `tsc --noEmit`, linter/formatter, Vitest API tests, and Playwright E2E/visual verification against the running server.
