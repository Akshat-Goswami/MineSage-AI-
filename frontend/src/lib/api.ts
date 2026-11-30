import type { Project, Stats, User } from "./types";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";
let accessToken: string | null = null;
let refreshPromise: Promise<boolean> | null = null;

export function setAccessToken(token: string | null) { accessToken = token; }
export function hasAccessToken() { return Boolean(accessToken); }

async function raw(path: string, init: RequestInit = {}, retry = true): Promise<Response> {
  const headers = new Headers(init.headers);
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  let response: Response;
  try { response = await fetch(`${API_URL}${path}`, { ...init, headers, credentials: "include" }); }
  catch { throw new Error("Cannot reach MineSage AI API. Check that the API is running."); }
  if (response.status === 401 && retry && !path.startsWith("/auth/")) {
    if (!refreshPromise) refreshPromise = refreshSession().finally(() => { refreshPromise = null; });
    if (await refreshPromise) return raw(path, init, false);
  }
  return response;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await raw(path, init);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const detail = typeof body.detail === "string" ? body.detail : body.detail?.message;
    throw new Error(detail || `Request failed (${response.status})`);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

type AuthResponse = { access_token: string; token_type: string; user: User };
export async function login(email: string, password: string) { const res = await request<AuthResponse>("/auth/login", { method: "POST", body: JSON.stringify({ email, password }) }); setAccessToken(res.access_token); return res.user; }
export async function register(values: { email: string; full_name: string; password: string; organization_name: string }) { const res = await request<AuthResponse>("/auth/register", { method: "POST", body: JSON.stringify(values) }); setAccessToken(res.access_token); return res.user; }
export async function refreshSession() { try { const res = await request<AuthResponse>("/auth/refresh", { method: "POST" }); setAccessToken(res.access_token); return true; } catch { setAccessToken(null); return false; } }
export async function logout() { try { await raw("/auth/logout", { method: "POST" }, false); } finally { setAccessToken(null); } }
export const getMe = () => request<User>("/auth/me");
export const getStats = () => request<Stats>("/dashboard/stats");
export const listProjects = () => request<Project[]>("/projects");
export const getProject = (id: string) => request<Project>(`/projects/${id}`);
export const createProject = (data: Pick<Project, "name"|"mine_name"|"location"|"mineral_type"|"description">) => request<Project>("/projects", { method: "POST", body: JSON.stringify(data) });
export const updateProject = (id: string, data: Partial<Pick<Project, "name"|"mine_name"|"location"|"mineral_type"|"description">>) => request<Project>(`/projects/${id}`, { method: "PATCH", body: JSON.stringify(data) });
export const archiveProject = (id: string) => request<Project>(`/projects/${id}/archive`, { method: "POST" });
export const deleteProject = (id: string) => request<void>(`/projects/${id}`, { method: "DELETE" });

export type DocumentVersion = { id: string; version_number: number; original_filename: string; media_type: string; byte_size: number; sha256: string; processing_status: string; extraction_method: string | null; error_code: string | null; created_at: string | null };
export type ProjectDocument = { id: string; title: string; category: string; status: string; created_at: string | null; latest_version: DocumentVersion };
export const listDocuments = (projectId: string) => request<ProjectDocument[]>(`/projects/${projectId}/documents`);
export async function uploadDocument(projectId: string, file: File, title: string, category = "other", onProgress?: (percent: number) => void) {
  const form = new FormData(); form.append("file", file); form.append("title", title); form.append("category", category);
  return uploadWithProgress<{ document_id: string; version: DocumentVersion; job_id: string; job_status: string }>(`/projects/${projectId}/documents`, form, onProgress);
}
export async function uploadDocumentVersion(documentId: string, file: File, onProgress?: (percent: number) => void) {
  const form = new FormData(); form.append("file", file);
  return uploadWithProgress<{ document_id: string; version: DocumentVersion; job_id: string; job_status: string }>(`/documents/${documentId}/versions`, form, onProgress);
}
async function uploadWithProgress<T>(path: string, form: FormData, onProgress?: (percent: number) => void, mayRefresh = true): Promise<T> {
  const response = await new Promise<{ status: number; body: string }>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_URL}${path}`);
    xhr.withCredentials = true;
    if (accessToken) xhr.setRequestHeader("Authorization", `Bearer ${accessToken}`);
    xhr.upload.onprogress = (event) => { if (event.lengthComputable && onProgress) onProgress(Math.round(event.loaded / event.total * 100)); };
    xhr.onload = () => resolve({ status: xhr.status, body: xhr.responseText });
    xhr.onerror = () => reject(new Error("Cannot reach MineSage AI API. Check that the API is running."));
    xhr.send(form);
  });
  if (response.status === 401 && mayRefresh) {
    if (!refreshPromise) refreshPromise = refreshSession().finally(() => { refreshPromise = null; });
    if (await refreshPromise) return uploadWithProgress<T>(path, form, onProgress, false);
  }
  let body: Record<string, unknown> = {};
  try { body = JSON.parse(response.body); } catch { /* handled by generic status below */ }
  if (response.status < 200 || response.status >= 300) throw new Error(typeof body.detail === "string" ? body.detail : `Request failed (${response.status})`);
  return body as T;
}
export const getDocumentPages = (documentId: string, versionId: string) => request<{ version: DocumentVersion; pages: { page_number: number; extraction_method: string; text: string }[] }>(`/documents/${documentId}/versions/${versionId}/pages`);
export const getDocumentDetails = (documentId: string) => request<{ id: string; project_id: string; title: string; category: string; status: string; versions: DocumentVersion[] }>(`/documents/${documentId}`);
export const retryDocumentProcessing = (documentId: string, versionId: string) => request<{ document_id: string; version: DocumentVersion; job_id: string; job_status: string }>(`/documents/${documentId}/versions/${versionId}/retry`, { method: "POST" });
export async function getDocumentOriginal(documentId: string, versionId: string) { const response = await raw(`/documents/${documentId}/versions/${versionId}/original`); if (!response.ok) { const body = await response.json().catch(() => ({})); throw new Error(body.detail || `Request failed (${response.status})`); } return response.blob(); }
export const searchDocuments = (projectId: string, query: string) => request<{ query: string; provider: string; results: { document_id: string; document_title: string; version_id: string; version_number: number; chunk_id: string; text: string; page_start: number; page_end: number; section_path: string[]; score: number; source: { filename: string; sha256: string; extraction_method: string | null } }[] }>(`/projects/${projectId}/documents/search?q=${encodeURIComponent(query)}`);

export type AssistantCitation = { id: string; evidence_type: "document" | "regulatory" | "scrutiny"; document_id?: string | null; version_id?: string | null; document_name?: string | null; version_number?: number | null; page_start?: number | null; page_end?: number | null; section_path: string[]; excerpt: string; extraction_method?: string | null; sha256?: string | null; regulatory_source?: { publication?: string; issuing_authority?: string; url?: string; version?: string; publication_date?: string | null; effective_date?: string | null; clause?: string; verification_status?: string; approval_status?: string } | null };
export type AssistantMessage = { id: string; role: "user" | "assistant"; content: string; citations: AssistantCitation[]; created_at: string };
export type AssistantConversation = { id: string; project_id: string; title: string; created_at: string; updated_at: string; message_count: number };
const assistantPath = (projectId: string) => `/projects/${projectId}/assistant/conversations`;
export const listAssistantConversations = (projectId: string) => request<AssistantConversation[]>(assistantPath(projectId));
export const createAssistantConversation = (projectId: string, title = "New conversation") => request<AssistantConversation>(assistantPath(projectId), { method: "POST", body: JSON.stringify({ title }) });
export const getAssistantConversation = (projectId: string, conversationId: string) => request<AssistantConversation & { messages: AssistantMessage[] }>(`${assistantPath(projectId)}/${conversationId}`);
export const renameAssistantConversation = (projectId: string, conversationId: string, title: string) => request<AssistantConversation>(`${assistantPath(projectId)}/${conversationId}`, { method: "PATCH", body: JSON.stringify({ title }) });
export const deleteAssistantConversation = (projectId: string, conversationId: string) => request<void>(`${assistantPath(projectId)}/${conversationId}`, { method: "DELETE" });
export const sendAssistantMessage = (projectId: string, conversationId: string, content: string) => request<{ conversation_id: string; user_message: AssistantMessage; assistant_message: AssistantMessage; retrieval: { mode: string; document_evidence_count: number; regulatory_evidence_count: number }; preliminary: boolean }>(`${assistantPath(projectId)}/${conversationId}/messages`, { method: "POST", body: JSON.stringify({ content }) });
export const getDocumentPage = (documentId: string, versionId: string, pageNumber: number) => request<{ document_id: string; version_id: string; version_number: number; document_name: string; page_number: number; extraction_method: string; text: string }>(`/documents/${documentId}/versions/${versionId}/pages/${pageNumber}`);

export type ScrutinyCandidateResult = { id: string; document_id: string; version_id: string; name: string; compliance_status: string; eligible: boolean; score: number | null; rank: number | null; technical_assessment: { strengths?: string[]; weaknesses?: string[]; operational_risks?: string[]; summary?: string } | null; document_analysis: { summary?: string; missing_sections?: string[]; inconsistencies?: string[]; facts?: { name: string; value: string }[]; table_evidence?: { evidence_id: string; page_start: number; page_end: number; tables: unknown[] }[]; evidence?: { id: string; document_name: string; page_start: number; page_end: number; section: string[]; excerpt: string }[] }; technical_evidence: { id: string; document_name: string; page_start: number; page_end: number; section: string[]; excerpt: string }[]; findings: { id: string; agent: string; requirement_id: string | null; classification: string; severity: string; mandatory: boolean; title: string; explanation: string; proposal_evidence: { id: string; source: { page_start?: number; page_end?: number; section?: string[]; document_name?: string; excerpt?: string } | null }[]; regulatory_evidence: { id: string; source: { provision?: string; section?: string; source?: string; url?: string; verification_status?: string; text?: string } | null }[]; corrective_action: string | null }[] };
export type ScrutinyRunResult = { id: string; project_id: string; status: string; error_code: string | null; document_type: string; regulatory_state: string; summary: string | null; recommendation: { agent_execution?: Record<string, string>; candidate_id: string | null; candidate_name: string | null; reason: string; ranking: { candidate_id: string; name: string; score: number | null; eligible: boolean; rank: number | null }[]; regulatory_limitations: string[] } | null; created_at: string; completed_at: string | null; candidates: ScrutinyCandidateResult[] };
const scrutinyPath = (projectId: string) => `/projects/${projectId}/scrutiny`;
export const listScrutinyRuns = (projectId: string) => request<ScrutinyRunResult[]>(scrutinyPath(projectId));
export const startScrutiny = (projectId: string, versionIds: string[], documentType: "mining_plan" | "mine_closure_plan" | "combined") => request<ScrutinyRunResult>(scrutinyPath(projectId), { method: "POST", body: JSON.stringify({ version_ids: versionIds, document_type: documentType }) });
export const getScrutinyRun = (projectId: string, runId: string) => request<ScrutinyRunResult>(`${scrutinyPath(projectId)}/${runId}`);
