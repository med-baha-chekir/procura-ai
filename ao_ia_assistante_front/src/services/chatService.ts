import type { ChatEvent } from '@/types/chat';
import { authFetch } from '@/services/authService';

const API_URL = '/api';

/**
 * Ouvre un tour de chat en streaming SSE sur POST /api/chat.
 *
 * Lit la réponse via `response.body.getReader()` + `TextDecoder`, bufferise le flux et le
 * découpe sur les séparateurs d'événements SSE (`\n\n`). Chaque trame `data: {json}` est parsée
 * puis transmise à `onEvent`. Un `AbortSignal` optionnel permet une annulation propre (évite la
 * fuite de reader : Chat reste monté en permanence via `hidden`).
 *
 * Rejette si la requête n'aboutit pas (statut non-2xx, ex. 503 Ollama indisponible) ou si le
 * réseau échoue. Une annulation via le signal fait rejeter avec une AbortError (à filtrer côté
 * appelant).
 */
export async function streamChat(
  message: string,
  conversationId: string | null,
  tenderId: string | null,
  onEvent: (event: ChatEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const res = await authFetch(`${API_URL}/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      message,
      conversation_id: conversationId,
      tender_id: tenderId,
    }),
    signal,
  });

  if (!res.ok || !res.body) {
    const detail = await res.text().catch(() => '');
    throw new Error(`Erreur API: ${res.status} - ${detail}`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });

      // Les événements SSE sont séparés par une ligne vide (double saut de ligne).
      let separatorIndex = buffer.indexOf('\n\n');
      while (separatorIndex !== -1) {
        const rawEvent = buffer.slice(0, separatorIndex);
        buffer = buffer.slice(separatorIndex + 2);
        emit(rawEvent, onEvent);
        separatorIndex = buffer.indexOf('\n\n');
      }
    }

    // Flush : dernière trame éventuelle si le flux se termine sans `\n\n` final.
    emit(buffer, onEvent);
  } finally {
    reader.releaseLock();
  }
}

// Parse une trame SSE brute (une ou plusieurs lignes `data:`) et émet l'événement si valide.
function emit(rawEvent: string, onEvent: (event: ChatEvent) => void): void {
  const dataLines = rawEvent
    .split('\n')
    .filter((line) => line.startsWith('data:'))
    .map((line) => line.slice(5).trim());

  if (dataLines.length === 0) return;

  try {
    onEvent(JSON.parse(dataLines.join('\n')) as ChatEvent);
  } catch {
    // Trame incomplète ou non-JSON : on l'ignore silencieusement plutôt que d'interrompre le flux.
  }
}
