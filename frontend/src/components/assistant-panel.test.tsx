import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AssistantPanel } from "./assistant-panel";
import { createAssistantConversation, getAssistantConversation, getDocumentPage, listAssistantConversations, renameAssistantConversation, sendAssistantMessage } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  createAssistantConversation: vi.fn(), deleteAssistantConversation: vi.fn(), getAssistantConversation: vi.fn(),
  getDocumentPage: vi.fn(), listAssistantConversations: vi.fn(), renameAssistantConversation: vi.fn(), sendAssistantMessage: vi.fn(),
}));

const conversation = { id: "conv-1", project_id: "project-1", title: "Water balance", created_at: "2026-01-01", updated_at: "2026-01-01", message_count: 2 };
const history = { ...conversation, messages: [
  { id: "m1", role: "user" as const, content: "How much water is required?", citations: [], created_at: "2026-01-01" },
  { id: "m2", role: "assistant" as const, content: "The plan states 85 KLD.", citations: [{ id: "chunk-1", evidence_type: "document" as const, document_id: "doc-1", version_id: "ver-1", document_name: "plan.pdf", version_number: 2, page_start: 12, page_end: 12, section_path: ["Water balance"], excerpt: "Water demand is 85 KLD.", extraction_method: "pymupdf", sha256: "abc", regulatory_source: null }], created_at: "2026-01-01" },
] };

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}><AssistantPanel projectId="project-1"/></QueryClientProvider>);
}

describe("project assistant panel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(listAssistantConversations).mockResolvedValue([conversation]);
    vi.mocked(getAssistantConversation).mockResolvedValue(history);
    vi.mocked(getDocumentPage).mockResolvedValue({ document_id: "doc-1", version_id: "ver-1", version_number: 2, document_name: "plan.pdf", page_number: 12, extraction_method: "pymupdf", text: "Water demand is 85 KLD." });
  });

  it("loads persistent history, sends a question, and opens the cited extracted page", async () => {
    vi.mocked(sendAssistantMessage).mockResolvedValue({ conversation_id: "conv-1", user_message: history.messages[0], assistant_message: history.messages[1], retrieval: { mode: "lexical", document_evidence_count: 1, regulatory_evidence_count: 0 }, preliminary: true });
    mount();
    expect(await screen.findByText("The plan states 85 KLD.")).toBeInTheDocument();
    expect(screen.getByText(/plan.pdf.*v2.*p. 12/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Open extracted cited page" }));
    expect(await screen.findByText("Water demand is 85 KLD.")).toBeInTheDocument();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "Compare this with available supply" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(sendAssistantMessage).toHaveBeenCalledWith("project-1", "conv-1", "Compare this with available supply"));
  });

  it("creates a new conversation and reports provider configuration errors clearly", async () => {
    vi.mocked(createAssistantConversation).mockResolvedValue({ ...conversation, id: "conv-2", title: "New conversation" });
    vi.mocked(sendAssistantMessage).mockRejectedValue(new Error("The MineSage AI assistant is not configured. Set LLM_PROVIDER, LLM_MODEL, and LLM_API_KEY on the backend."));
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "New conversation" }));
    await waitFor(() => expect(createAssistantConversation).toHaveBeenCalledWith("project-1"));
    fireEvent.change(await screen.findByRole("textbox"), { target: { value: "Tell me about the mine" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("assistant is not configured");
  });
});
