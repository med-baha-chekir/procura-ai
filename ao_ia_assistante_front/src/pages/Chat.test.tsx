import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import Chat from './Chat';

// --- Utilitaires de mock SSE ---------------------------------------------------
// jsdom n'a pas de vrai flux réseau : on construit un ReadableStream réel qui débite les trames
// SSE `data: {...}\n\n`, tel que chatService le lira via response.body.getReader().

function sseFrames(...events: object[]): string {
  return events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join('');
}

function sseResponse(body: string, ok = true, status = 200): Response {
  const encoder = new TextEncoder();
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      controller.enqueue(encoder.encode(body));
      controller.close();
    },
  });
  return { ok, status, body: stream } as unknown as Response;
}

function jsonResponse(data: unknown, ok = true, status = 200): Response {
  return {
    ok,
    status,
    body: {} as ReadableStream,
    json: () => Promise.resolve(data),
    text: () => Promise.resolve(JSON.stringify(data)),
  } as unknown as Response;
}

// File d'attente de réponses fetch (une par appel successif).
function queueFetch(...responses: Response[]) {
  const fetchMock = vi.fn();
  responses.forEach((r) => fetchMock.mockResolvedValueOnce(r));
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

function bodyOf(fetchMock: ReturnType<typeof vi.fn>, callIndex: number): Record<string, unknown> {
  return JSON.parse(fetchMock.mock.calls[callIndex][1].body as string);
}

async function typeAndSend(text: string) {
  const user = userEvent.setup();
  await user.type(screen.getByPlaceholderText(/posez une question/i), text);
  await user.click(screen.getByRole('button', { name: 'Envoyer' }));
  return user;
}

describe('Chat (conversationnel SSE)', () => {
  beforeEach(() => vi.resetAllMocks());
  afterEach(() => vi.unstubAllGlobals());

  it("affiche l'écran de bienvenue quand aucun message n'a été envoyé", () => {
    render(<Chat />);
    expect(screen.getByText('Bienvenue sur Procura AI')).toBeInTheDocument();
  });

  it("désactive le bouton d'envoi quand le champ est vide", () => {
    render(<Chat />);
    expect(screen.getByRole('button', { name: 'Envoyer' })).toBeDisabled();
  });

  it('streame la réponse puis affiche les sources', async () => {
    queueFetch(
      sseResponse(
        sseFrames(
          { type: 'conversation', conversation_id: 'conv-1' },
          { type: 'answer', content: 'Le ' },
          { type: 'answer', content: 'budget ' },
          { type: 'answer', content: 'est 120k€.' },
          {
            type: 'sources',
            sources: [
              {
                content: 'Budget prévisionnel : 120k€',
                score: 0.9,
                source: 'cctp.pdf',
                title: 'AO-2026-014',
                document_id: 'doc-1',
                tender_id: 't-1',
              },
            ],
          },
        ),
      ),
    );

    render(<Chat />);
    await typeAndSend('Quel est le budget ?');

    expect(screen.getByText('Quel est le budget ?')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText('Le budget est 120k€.')).toBeInTheDocument());

    // Source rendue via ResultCard (score 0.9 -> 90%).
    expect(screen.getByText('cctp.pdf')).toBeInTheDocument();
    expect(screen.getByText('90% pertinence')).toBeInTheDocument();
    expect(screen.getByText('AO-2026-014')).toBeInTheDocument();
  });

  it('réutilise le conversation_id renvoyé au message suivant', async () => {
    const fetchMock = queueFetch(
      sseResponse(sseFrames({ type: 'conversation', conversation_id: 'conv-42' }, { type: 'answer', content: 'ok' }, { type: 'sources', sources: [] })),
      sseResponse(sseFrames({ type: 'conversation', conversation_id: 'conv-42' }, { type: 'answer', content: 'suite' }, { type: 'sources', sources: [] })),
    );

    render(<Chat />);
    await typeAndSend('premier');
    await waitFor(() => expect(screen.getByText('ok')).toBeInTheDocument());

    await typeAndSend('second');
    await waitFor(() => expect(screen.getByText('suite')).toBeInTheDocument());

    // 1er appel : conversation_id null ; 2e appel : id renvoyé réutilisé.
    expect(bodyOf(fetchMock, 0).conversation_id).toBeNull();
    expect(bodyOf(fetchMock, 1).conversation_id).toBe('conv-42');
  });

  it('affiche les candidats structurés en boutons, et le clic renvoie le titre choisi', async () => {
    const fetchMock = queueFetch(
      sseResponse(
        sseFrames(
          { type: 'conversation', conversation_id: 'conv-9' },
          {
            type: 'clarification',
            content: 'De quel appel d\'offre parlez-vous ?',
            candidates: [
              { id: 't-1', title: 'Refonte SI Mairie' },
              { id: 't-2', title: 'Hébergement Cloud Région' },
            ],
          },
        ),
      ),
      sseResponse(sseFrames({ type: 'conversation', conversation_id: 'conv-9' }, { type: 'answer', content: 'Réponse' }, { type: 'sources', sources: [] })),
    );

    const user = await (async () => {
      render(<Chat />);
      return typeAndSend('budget ?');
    })();

    // Les boutons proviennent du champ structuré candidates (pas du parsing du texte).
    const candidate = await screen.findByRole('button', { name: 'Refonte SI Mairie' });
    expect(screen.getByRole('button', { name: 'Hébergement Cloud Région' })).toBeInTheDocument();

    await user.click(candidate);

    await waitFor(() => expect(screen.getByText('Réponse')).toBeInTheDocument());
    // Le clic envoie le titre de l'AO comme message suivant (résolu côté backend par le LLM).
    expect(bodyOf(fetchMock, 1).message).toBe('Refonte SI Mairie');
  });

  it('envoie exactement le titre du candidat au clic, sans phrase englobante', async () => {
    // Régression : le clic ne doit PAS envoyer un template du type "Pour l'appel d'offre 'X', ..."
    // mais uniquement le titre exact (seul format qui résout de façon fiable côté backend).
    const fetchMock = queueFetch(
      sseResponse(
        sseFrames(
          { type: 'conversation', conversation_id: 'c' },
          {
            type: 'clarification',
            content: 'Lequel ?',
            candidates: [{ id: 't-9', title: 'AO application mobile livraisons' }],
          },
        ),
      ),
      sseResponse(sseFrames({ type: 'conversation', conversation_id: 'c' }, { type: 'answer', content: 'ok' }, { type: 'sources', sources: [] })),
    );

    render(<Chat />);
    const user = await typeAndSend('budget ?');

    await user.click(await screen.findByRole('button', { name: 'AO application mobile livraisons' }));

    await waitFor(() => expect(screen.getByText('ok')).toBeInTheDocument());
    expect(bodyOf(fetchMock, 1).message).toBe('AO application mobile livraisons');
  });

  it('retombe sur le parsing des guillemets si candidates est vide (résilience)', async () => {
    queueFetch(
      sseResponse(
        sseFrames(
          { type: 'conversation', conversation_id: 'conv-fb' },
          {
            type: 'clarification',
            content: 'Parlez-vous de « Refonte SI Mairie » ou de « Hébergement Cloud Région » ?',
            candidates: [],
          },
        ),
      ),
    );

    render(<Chat />);
    await typeAndSend('budget ?');

    // Aucun candidat structuré -> les titres entre guillemets sont extraits en boutons.
    expect(await screen.findByRole('button', { name: 'Refonte SI Mairie' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Hébergement Cloud Région' })).toBeInTheDocument();
  });

  it("affiche un message d'erreur quand un événement error est émis en cours de flux", async () => {
    queueFetch(
      sseResponse(
        sseFrames(
          { type: 'conversation', conversation_id: 'conv-1' },
          { type: 'error', content: 'Ollama est indisponible.' },
        ),
      ),
    );

    render(<Chat />);
    await typeAndSend('une question');

    await waitFor(() => expect(screen.getByText('Ollama est indisponible.')).toBeInTheDocument());
  });

  it("affiche une erreur générique quand la requête échoue (503 Ollama down)", async () => {
    queueFetch(sseResponse('', false, 503));

    render(<Chat />);
    await typeAndSend('une question');

    await waitFor(() =>
      expect(screen.getByText(/service de chat est peut-être indisponible/i)).toBeInTheDocument(),
    );
  });

  it('affiche une erreur générique quand le réseau échoue (fetch rejeté)', async () => {
    const fetchMock = vi.fn().mockRejectedValue(new Error('Network error'));
    vi.stubGlobal('fetch', fetchMock);

    render(<Chat />);
    await typeAndSend('une question');

    await waitFor(() =>
      expect(screen.getByText(/service de chat est peut-être indisponible/i)).toBeInTheDocument(),
    );
  });

  it('transmet le tender_id fourni en prop (chat ouvert depuis un AO)', async () => {
    const fetchMock = queueFetch(
      sseResponse(sseFrames({ type: 'conversation', conversation_id: 'c' }, { type: 'answer', content: 'ok' }, { type: 'sources', sources: [] })),
    );

    render(<Chat tenderId="t-42" />);
    await typeAndSend('question sur cet AO');

    await waitFor(() => expect(screen.getByText('ok')).toBeInTheDocument());
    expect(bodyOf(fetchMock, 0).tender_id).toBe('t-42');
  });

  it('envoie la question avec Entrée (sans Shift)', async () => {
    const fetchMock = queueFetch(
      sseResponse(sseFrames({ type: 'conversation', conversation_id: 'c' }, { type: 'answer', content: 'ok' }, { type: 'sources', sources: [] })),
    );

    const user = userEvent.setup();
    render(<Chat />);
    await user.type(screen.getByPlaceholderText(/posez une question/i), 'au clavier{Enter}');

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    expect(fetchMock.mock.calls[0][0]).toBe('/api/chat');
  });
});

describe('Chat (mode Recherche rapide)', () => {
  beforeEach(() => vi.resetAllMocks());
  afterEach(() => vi.unstubAllGlobals());

  it("bascule sur l'onglet Recherche rapide et interroge /api/query", async () => {
    const fetchMock = queueFetch(
      jsonResponse({
        results: [
          {
            content: 'Extrait du CCTP.',
            score: 0.85,
            source: 'test_rag.pdf',
            title: 'AO-2026-014',
            document_id: 'doc-1',
            tender_id: 't-1',
          },
        ],
      }),
    );

    const user = userEvent.setup();
    render(<Chat />);

    await user.click(screen.getByRole('tab', { name: 'Recherche rapide' }));
    await user.type(screen.getByPlaceholderText(/rechercher dans les appels/i), 'budget');
    await user.click(screen.getByRole('button', { name: 'Rechercher' }));

    await waitFor(() =>
      expect(
        screen.getByText("Voici les appels d'offres les plus pertinents trouvés dans l'historique :"),
      ).toBeInTheDocument(),
    );
    expect(fetchMock.mock.calls[0][0]).toBe('/api/query');
    expect(screen.getByText('test_rag.pdf')).toBeInTheDocument();
    expect(screen.getByText('85% pertinence')).toBeInTheDocument();
  });
});
