"use client";

import * as React from "react";
import Link from "next/link";
import { MessagesSquare, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import { useAction, useAsync } from "@/lib/hooks";
import { formatDate, truncate } from "@/lib/utils";
import { PageHeader } from "@/components/PageHeader";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, Note } from "@/components/ui/states";
import { ConfirmButton } from "@/components/ui/modal";
import type { AskResponse, ConversationDetail } from "@/lib/types";

interface Turn {
  question: string;
  answer: AskResponse;
}

/** Rebuild displayable turns (with citations) from a stored conversation. */
function buildHistoryTurns(detail: ConversationDetail, conversationId: number): Turn[] {
  const turns: Turn[] = [];
  for (let i = 0; i < detail.messages.length; i++) {
    const m = detail.messages[i];
    if (m.role !== "user") continue;
    const reply = detail.messages
      .slice(i + 1)
      .find((r) => r.role === "assistant");
    turns.push({
      question: m.content,
      answer: {
        conversation_id: conversationId,
        message_id: reply?.id ?? m.id,
        answer: reply?.content ?? "(no answer stored)",
        mode: "history",
        llm_used: false,
        citations: reply?.citations ?? [],
        evidence_sufficient: true,
        relevance_check: {
          sufficient: true,
          coverage: 0,
          dense: 0,
          hits: [],
          needed: 0,
          threshold: 0,
          basis: "history",
        },
        notes: ["Loaded from conversation history."],
        evidence: [],
      },
    });
  }
  return turns;
}

const EXAMPLES = [
  "What datasets are used to evaluate dense retrieval?",
  "How does retrieval-augmented generation combine a retriever and a generator?",
  "What limitations do these papers report about BM25?",
  "Which methods appear across most papers in my library?",
];

