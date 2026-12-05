import { useState } from 'react';
import type { KeyboardEvent } from 'react';
import { Send, Sparkles } from 'lucide-react';
import type { RetrievedChunk } from '@/types/chat';
import ResultCard from '@/components/ResultCard';
import { mapChunkToResultCard } from '@/components/resultCardMapping';
import type { ResultCardData } from '@/components/resultCardMapping';
import { authFetch } from '@/services/authService';

const BACKEND_URL = '/api';

interface SearchMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  results?: ResultCardData[];
}

/**
 * Mode "recherche rapide" : recherche RAG one-shot via POST /api/query (comportement historique,
 * conservé en parallèle du chat conversationnel). Chaque message est une requête indépendante,
 * la réponse est un bloc de cartes de résultats.
 */
export default function QuickSearch() {
  const [messages, setMessages] = useState<SearchMessage[]>([]);
  const [input, setInput] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  // Contenu brut complet par message (pour l'affichage "extrait complet" des cartes).
  const [fullContents, setFullContents] = useState<Record<string, string[]>>({});

  const handleSend = async () => {
    if (!input.trim() || isLoading) return;

    const userMessage: SearchMessage = {
      id: crypto.randomUUID(),
      role: 'user',
      content: input,
    };

    setMessages((prev) => [...prev, userMessage]);
    setInput('');
    setIsLoading(true);

    try {
      const res = await authFetch(`${BACKEND_URL}/query`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query: userMessage.content }),
      });

      if (!res.ok) {
        const errorBody = await res.text().catch(() => '');
        throw new Error(`Erreur API: ${res.status} - ${errorBody}`);
      }

      const data: { results: RetrievedChunk[] } = await res.json();
      const assistantId = crypto.randomUUID();

      const assistantMessage: SearchMessage = {
        id: assistantId,
        role: 'assistant',
        content:
          data.results.length > 0
            ? "Voici les appels d'offres les plus pertinents trouvés dans l'historique :"
            : "Aucun appel d'offre pertinent n'a été trouvé pour cette recherche.",
        results: data.results.map(mapChunkToResultCard),
      };

      setFullContents((prev) => ({
        ...prev,
        [assistantId]: data.results.map((r) => r.content),
      }));
      setMessages((prev) => [...prev, assistantMessage]);
    } catch (err) {
      console.error('[Procura AI] Échec de la recherche :', err);

      const errorMessage: SearchMessage = {
        id: crypto.randomUUID(),
        role: 'assistant',
        content: 'Désolé, une erreur est survenue lors de la recherche. Veuillez réessayer.',
      };
      setMessages((prev) => [...prev, errorMessage]);
    } finally {
      setIsLoading(false);
    }
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  return (
    <>
      <div className="flex-1 overflow-y-auto">
        {messages.length === 0 ? (
          <div className="h-full flex flex-col items-center justify-center px-6 text-center">
            <div className="w-12 h-12 rounded-xl bg-primary-dark/10 flex items-center justify-center mb-4">
              <Sparkles size={22} className="text-primary-dark" />
            </div>
            <h2 className="text-xl font-bold text-primary-dark mb-2">Recherche rapide</h2>
            <p className="text-sm text-gray-500 mb-6 max-w-md">
              Recherchez directement dans les extraits des appels d'offres.
            </p>
          </div>
        ) : (
          <div className="max-w-3xl mx-auto w-full px-6 py-8 space-y-6">
            {messages.map((message) =>
              message.role === 'user' ? (
                <div key={message.id} className="flex justify-end">
                  <div className="bg-primary-dark text-white px-4 py-3 rounded-2xl rounded-tr-sm max-w-[80%]">
                    <p className="text-sm">{message.content}</p>
                  </div>
                </div>
              ) : (
                <div key={message.id} className="flex gap-3">
                  <div className="w-8 h-8 rounded-lg bg-primary-dark/10 flex items-center justify-center flex-shrink-0">
                    <Sparkles size={16} className="text-primary-dark" />
                  </div>
                  <div className="flex-1 space-y-3 min-w-0">
                    <p className="text-sm text-gray-700">{message.content}</p>
                    {message.results && message.results.length > 0 && (
                      <div className="space-y-2">
                        {message.results.map((result, idx) => (
                          <ResultCard
                            key={`${message.id}-${idx}`}
                            result={result}
                            fullContent={fullContents[message.id]?.[idx] ?? result.excerpt}
                          />
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              ),
            )}
            {isLoading && (
              <div className="flex gap-3">
                <div className="w-8 h-8 rounded-lg bg-primary-dark/10 flex items-center justify-center flex-shrink-0">
                  <Sparkles size={16} className="text-primary-dark animate-pulse" />
                </div>
                <p className="text-sm text-gray-400 py-1.5">Recherche en cours...</p>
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
            placeholder="Rechercher dans les appels d'offres..."
            rows={1}
            className="flex-1 resize-none border-none focus:ring-0 focus:outline-none text-sm py-1.5 max-h-32 placeholder:text-gray-400"
          />
          <button
            onClick={handleSend}
            disabled={!input.trim() || isLoading}
            aria-label="Rechercher"
            className="w-9 h-9 flex items-center justify-center bg-primary-dark text-white rounded-full hover:opacity-90 disabled:opacity-30 disabled:cursor-not-allowed transition-all flex-shrink-0"
          >
            <Send size={16} />
          </button>
        </div>
      </div>
    </>
  );
}
