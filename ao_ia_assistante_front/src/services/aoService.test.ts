import { describe, it, expect, vi, afterEach } from 'vitest';
import {
  formatFileType,
  mapTenderToAO,
  mapBackendFile,
  fetchAOs,
  createAO,
  updateAO,
  deleteAO,
  uploadFile,
  deleteFileApi,
  getFileDownloadUrl,
} from './aoService';
import type { AO, BackendTender, BackendTenderFile } from '@/types/ao';

function mockFetchResponse(ok: boolean, jsonImpl: () => Promise<unknown>): Response {
  return { ok, json: jsonImpl } as unknown as Response;
}

function mockFetchOnce(response: Response) {
  const mockFetch = vi.fn().mockResolvedValue(response);
  vi.stubGlobal('fetch', mockFetch);
  return mockFetch;
}

describe('formatFileType', () => {
  it('traduit les types MIME connus en libellés courts', () => {
    expect(formatFileType('application/pdf', 'a.pdf')).toBe('PDF');
    expect(formatFileType('application/msword', 'a.doc')).toBe('Word (DOC)');
    expect(
      formatFileType('application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'a.docx'),
    ).toBe('Word (DOCX)');
  });

  it("retombe sur l'extension du fichier pour un type inconnu", () => {
    expect(formatFileType('application/x-inconnu', 'plan.dwg')).toBe('DWG');
  });

  it('retombe sur le type MIME brut sans extension', () => {
    expect(formatFileType('application/x-inconnu', 'sans-extension')).toBe('application/x-inconnu');
  });
});

describe('mapBackendFile', () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it('convertit un fichier backend en fichier frontend avec une taille lisible en KB', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-07-09'));

    const backendFile: BackendTenderFile = {
      id: 'f1',
      filename: 'cahier-des-charges.pdf',
      content_type: 'application/pdf',
      size_bytes: 2048,
      status: 'indexed',
    };

    const result = mapBackendFile(backendFile);

    expect(result).toEqual({
      id: 'f1',
      nom: 'cahier-des-charges.pdf',
      type: 'application/pdf',
      taille: '2.0 KB',
      dateAjout: new Date().toLocaleDateString('fr-FR'),
      status: 'indexed',
    });
  });

  it('affiche la taille en octets pour les fichiers de moins de 1 Ko', () => {
    const backendFile: BackendTenderFile = {
      id: 'f2',
      filename: 'notes.txt',
      content_type: 'text/plain',
      size_bytes: 512,
      status: 'indexed',
    };

    expect(mapBackendFile(backendFile).taille).toBe('512 B');
  });

  it('affiche la taille en MB pour les fichiers volumineux', () => {
    const backendFile: BackendTenderFile = {
      id: 'f3',
      filename: 'plan.zip',
      content_type: 'application/zip',
      size_bytes: 5 * 1024 * 1024,
      status: 'indexed',
    };

    expect(mapBackendFile(backendFile).taille).toBe('5.0 MB');
  });

  it("conserve le statut d'indexation renvoyé par le backend", () => {
    const backendFile: BackendTenderFile = {
      id: 'f4',
      filename: 'annexe.pdf',
      content_type: 'application/pdf',
      size_bytes: 100,
      status: 'index_failed',
    };

    expect(mapBackendFile(backendFile).status).toBe('index_failed');
  });
});

describe('mapTenderToAO', () => {
  it('associe chaque statut backend à son équivalent frontend', () => {
    const base = {
      id: '1',
      title: 'AO Test',
      description: 'desc',
      comment: 'un commentaire',
      files: [],
    };

    expect(mapTenderToAO({ ...base, status: 'actif' }).statut).toBe('Actif');
    expect(mapTenderToAO({ ...base, status: 'en_cours' }).statut).toBe('En cours');
    expect(mapTenderToAO({ ...base, status: 'acheve' }).statut).toBe('Archivé');
  });

  it("utilise une chaîne vide quand le commentaire backend est nul", () => {
    const tender: BackendTender = {
      id: '2',
      title: 'AO sans commentaire',
      description: 'desc',
      status: 'actif',
      comment: null,
    };

    expect(mapTenderToAO(tender).commentaire).toBe('');
  });

  it('mappe la référence sur le titre et convertit chaque fichier associé', () => {
    const tender: BackendTender = {
      id: '3',
      title: 'AO avec fichiers',
      description: 'desc',
      status: 'en_cours',
      comment: null,
      files: [{ id: 'f1', filename: 'a.pdf', content_type: 'application/pdf', size_bytes: 100, status: 'indexed' }],
    };

    const result = mapTenderToAO(tender);

    expect(result.reference).toBe('AO avec fichiers');
    expect(result.fichiers).toHaveLength(1);
    expect(result.fichiers[0].nom).toBe('a.pdf');
  });

  it("retombe sur le statut 'En cours' quand le statut backend est inconnu", () => {
    const tender = {
      id: '4',
      title: 'AO statut inconnu',
      description: 'desc',
      status: 'statut_invalide' as BackendTender['status'],
      comment: null,
    };

    expect(mapTenderToAO(tender).statut).toBe('En cours');
  });
});

const backendTender: BackendTender = {
  id: '1',
  title: 'AO-001',
  description: 'desc',
  status: 'actif',
  comment: 'un commentaire',
  files: [],
};

