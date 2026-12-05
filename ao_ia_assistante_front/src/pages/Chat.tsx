import { useState } from 'react';
import type { KeyboardEvent, ComponentProps } from 'react';
import { Send, Sparkles, FileText } from 'lucide-react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import type { ChatMessage } from '@/types/chat';
import { useChat } from '@/hooks/useChat';
import QuickSearch from '@/components/QuickSearch';
import ResultCard from '@/components/ResultCard';
import { mapChunkToResultCard } from '@/components/resultCardMapping';

type ChatMode = 'chat' | 'search';

interface ChatProps {
  // Fourni quand le chat est ouvert depuis un AO précis ("Discuter de cet AO").
  readonly tenderId?: string;
}

// Rendu Markdown compact des réponses (tableaux/titres/listes). Sans plugin typography, on style
// nous-mêmes les quelques éléments utiles pour rester lisible en clair.
const markdownComponents: ComponentProps<typeof ReactMarkdown>['components'] = {
  h1: (props) => <h1 className="text-base font-bold text-primary-dark mt-3 mb-1" {...props} />,
  h2: (props) => <h2 className="text-sm font-bold text-primary-dark mt-3 mb-1" {...props} />,
  h3: (props) => <h3 className="text-sm font-semibold text-primary-dark mt-2 mb-1" {...props} />,
  p: (props) => <p className="mb-2 last:mb-0" {...props} />,
  ul: (props) => <ul className="list-disc pl-5 mb-2 space-y-0.5" {...props} />,
  ol: (props) => <ol className="list-decimal pl-5 mb-2 space-y-0.5" {...props} />,
  a: (props) => <a className="text-primary-dark underline" target="_blank" rel="noreferrer" {...props} />,
  code: (props) => <code className="bg-gray-100 rounded px-1 py-0.5 text-[13px]" {...props} />,
  table: (props) => (
    <div className="overflow-x-auto my-2">
      <table className="text-xs border-collapse w-full" {...props} />
    </div>
  ),
  th: (props) => <th className="border border-gray-200 bg-gray-50 px-2 py-1 text-left font-semibold" {...props} />,
  td: (props) => <td className="border border-gray-200 px-2 py-1 align-top" {...props} />,
};

export default function Chat({ tenderId }: ChatProps) {
  const [mode, setMode] = useState<ChatMode>('chat');

  return (
    <div className="flex-1 flex flex-col h-screen bg-gray-50">
      <header className="h-16 flex items-center gap-6 px-6 border-b border-gray-200 bg-white flex-shrink-0">
        <h1 className="text-lg font-bold text-primary-dark">Procura AI</h1>
        <div className="flex gap-1" role="tablist" aria-label="Mode">
          <TabButton active={mode === 'chat'} onClick={() => setMode('chat')}>Chat</TabButton>
          <TabButton active={mode === 'search'} onClick={() => setMode('search')}>
            Recherche rapide
          </TabButton>
        </div>
      </header>

      {mode === 'chat' ? <Conversation tenderId={tenderId} /> : <QuickSearch />}
    </div>
  );
}

function TabButton({
  active,
  onClick,
  children,
}: {
  readonly active: boolean;
  readonly onClick: () => void;
  readonly children: React.ReactNode;
}) {
  return (
    <button
      role="tab"
      aria-selected={active}
      onClick={onClick}
      className={`px-3 py-1.5 rounded-md text-sm font-medium transition-colors ${
        active ? 'bg-primary-dark text-white' : 'text-gray-500 hover:bg-gray-100'
      }`}
    >
      {children}
    </button>
  );
}

