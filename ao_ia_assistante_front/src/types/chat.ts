// Types du chat conversationnel branché sur POST /api/chat (streaming SSE).

// Corps de la requête envoyée à /api/chat.
export interface ChatRequest {
  message: string;
  // Absent/null => nouvelle conversation (l'id généré revient dans l'événement "conversation").
  conversation_id?: string | null;
  // Fourni quand le chat est ouvert depuis un AO précis : rattache la conversation à cet AO
  // dès le premier message (le backend n'en tient compte qu'à la création de la conversation).
  tender_id?: string | null;
}

// Identité minimale d'un appel d'offre (id + titre), telle que renvoyée par le backend dans les
// candidats de clarification (TenderRef.model_dump()).
export interface TenderRef {
  id: string;
  title: string;
}

// Extrait renvoyé par le RAG. Forme identique pour /api/query et l'événement "sources" de
// /api/chat (chunk.model_dump() de RetrievedChunk côté backend).
export interface RetrievedChunk {
  content: string;
  score: number | null;
  source: string | null;
  title: string | null;
  document_id: string | null;
  tender_id: string | null;
}

// --- Événements SSE émis par /api/chat (clé "type" discriminante) ---

export interface ConversationEvent {
  readonly type: 'conversation';
  readonly conversation_id: string;
}

export interface ClarificationEvent {
  readonly type: 'clarification';
  readonly content: string;
  // AO candidats structurés (id + titre) pour des boutons cliquables fiables, en remplacement du
  // parsing des guillemets dans `content`. Peut être vide si le backend ne les fournit pas.
  readonly candidates: TenderRef[];
}

export interface AnswerEvent {
  readonly type: 'answer';
  readonly content: string;
}

export interface SourcesEvent {
  readonly type: 'sources';
  readonly sources: RetrievedChunk[];
}

export interface ChatErrorEvent {
  readonly type: 'error';
  readonly content: string;
}

export type ChatEvent =
  | ConversationEvent
  | ClarificationEvent
  | AnswerEvent
  | SourcesEvent
  | ChatErrorEvent;

// --- Modèle de message affiché dans l'UI de chat ---

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  // Message de clarification : AO candidats (id + titre), rendus en boutons cliquables.
  candidates?: TenderRef[];
  // Extraits sources associés à une réponse (événement "sources").
  sources?: RetrievedChunk[];
  // Message d'erreur (rendu distinct, ne provient pas d'une génération réussie).
  isError?: boolean;
  // Contenu encore en cours de streaming => rendu en texte brut (Markdown appliqué à la fin).
  streaming?: boolean;
}
