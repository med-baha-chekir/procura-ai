import type { RetrievedChunk } from '@/types/chat';

// Props d'affichage d'une carte de résultat/source (déjà mise en forme).
export interface ResultCardData {
  client: string;
  title: string | null;
  excerpt: string;
  score: number;
  documentId: string | null;
  tenderId: string | null;
}

// Nettoie le markdown brut renvoyé par le RAG pour un aperçu lisible en une ligne.
export function cleanExcerpt(raw: string, maxLength = 160): string {
  const withoutTablePipes = raw
    .replace(/\|/g, ' ')
    .replace(/^#+\s*/gm, '')
    .replace(/\n+/g, ' ')
    .replace(/\s{2,}/g, ' ')
    .trim();

  if (withoutTablePipes.length <= maxLength) return withoutTablePipes;
  return withoutTablePipes.slice(0, maxLength).trimEnd() + '…';
}

// Mappe un extrait RAG (identique pour /api/query et l'événement "sources" de /api/chat) vers les
// props d'affichage d'une carte.
export function mapChunkToResultCard(chunk: RetrievedChunk): ResultCardData {
  return {
    client: chunk.source ?? 'Source inconnue',
    title: chunk.title,
    excerpt: cleanExcerpt(chunk.content),
    score: Math.round((chunk.score ?? 0) * 100),
    documentId: chunk.document_id,
    tenderId: chunk.tender_id,
  };
}