describe('fetchAOs', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('retourne la liste des AO mappés quand la requête réussit', async () => {
    mockFetchOnce(mockFetchResponse(true, () => Promise.resolve([backendTender])));

    const result = await fetchAOs();

    expect(result).toEqual([mapTenderToAO(backendTender)]);
  });

  it('lève une erreur quand la requête échoue', async () => {
    mockFetchOnce(mockFetchResponse(false, () => Promise.resolve(null)));

    await expect(fetchAOs()).rejects.toThrow('Erreur lors du chargement des AO');
  });
});

describe('createAO', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('envoie le commentaire tel quel quand il est renseigné et retourne l\'AO créé', async () => {
    const mockFetch = mockFetchOnce(mockFetchResponse(true, () => Promise.resolve(backendTender)));

    const result = await createAO({ title: 'AO-001', description: 'desc', comment: 'Un commentaire' });

    const [, requestInit] = mockFetch.mock.calls[0] as [string, RequestInit];
    expect(JSON.parse(requestInit.body as string)).toEqual({
      title: 'AO-001',
      description: 'desc',
      comment: 'Un commentaire',
    });
    expect(result).toEqual(mapTenderToAO(backendTender));
  });

  it('envoie undefined pour le commentaire quand il est vide', async () => {
    const mockFetch = mockFetchOnce(mockFetchResponse(true, () => Promise.resolve(backendTender)));

    await createAO({ title: 'AO-001', description: 'desc', comment: '' });

    const [, requestInit] = mockFetch.mock.calls[0] as [string, RequestInit];
    expect(JSON.parse(requestInit.body as string).comment).toBeUndefined();
  });

  it('lève une erreur contenant le détail du serveur quand la création échoue avec un corps JSON valide', async () => {
    mockFetchOnce(mockFetchResponse(false, () => Promise.resolve({ detail: 'Titre déjà utilisé' })));

    await expect(
      createAO({ title: 'AO-001', description: 'desc', comment: '' }),
    ).rejects.toThrow('"Titre déjà utilisé"');
  });

  it("lève une erreur générique quand la création échoue et que le corps de réponse n'est pas du JSON valide", async () => {
    mockFetchOnce(mockFetchResponse(false, () => Promise.reject(new Error('invalid json'))));

    await expect(
      createAO({ title: 'AO-001', description: 'desc', comment: '' }),
    ).rejects.toThrow("Erreur lors de la création de l'AO");
  });
});

describe('updateAO', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  const ao: AO = {
    id: '1',
    reference: 'AO-001',
    statut: 'Actif',
    commentaire: 'un commentaire',
    fichiers: [],
  };

  it("retourne l'AO mis à jour quand la requête réussit", async () => {
    mockFetchOnce(mockFetchResponse(true, () => Promise.resolve(backendTender)));

    const result = await updateAO(ao);

    expect(result).toEqual(mapTenderToAO(backendTender));
  });

  it('lève une erreur quand la mise à jour échoue', async () => {
    mockFetchOnce(mockFetchResponse(false, () => Promise.resolve(null)));

    await expect(updateAO(ao)).rejects.toThrow("Erreur lors de la mise à jour de l'AO");
  });
});

describe('deleteAO', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('ne lève pas d\'erreur quand la suppression réussit', async () => {
    mockFetchOnce(mockFetchResponse(true, () => Promise.resolve(null)));

    await expect(deleteAO('1')).resolves.toBeUndefined();
  });

  it('lève une erreur quand la suppression échoue', async () => {
    mockFetchOnce(mockFetchResponse(false, () => Promise.resolve(null)));

    await expect(deleteAO('1')).rejects.toThrow("Erreur lors de la suppression de l'AO");
  });
});

describe('uploadFile', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  const backendFile: BackendTenderFile = {
    id: 'f1', filename: 'a.pdf', content_type: 'application/pdf', size_bytes: 100, status: 'pending',
  };

  it('retourne le fichier mappé quand l\'upload réussit', async () => {
    mockFetchOnce(mockFetchResponse(true, () => Promise.resolve(backendFile)));

    const result = await uploadFile('1', new File(['contenu'], 'a.pdf'));

    expect(result).toEqual(mapBackendFile(backendFile));
  });

  it("lève une erreur quand l'upload échoue", async () => {
    mockFetchOnce(mockFetchResponse(false, () => Promise.resolve(null)));

    await expect(uploadFile('1', new File(['contenu'], 'a.pdf'))).rejects.toThrow(
      "Erreur lors de l'upload du fichier",
    );
  });
});

describe('deleteFileApi', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('ne lève pas d\'erreur quand la suppression du fichier réussit', async () => {
    mockFetchOnce(mockFetchResponse(true, () => Promise.resolve(null)));

    await expect(deleteFileApi('1', 'f1')).resolves.toBeUndefined();
  });

  it('lève une erreur quand la suppression du fichier échoue', async () => {
    mockFetchOnce(mockFetchResponse(false, () => Promise.resolve(null)));

    await expect(deleteFileApi('1', 'f1')).rejects.toThrow('Erreur lors de la suppression du fichier');
  });
});

describe('getFileDownloadUrl', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('retourne l\'url de téléchargement quand la requête réussit', async () => {
    mockFetchOnce(mockFetchResponse(true, () => Promise.resolve({ url: 'https://example.test/f1' })));

    const result = await getFileDownloadUrl('1', 'f1');

    expect(result).toBe('https://example.test/f1');
  });

  it("lève une erreur quand la récupération du lien échoue", async () => {
    mockFetchOnce(mockFetchResponse(false, () => Promise.resolve(null)));

    await expect(getFileDownloadUrl('1', 'f1')).rejects.toThrow(
      'Erreur lors de la récupération du lien de téléchargement',
    );
  });
});