export default function AssistantPage() {
  const [question, setQuestion] = React.useState("");
  const [conversationId, setConversationId] = React.useState<number | null>(null);
  const [turns, setTurns] = React.useState<Turn[]>([]);
  const answerRef = React.useRef<HTMLDivElement | null>(null);

  const conversations = useAsync((signal) => api.conversations(), []);

  const ask = useAction(async (): Promise<AskResponse> => {
    const q = question.trim();
    if (!q) throw new Error("Ask a question first.");
    return api.ask({ question: q, conversation_id: conversationId, mode: "auto", top_k: 6 });
  });

  const openConversation = useAction(async (id: number) => {
    const c = await api.conversation(id);
    return c;
  });

  const deleteConversation = useAction(async (id: number) => {
    await api.deleteConversation(id);
  });

  const submit = async () => {
    const q = question.trim();
    const response = await ask.run();
    if (response) {
      setTurns((t) => [...t, { question: q, answer: response }]);
      setConversationId(response.conversation_id);
      setQuestion("");
      conversations.reload();
      setTimeout(() => answerRef.current?.scrollIntoView({ behavior: "smooth", block: "end" }), 60);
    }
  };

  return (
    <>
      <PageHeader
        eyebrow="Grounded"
        title="Research Assistant"
        subtitle="Ask questions about your library. Every answer is built from retrieved passages with numbered citations; if the evidence isn’t there, the assistant says so instead of guessing."
      />

      <div className="grid gap-5 lg:grid-cols-3">
        <div className="lg:col-span-2">
          {/* Composer */}
          <div className="surface mb-4 p-4">
            <div className="flex gap-2">
              <textarea
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    void submit();
                  }
                }}
                placeholder="Ask anything about the papers in your library…"
                className="min-h-[64px] flex-1 resize-y rounded-md border border-paper-300 bg-paper-50 px-3 py-2 text-sm text-ink-900 placeholder:text-ink-500 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-manuscript-400"
                rows={2}
              />
              <Button onClick={submit} disabled={ask.pending} className="h-fit">
                {ask.pending ? "Thinking…" : "Ask"}
              </Button>
            </div>
            {ask.error ? <p className="mt-2 text-sm text-rust-600">{ask.error}</p> : null}
            {turns.length === 0 ? (
              <div className="mt-3 flex flex-wrap gap-1.5">
                {EXAMPLES.map((ex) => (
                  <button
                    key={ex}
                    onClick={() => setQuestion(ex)}
                    className="rounded-full border border-ink-600 px-2.5 py-1 text-2xs text-paper-300 transition-colors hover:border-manuscript-400 hover:text-paper-100"
                  >
                    {ex}
                  </button>
                ))}
              </div>
            ) : null}
          </div>

          {/* Conversation */}
          <div className="space-y-4">
            {turns.map((turn, i) => (
              <AnswerCard key={i} turn={turn} />
            ))}
            {ask.pending ? (
              <div className="surface animate-pulse p-4">
                <p className="text-sm text-ink-500">Retrieving passages and checking they actually answer the question…</p>
              </div>
            ) : null}
            {turns.length === 0 && !ask.pending ? (
              <EmptyState
                title="Nothing asked yet"
                description="The assistant only answers from what your library actually says. Try one of the example questions above."
                icon={<MessagesSquare className="h-6 w-6" />}
              />
            ) : null}
            <div ref={answerRef} />
          </div>
        </div>

        {/* Conversation sidebar */}
        <div>
          <Card>
            <CardHeader>
              <CardTitle>Past conversations</CardTitle>
              <CardDescription>Stored with their citations so you can revisit the evidence</CardDescription>
            </CardHeader>
            <CardContent>
              {conversations.loading ? (
                <p className="text-sm text-ink-500">Loading…</p>
              ) : conversations.data && conversations.data.conversations.length > 0 ? (
                <ul className="divide-y divide-paper-200">
                  {conversations.data.conversations.map((c) => (
                    <li key={c.id} className="flex items-center gap-2 py-2">
                      <button
                        className="min-w-0 flex-1 text-left"
                        onClick={async () => {
                          const detail = await openConversation.run(c.id);
                          if (detail) {
                            setTurns(buildHistoryTurns(detail, c.id));
                            setConversationId(c.id);
                          }
                        }}
                      >
                        <span className="line-clamp-1 text-sm text-ink-800 hover:text-manuscript-600">{c.title}</span>
                        <span className="text-2xs text-ink-500">
                          {formatDate(c.created_at)} · {c.message_count} messages
                        </span>
                      </button>
                      <ConfirmButton
                        message="Sure?"
                        onConfirm={async () => {
                          await deleteConversation.run(c.id);
                          conversations.reload();
                        }}
                        variant="ghost"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </ConfirmButton>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm italic text-ink-500">No conversations yet.</p>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </>
  );
}

function AnswerCard({ turn }: { turn: Turn }) {
  const a = turn.answer;
  return (
    <Card>
      <CardContent className="space-y-3 py-4">
        <p className="text-sm font-medium text-ink-900">{turn.question}</p>

        <div className="prose-daftar max-w-none text-sm leading-relaxed text-ink-800">
          {a.answer.split("\n").map((line, i) => {
            if (line.trim() === "") return <div key={i} className="h-1.5" />;
            if (line.startsWith("- ")) return <p key={i} className="ml-3">• {line.slice(2)}</p>;
            return <p key={i}>{line}</p>;
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2 border-t border-paper-200 pt-2.5">
          <Badge tone={a.evidence_sufficient ? "sage" : "rust"}>
            {a.evidence_sufficient ? "evidence found" : "insufficient evidence"}
          </Badge>
          <Badge tone="ink">{a.mode}</Badge>
          {a.relevance_check ? (
            <span className="font-mono text-2xs text-ink-500">
              coverage {(a.relevance_check.coverage * 100).toFixed(0)}% · dense {a.relevance_check.dense.toFixed(2)} ·
              gate {a.relevance_check.basis}
            </span>
          ) : null}
        </div>

        {a.citations.filter((c) => c.used).length > 0 ? (
          <ol className="space-y-1.5 text-xs text-ink-500">
            {a.citations
              .filter((c) => c.used)
              .map((c) => (
                <li key={c.index}>
                  [{c.index}]{" "}
                  <Link href={`/explorer?id=${c.paper_id}`} className="underline underline-offset-2 hover:text-manuscript-600">
                    {c.paper_title ?? c.title}
                  </Link>
                  {c.section_title ? ` — ${c.section_title}` : ""}
                  {c.page !== null ? `, p.${c.page}` : ""}
                </li>
              ))}
          </ol>
        ) : null}

        {a.citations.filter((c) => !c.used).length > 0 ? (
          <details>
            <summary className="cursor-pointer text-2xs font-medium text-ink-500">
              Retrieved but not used ({a.citations.filter((c) => !c.used).length})
            </summary>
            <ul className="mt-1.5 space-y-1 text-2xs text-ink-500">
              {a.citations
                .filter((c) => !c.used)
                .map((c) => (
                  <li key={c.index}>[{c.index}] {truncate(c.paper_title ?? c.title, 70)}</li>
                ))}
            </ul>
          </details>
        ) : null}

        {a.notes.length > 0 ? (
          <Note tone="neutral">
            {a.notes.join(" · ")}
          </Note>
        ) : null}
      </CardContent>
    </Card>
  );
}
