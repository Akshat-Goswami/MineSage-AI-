"use client";

import { FormEvent, useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createAssistantConversation, deleteAssistantConversation, getAssistantConversation, getDocumentPage, listAssistantConversations, renameAssistantConversation, sendAssistantMessage, type AssistantCitation } from "@/lib/api";

export function AssistantPanel({ projectId }: { projectId: string }) {
  const qc = useQueryClient();
  const [selected, setSelected] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [openCitation, setOpenCitation] = useState<AssistantCitation | null>(null);
  const [rename, setRename] = useState(false);
  const listKey = ["assistant-conversations", projectId];
  const list = useQuery({ queryKey: listKey, queryFn: () => listAssistantConversations(projectId) });
  useEffect(() => { if (!selected && list.data?.length) setSelected(list.data[0].id); }, [list.data, selected]);
  const conversation = useQuery({ queryKey: ["assistant-conversation", projectId, selected], queryFn: () => getAssistantConversation(projectId, selected!), enabled: !!selected });
  const page = useQuery({ queryKey: ["assistant-cited-page", openCitation?.id], queryFn: () => getDocumentPage(openCitation!.document_id!, openCitation!.version_id!, openCitation!.page_start!), enabled: !!openCitation?.document_id && !!openCitation.version_id && !!openCitation.page_start });
  const create = useMutation({ mutationFn: () => createAssistantConversation(projectId), onSuccess: async (item) => { setSelected(item.id); await qc.invalidateQueries({ queryKey: listKey }); } });
  const send = useMutation({ mutationFn: (content: string) => sendAssistantMessage(projectId, selected!, content), onSuccess: async () => { setDraft(""); await qc.invalidateQueries({ queryKey: ["assistant-conversation", projectId, selected] }); await qc.invalidateQueries({ queryKey: listKey }); } });
  const renameMutation = useMutation({ mutationFn: (title: string) => renameAssistantConversation(projectId, selected!, title), onSuccess: async () => { setRename(false); await qc.invalidateQueries({ queryKey: listKey }); await qc.invalidateQueries({ queryKey: ["assistant-conversation", projectId, selected] }); } });
  const remove = useMutation({ mutationFn: () => deleteAssistantConversation(projectId, selected!), onSuccess: async () => { setSelected(null); await qc.invalidateQueries({ queryKey: listKey }); } });
  function submit(event: FormEvent) { event.preventDefault(); const value = draft.trim(); if (value && selected && !send.isPending) send.mutate(value); }

  return <section className="card mt-6 p-5 md:p-6" aria-labelledby="assistant-heading">
    <div className="flex flex-wrap items-start justify-between gap-3"><div><p className="text-sm font-semibold text-forest">PROJECT ASSISTANT</p><h2 id="assistant-heading" className="text-xl font-semibold mt-1">Ask MineSage AI</h2><p className="muted text-sm mt-1">Preliminary technical scrutiny grounded in this project’s processed documents. Human review remains essential.</p></div><button className="btn bg-forest text-white" onClick={() => create.mutate()} disabled={create.isPending}>New conversation</button></div>
    {(list.isError || create.isError) && <p role="alert" className="mt-3 text-sm text-red-700">{(list.error || create.error)?.message}</p>}
    <div className="grid gap-4 lg:grid-cols-[230px_minmax(0,1fr)] mt-5">
      <aside className="border rounded-lg p-2 max-h-56 overflow-y-auto" aria-label="Conversations">
        {list.isLoading ? <p className="p-2 text-sm muted">Loading conversations…</p> : !list.data?.length ? <p className="p-2 text-sm muted">No conversations yet.</p> : list.data.map((item) => <button key={item.id} onClick={() => setSelected(item.id)} className={`block w-full rounded p-2 text-left text-sm truncate ${selected === item.id ? "bg-moss font-medium" : "hover:bg-paper"}`}>{item.title}</button>)}
      </aside>
      <div className="min-w-0">
        {selected && conversation.data && <div className="flex justify-end gap-2 mb-2"><button className="text-xs underline" onClick={() => setRename(!rename)}>Rename</button><button className="text-xs underline text-red-700" onClick={() => { if (confirm("Delete this conversation and its messages?")) remove.mutate(); }}>Delete</button></div>}
        {rename && <form className="flex gap-2 mb-3" onSubmit={(e) => { e.preventDefault(); const form = new FormData(e.currentTarget); renameMutation.mutate(String(form.get("title") || "")); }}><input name="title" defaultValue={conversation.data?.title} maxLength={200} className="field flex-1" aria-label="Conversation title"/><button className="btn bg-white border">Save title</button></form>}
        <div className="rounded-lg bg-paper p-3 md:p-4 min-h-40 max-h-[520px] overflow-y-auto space-y-4" aria-live="polite">
          {conversation.isLoading && <p className="muted text-sm">Loading conversation…</p>}
          {conversation.isError && <p role="alert" className="text-sm text-red-700">{conversation.error.message}</p>}
          {conversation.data?.messages.map((message) => <article key={message.id} className={message.role === "user" ? "ml-5 md:ml-12" : "mr-3 md:mr-8"}><p className="text-xs font-semibold uppercase tracking-wide muted mb-1">{message.role === "user" ? "You" : "MineSage AI · Preliminary"}</p><p className="whitespace-pre-wrap text-sm leading-6">{message.content}</p>{message.role === "assistant" && message.citations.length > 0 && <div className="mt-3 space-y-2"><p className="text-xs font-semibold">Evidence and citations</p>{message.citations.map((citation) => <Citation key={citation.id} citation={citation} onOpen={() => setOpenCitation(citation)} />)}</div>}</article>)}
          {send.isPending && <p className="muted text-sm animate-pulse">Searching authorized project evidence and preparing an answer…</p>}
          {send.isError && <div role="alert" className="rounded border border-red-200 bg-white p-3 text-sm text-red-800"><p>{send.error.message}</p><p className="mt-1 text-xs">Your draft is still in the input. You can retry when the provider is available.</p></div>}
          {send.data?.retrieval.mode === "lexical" && <p className="text-xs text-amber-800">Using lexical search. Configure semantic embeddings and reprocess documents to enable vector retrieval.</p>}
          {!selected && <p className="muted text-sm">Start a conversation to ask about this project’s documents.</p>}
          {conversation.data?.messages.length === 0 && <p className="muted text-sm">Ask about production, reserves, mine design, closure, water balance, or other plan sections.</p>}
        </div>
        {page.data && openCitation && <div className="mt-3 rounded-lg border bg-white p-4"><div className="flex justify-between gap-3"><b className="text-sm">{page.data.document_name} · v{page.data.version_number} · Page {page.data.page_number}</b><button className="underline text-sm" onClick={() => setOpenCitation(null)}>Close</button></div><pre className="whitespace-pre-wrap text-sm mt-3 font-sans">{page.data.text || "No extracted text is available for this page."}</pre></div>}
        {page.isError && <p role="alert" className="mt-2 text-sm text-red-700">{page.error.message}</p>}
        {selected && <form onSubmit={submit} className="mt-3 flex flex-col sm:flex-row gap-2"><label htmlFor="assistant-message" className="sr-only">Ask MineSage AI</label><textarea id="assistant-message" className="field min-h-20 flex-1" maxLength={4000} value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Ask a question about this mining plan…"/><button className="btn bg-forest text-white sm:self-end" disabled={!draft.trim() || send.isPending}>Send</button></form>}
      </div>
    </div>
  </section>;
}

function Citation({ citation, onOpen }: { citation: AssistantCitation; onOpen: () => void }) {
  const regulatory = citation.evidence_type === "regulatory";
  const scrutiny = citation.evidence_type === "scrutiny";
  const canOpenPage = !regulatory && !citation.id.startsWith("scrutiny-run:") && !!citation.document_id && !!citation.version_id && !!citation.page_start;
  const pages = citation.page_start ? (citation.page_end && citation.page_end !== citation.page_start ? `pp. ${citation.page_start}–${citation.page_end}` : `p. ${citation.page_start}`) : "page unavailable";
  return <div className="rounded border bg-white p-3 text-sm"><p className="font-medium">{regulatory ? citation.regulatory_source?.publication : scrutiny ? citation.document_name ?? "Stored scrutiny result" : citation.document_name} {regulatory ? `· ${citation.regulatory_source?.clause}` : citation.version_number ? `· v${citation.version_number}` : ""} · {pages}</p>{citation.section_path.length > 0 && <p className="muted text-xs mt-1">{citation.section_path.join(" › ")}</p>}<blockquote className="mt-2 border-l-2 border-moss pl-3 text-sm">{citation.excerpt}</blockquote>{regulatory ? <p className="mt-2 text-xs text-amber-800">Source status: {citation.regulatory_source?.verification_status}. Administrator-reviewed content is not independently source-verified or legal advice. {citation.regulatory_source?.url && <a className="underline" href={citation.regulatory_source.url} target="_blank" rel="noreferrer">Source publication</a>}</p> : canOpenPage ? <button className="underline text-xs mt-2" onClick={onOpen}>Open extracted cited page</button> : scrutiny ? <p className="text-xs muted mt-2">Preliminary result from a completed project scrutiny run.</p> : null}</div>;
}
