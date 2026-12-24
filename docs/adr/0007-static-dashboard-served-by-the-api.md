# 0007: Serve the dashboard as static files from the API

Status: accepted, 2026-12-24

## Context

The plan had two services: FastAPI and a Next.js server. Every page here depends on race data and on
simulations that the browser asks for itself, so a Node server would only pass requests along.

## Decision

Next.js builds plain files (`output: "export"`), and FastAPI serves them next to `/api/v1`. The race,
driver, view and scenario live in the query string, because a static export cannot know race ids in
advance.

Jobs run in two threads of the same process and not in a pool of processes as first planned. The
compiled race loop releases the lock that would hold other threads back, and the fitted models stay in
memory once.

## Consequences

- One process and one address: no cross-origin rules, and `pitwall serve` is the whole product.
- Node is needed to build the dashboard, not to run it.
- Pages show a loading state first. Search engines see no race content, which is fine for a local tool.
- One process serves one person or a small group. It is not built for public traffic.
- For work on the interface, `pnpm dev` passes `/api` on to port 8000.
