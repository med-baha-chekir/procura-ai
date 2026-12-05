import { useCallback, useEffect, useRef, useState } from 'react';
import type { ChatMessage, RetrievedChunk, TenderRef } from '@/types/chat';
import { streamChat } from '@/services/chatService';

const GENERIC_ERROR =
  "Désolé, une erreur est survenue. Le service de chat est peut-être indisponible. Veuillez réessayer.";

// Fallback de résilience : si le backend ne fournit pas de candidats structurés (ancienne version),
// on retombe sur l'extraction des titres cités entre guillemets « … » dans le texte. Peu fiable
// (le LLM ne respecte pas toujours ce format), d'où le champ structuré `candidates` désormais
// privilégié. Chaque titre extrait devient un TenderRef dont l'id est le titre lui-même (faute
// d'identifiant réel), suffisant comme clé de bouton et pour l'envoi (qui se fait par titre).
function extractCandidatesFromText(text: string): TenderRef[] | undefined {
  const matches = [...text.matchAll(/«\s*(.+?)\s*»/g)].map((m) => m[1].trim());
  const unique = [...new Set(matches)].filter(Boolean);
  return unique.length > 0 ? unique.map((title) => ({ id: title, title })) : undefined;
}

export interface UseChat {
  readonly messages: ChatMessage[];
  readonly isStreaming: boolean;
  readonly conversationId: string | null;
  readonly send: (text: string) => void;
}

/**
 * Isole toute la logique du chat conversationnel : état des messages, id de conversation,
 * accumulation incrémentale du texte de réponse, clarification -> boutons de candidats, sources,
 * gestion d'erreur (événement "error" ou échec réseau/503), et annulation via AbortController au
 * démontage. `tenderId` (optionnel) rattache la conversation à un AO dès le premier message.
 */
export function useChat(tenderId?: string): UseChat {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [conversationId, setConversationId] = useState<string | null>(null);

  // Refs pour lire les valeurs courantes sans re-créer `send` à chaque token/rendu.
  const conversationIdRef = useRef<string | null>(null);
  const controllerRef = useRef<AbortController | null>(null);

  // Annule un éventuel flux en cours au démontage (Chat reste monté via `hidden` : on évite la
  // fuite de reader et les writes d'état sur un composant démonté).
  useEffect(() => () => controllerRef.current?.abort(), []);

  const send = useCallback(
    async (text: string) => {
      const trimmed = text.trim();
      if (!trimmed || isStreaming) return;

      const controller = new AbortController();
      controllerRef.current = controller;

      const userMessage: ChatMessage = {
        id: crypto.randomUUID(),
        role: 'user',
        content: trimmed,
      };
      const assistantId = crypto.randomUUID();

      setMessages((prev) => [...prev, userMessage]);
      setIsStreaming(true);

      // Accumulé hors de l'état React : on remplace le contenu à chaque token (rendu texte brut).
      let answer = '';

      const upsertAssistant = (patch: Partial<ChatMessage>) =>
        setMessages((prev) => {
          const index = prev.findIndex((m) => m.id === assistantId);
          if (index === -1) {
            return [...prev, { id: assistantId, role: 'assistant', content: '', ...patch }];
          }
          const next = prev.slice();
          next[index] = { ...next[index], ...patch };
          return next;
        });

      try {
        await streamChat(
          trimmed,
          conversationIdRef.current,
          tenderId ?? null,
          (event) => {
            switch (event.type) {
              case 'conversation':
                conversationIdRef.current = event.conversation_id;
                setConversationId(event.conversation_id);
                break;
              case 'clarification':
                upsertAssistant({
                  content: event.content,
                  // Candidats structurés du backend en priorité ; parsing du texte en fallback.
                  candidates:
                    event.candidates && event.candidates.length > 0
                      ? event.candidates
                      : extractCandidatesFromText(event.content),
                  streaming: false,
                });
                break;
              case 'answer':
                answer += event.content;
                upsertAssistant({ content: answer, streaming: true });
                break;
              case 'sources':
                upsertAssistant({ sources: event.sources as RetrievedChunk[] });
                break;
              case 'error':
                upsertAssistant({ content: event.content, streaming: false, isError: true });
                break;
            }
          },
          controller.signal,
        );

        // Flux terminé proprement : on fige le dernier message (Markdown appliqué au rendu).
        upsertAssistant({ streaming: false });
      } catch (err) {
        // Annulation volontaire (démontage/changement de contexte) : silencieux.
        if (controller.signal.aborted) return;
        console.error('[Procura AI] Échec du chat :', err);
        upsertAssistant({ content: GENERIC_ERROR, streaming: false, isError: true });
      } finally {
        if (controllerRef.current === controller) controllerRef.current = null;
        setIsStreaming(false);
      }
    },
    [isStreaming, tenderId],
  );

  return { messages, isStreaming, conversationId, send };
}