// Mode conversationnel branché sur /api/chat (SSE). Toute la logique vit dans useChat.
function Conversation({ tenderId }: { readonly tenderId?: string }) {
  const { messages, isStreaming, send } = useChat(tenderId);
  const [input, setInput] = useState('');

  const submit = () => {
    if (!input.trim() || isStreaming) return;
    send(input);
    setInput('');
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      submit();
    }
  };

  return (
    <>
      <div className="flex-1 overflow-y-auto">
        {messages.length === 0 ? (
          <EmptyState scoped={Boolean(tenderId)} />
        ) : (
          <div className="max-w-3xl mx-auto w-full px-6 py-8 space-y-6">
            {tenderId && (
              <p className="text-xs text-gray-400 flex items-center gap-1.5">
                <FileText size={12} /> Discussion rattachée à l'appel d'offre sélectionné.
              </p>
            )}
            {messages.map((message) => (
              <MessageBubble
                key={message.id}
                message={message}
                onPickCandidate={send}
                disabled={isStreaming}
              />
            ))}
            {isStreaming && messages[messages.length - 1]?.role === 'user' && (
              <div className="flex gap-3">
                <AssistantAvatar pulse />
                <p className="text-sm text-gray-400 py-1.5">Réflexion en cours...</p>
              </div>
            )}
          </div>
        )}
      </div>

      <div className="p-4 border-t border-gray-200 bg-white flex-shrink-0">
        <div className="max-w-3xl mx-auto flex items-end gap-2 border border-gray-200 rounded-2xl px-4 py-2.5 shadow-sm hover:shadow-md focus-within:ring-2 focus-within:ring-primary-dark/15 focus-within:border-primary-dark/30 transition-all">
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Posez une question sur les appels d'offres..."
            rows={1}
            className="flex-1 resize-none border-none focus:ring-0 focus:outline-none text-sm py-1.5 max-h-32 placeholder:text-gray-400"
          />
          <button
            onClick={submit}
            disabled={!input.trim() || isStreaming}
            aria-label="Envoyer"
            className="w-9 h-9 flex items-center justify-center bg-primary-dark text-white rounded-full hover:opacity-90 disabled:opacity-30 disabled:cursor-not-allowed transition-all flex-shrink-0"
          >
            <Send size={16} />
          </button>
        </div>
      </div>
    </>
  );
}

function MessageBubble({
  message,
  onPickCandidate,
  disabled,
}: {
  readonly message: ChatMessage;
  readonly onPickCandidate: (text: string) => void;
  readonly disabled: boolean;
}) {
  if (message.role === 'user') {
    return (
      <div className="flex justify-end">
        <div className="bg-primary-dark text-white px-4 py-3 rounded-2xl rounded-tr-sm max-w-[80%]">
          <p className="text-sm whitespace-pre-wrap">{message.content}</p>
        </div>
      </div>
    );
  }

  return (
    <div className="flex gap-3">
      <AssistantAvatar />
      <div className="flex-1 space-y-3 min-w-0">
        {/* Pendant le streaming : texte brut. Une fois figé : rendu Markdown (tableaux, titres). */}
        {message.streaming ? (
          <p className="text-sm text-gray-700 whitespace-pre-wrap">
            {message.content}
            <span className="inline-block w-1.5 h-4 ml-0.5 align-middle bg-primary-dark/60 animate-pulse" />
          </p>
        ) : (
          <div
            className={`text-sm leading-relaxed ${message.isError ? 'text-danger' : 'text-gray-700'}`}
          >
            <ReactMarkdown remarkPlugins={[remarkGfm]} components={markdownComponents}>
              {message.content}
            </ReactMarkdown>
          </div>
        )}

        {message.candidates && message.candidates.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {message.candidates.map((candidate) => (
              <button
                key={candidate.id}
                onClick={() => onPickCandidate(candidate.title)}
                disabled={disabled}
                className="text-xs font-medium border border-primary-dark/30 text-primary-dark rounded-full px-3 py-1.5 hover:bg-primary-dark/5 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
              >
                {candidate.title}
              </button>
            ))}
          </div>
        )}

        {message.sources && message.sources.length > 0 && (
          <div className="space-y-2">
            {message.sources.map((chunk, idx) => (
              <ResultCard
                key={`${message.id}-src-${idx}`}
                result={mapChunkToResultCard(chunk)}
                fullContent={chunk.content}
              />
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

function AssistantAvatar({ pulse = false }: { readonly pulse?: boolean }) {
  return (
    <div className="w-8 h-8 rounded-lg bg-primary-dark/10 flex items-center justify-center flex-shrink-0">
      <Sparkles size={16} className={`text-primary-dark ${pulse ? 'animate-pulse' : ''}`} />
    </div>
  );
}

function EmptyState({ scoped }: { readonly scoped: boolean }) {
  return (
    <div className="h-full flex flex-col items-center justify-center px-6 text-center">
      <div className="w-12 h-12 rounded-xl bg-primary-dark/10 flex items-center justify-center mb-4">
        <Sparkles size={22} className="text-primary-dark" />
      </div>
      <h2 className="text-xl font-bold text-primary-dark mb-2">Bienvenue sur Procura AI</h2>
      <p className="text-sm text-gray-500 mb-6 max-w-md">
        {scoped
          ? "Posez vos questions sur cet appel d'offre : je réponds à partir de ses documents."
          : "Comment puis-je vous aider dans vos recherches d'appels d'offres aujourd'hui ?"}
      </p>
    </div>
  );
}
