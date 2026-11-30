import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DocumentsPanel } from "./documents-panel";
import { listDocuments, uploadDocument } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  listDocuments: vi.fn(), uploadDocument: vi.fn(), uploadDocumentVersion: vi.fn(),
  getDocumentPages: vi.fn(), getDocumentDetails: vi.fn(), retryDocumentProcessing: vi.fn(),
  searchDocuments: vi.fn(), getDocumentOriginal: vi.fn(),
}));

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}><DocumentsPanel projectId="project-1"/></QueryClientProvider>);
}

describe("project documents panel", () => {
  beforeEach(() => vi.clearAllMocks());
  it("shows loading and empty states from the documents API", async () => {
    vi.mocked(listDocuments).mockImplementation(() => new Promise(() => {}));
    const view = mount();
    expect(screen.getByText("Loading documents…")).toBeInTheDocument();
    view.unmount();
    vi.mocked(listDocuments).mockResolvedValue([]);
    mount();
    expect(await screen.findByText("No documents have been uploaded to this project.")).toBeInTheDocument();
  });

  it("validates the selected file and submits a supported document", async () => {
    vi.mocked(listDocuments).mockResolvedValue([]);
    vi.mocked(uploadDocument).mockResolvedValue({ document_id:"doc-1", version:{ id:"v1", version_number:1, original_filename:"plan.pdf", media_type:"application/pdf", byte_size:12, sha256:"abc", processing_status:"queued", extraction_method:null, error_code:null, created_at:null }, job_id:"job-1", job_status:"queued" });
    mount();
    const input = screen.getByLabelText("PDF or DOCX");
    const invalid = new File(["bad"], "plan.exe", { type:"application/octet-stream" });
    fireEvent.change(input, { target:{ files:[invalid] } });
    expect(await screen.findByRole("alert")).toHaveTextContent("Choose a PDF or DOCX file.");
    const valid = new File(["%PDF-1.7"], "plan.pdf", { type:"application/pdf" });
    fireEvent.change(input, { target:{ files:[valid] } });
    fireEvent.click(screen.getByRole("button", { name:"Upload document" }));
    await waitFor(() => expect(uploadDocument).toHaveBeenCalledWith("project-1", valid, "plan.pdf", "other", expect.any(Function)));
    expect(await screen.findByRole("status")).toHaveTextContent("Upload received");
  });
});
