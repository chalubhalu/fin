import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AdvisorChatPanel } from "../features/advisor/AdvisorChatPanel";
import type { AdvisorMemory } from "../types/schemas/advisor";

function renderWithQuery(ui: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

describe("v3.24.0 Advisor Persistent Memory Drawer", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("opens memory drawer, renders memories, adds, pins/unpins, and forgets a memory", async () => {
    let memories: AdvisorMemory[] = [
      {
        id: "mem-1",
        category: "goal",
        memory_key: "goal_retire",
        content: "Target financial independence by age 52.",
        confidence: 1,
        source_kind: "user",
        source_thread_id: null,
        is_pinned: true,
        created_at: "2026-11-20T00:00:00Z",
        updated_at: "2026-11-20T00:00:00Z",
      },
      {
        id: "mem-2",
        category: "preference",
        memory_key: "pref_etf",
        content: "Prefer low-cost broad index ETFs over individual stocks.",
        confidence: 0.9,
        source_kind: "conversation",
        source_thread_id: "thread-1",
        is_pinned: false,
        created_at: "2026-11-21T00:00:00Z",
        updated_at: "2026-11-21T00:00:00Z",
      },
    ];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method ?? "GET").toUpperCase();

      if (url.includes("/api/v1/auth/csrf")) {
        return new Response(JSON.stringify({ csrf_token: "test-csrf" }), { status: 200 });
      }
      if (url.includes("/api/v1/advisor/prompts")) {
        return new Response(JSON.stringify({ scope: "overview", prompts: [] }), { status: 200 });
      }
      if (url.includes("/api/v1/system/llm")) {
        return new Response(
          JSON.stringify({
            provider: "ollama",
            model: "qwen2.5:14b",
            available: true,
            status: "ready",
          }),
          { status: 200 },
        );
      }
      if (url.includes("/api/v1/advisor/threads")) {
        return new Response(JSON.stringify({ threads: [] }), { status: 200 });
      }
      if (
        url.includes("/api/v1/advisor/memories") &&
        !url.includes("/api/v1/advisor/memories/") &&
        method === "GET"
      ) {
        return new Response(JSON.stringify({ memories }), { status: 200 });
      }
      if (
        url.includes("/api/v1/advisor/memories") &&
        !url.includes("/api/v1/advisor/memories/") &&
        method === "POST"
      ) {
        const body = JSON.parse(String(init?.body ?? "{}")) as {
          category?: string;
          content?: string;
        };
        const created: AdvisorMemory = {
          id: "mem-3",
          category: (body.category as AdvisorMemory["category"]) ?? "goal",
          memory_key: "user_mem_3",
          content: body.content ?? "",
          confidence: 1,
          source_kind: "user",
          source_thread_id: null,
          is_pinned: false,
          created_at: "2026-11-28T00:00:00Z",
          updated_at: "2026-11-28T00:00:00Z",
        };
        memories = [created, ...memories];
        return new Response(JSON.stringify(created), { status: 201 });
      }
      if (url.includes("/api/v1/advisor/memories/") && method === "PATCH") {
        const id = url.split("/").pop() ?? "";
        const body = JSON.parse(String(init?.body ?? "{}")) as { is_pinned?: boolean };
        memories = memories.map((m) =>
          m.id === id ? { ...m, is_pinned: body.is_pinned ?? m.is_pinned } : m,
        );
        const updated = memories.find((m) => m.id === id);
        return new Response(JSON.stringify(updated ?? {}), { status: 200 });
      }
      if (url.includes("/api/v1/advisor/memories/") && method === "DELETE") {
        const id = url.split("/").pop() ?? "";
        memories = memories.filter((m) => m.id !== id);
        return new Response(JSON.stringify({ deleted: true, id }), { status: 200 });
      }
      return new Response("Not Found", { status: 404 });
    });

    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<AdvisorChatPanel scope="household" onNavigate={vi.fn()} />);

    const toggleBtn = await screen.findByTestId("advisor-memory-toggle");
    fireEvent.click(toggleBtn);

    const drawer = await screen.findByTestId("advisor-memory-drawer");
    expect(drawer).toBeTruthy();

    expect(await screen.findByTestId("advisor-memory-mem-1")).toBeTruthy();
    expect(screen.getByText("Target financial independence by age 52.")).toBeTruthy();
    expect(screen.getByText("Pinned")).toBeTruthy();
    expect(screen.getByText("Learned")).toBeTruthy();
    expect(
      screen.getByText("Stored encrypted locally. Fin uses this across all conversations."),
    ).toBeTruthy();

    // Add a new memory
    const input = screen.getByTestId("advisor-memory-add-input");
    fireEvent.change(input, { target: { value: "Max out 401k before taxable brokerage." } });
    fireEvent.click(screen.getByTestId("advisor-memory-add-btn"));

    await waitFor(() => {
      expect(screen.getByText("Max out 401k before taxable brokerage.")).toBeTruthy();
    });

    // Pin the newly created memory
    const newRow = screen.getByTestId("advisor-memory-mem-3");
    const pinBtn = newRow.querySelector('button[aria-label="Pin memory"]');
    expect(pinBtn).toBeTruthy();
    fireEvent.click(pinBtn as HTMLButtonElement);

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([u, req]) =>
            String(u).includes("/api/v1/advisor/memories/mem-3") &&
            (req as RequestInit | undefined)?.method === "PATCH",
        ),
      ).toBe(true);
    });

    // Forget mem-2
    const row2 = screen.getByTestId("advisor-memory-mem-2");
    const forgetBtn = row2.querySelector('button[aria-label="Forget memory"]');
    expect(forgetBtn).toBeTruthy();
    fireEvent.click(forgetBtn as HTMLButtonElement);

    await waitFor(() => {
      expect(screen.queryByTestId("advisor-memory-mem-2")).toBeNull();
    });

    // Close drawer
    const closeBtn = screen.getByLabelText("Close memory");
    fireEvent.click(closeBtn);
    await waitFor(() => {
      expect(screen.queryByTestId("advisor-memory-drawer")).toBeNull();
    });
  });
});
