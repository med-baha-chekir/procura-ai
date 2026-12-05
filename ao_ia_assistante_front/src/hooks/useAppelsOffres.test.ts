import { describe, it, expect, vi, beforeEach } from 'vitest';
import { renderHook, waitFor, act } from '@testing-library/react';
import {
  updateAoInList, removeFichierFromAo, replaceFichierInAo, fichierEnCoursEnvoi, useAppelsOffres,
} from './useAppelsOffres';
import * as aoService from '@/services/aoService';
import type { AO, AOFile } from '@/types/ao';

// Seuls les appels réseau sont mockés : formatFileSize reste réel, le hook s'en sert
// pour construire la ligne optimiste affichée pendant l'upload.
vi.mock('@/services/aoService', async (importOriginal) => ({
  ...(await importOriginal<typeof aoService>()),
  fetchAOs:      vi.fn(),
  createAO:      vi.fn(),
  updateAO:      vi.fn(),
  deleteAO:      vi.fn(),
  uploadFile:    vi.fn(),
  deleteFileApi: vi.fn(),
}));

function makeAO(overrides: Partial<AO> = {}): AO {
  return {
    id: '1',
    reference: 'AO-001',
    statut: 'Actif',
    commentaire: '',
    fichiers: [],
    ...overrides,
  };
}

describe('updateAoInList', () => {
  it("met à jour uniquement l'AO dont l'id correspond", () => {
    const list = [makeAO({ id: '1' }), makeAO({ id: '2' })];

    const result = updateAoInList(list, '2', (ao) => ({ ...ao, reference: 'Modifié' }));

    expect(result[0].reference).toBe('AO-001');
    expect(result[1].reference).toBe('Modifié');
  });

  it("laisse la liste inchangée quand aucun id ne correspond", () => {
    const list = [makeAO({ id: '1' })];

    const result = updateAoInList(list, 'inexistant', (ao) => ({ ...ao, reference: 'X' }));

    expect(result).toEqual(list);
  });
});

describe('removeFichierFromAo', () => {
  it('retire uniquement le fichier ciblé par son id', () => {
    const ao = makeAO({
      fichiers: [
        { id: 'f1', nom: 'a.pdf', type: 'application/pdf', taille: '1 KB', dateAjout: '01/01/2026', status: 'indexed' as const },
        { id: 'f2', nom: 'b.pdf', type: 'application/pdf', taille: '2 KB', dateAjout: '01/01/2026', status: 'indexed' as const },
      ],
    });

    const result = removeFichierFromAo(ao, 'f1');

    expect(result.fichiers.map((f) => f.id)).toEqual(['f2']);
  });

  it("ne modifie pas la liste de fichiers si l'id ne correspond à aucun fichier", () => {
    const ao = makeAO({
      fichiers: [{ id: 'f1', nom: 'a.pdf', type: 'application/pdf', taille: '1 KB', dateAjout: '01/01/2026', status: 'indexed' as const }],
    });

    const result = removeFichierFromAo(ao, 'inexistant');

    expect(result.fichiers).toHaveLength(1);
  });
});

describe('replaceFichierInAo', () => {
  it('remplace uniquement le fichier ciblé, en conservant sa position dans la liste', () => {
    const ao = makeAO({
      fichiers: [
        { id: 'f1', nom: 'a.pdf', type: 'application/pdf', taille: '1 KB', dateAjout: '01/01/2026', status: 'pending' },
        { id: 'f2', nom: 'b.pdf', type: 'application/pdf', taille: '2 KB', dateAjout: '01/01/2026', status: 'indexed' },
      ],
    });
    const remplacant: AOFile = {
      id: 'f1-serveur', nom: 'a.pdf', type: 'application/pdf', taille: '1 KB',
      dateAjout: '01/01/2026', status: 'indexed',
    };

    const result = replaceFichierInAo(ao, 'f1', remplacant);

    expect(result.fichiers[0]).toEqual(remplacant);
    expect(result.fichiers[1].id).toBe('f2');
  });
});

describe('fichierEnCoursEnvoi', () => {
  it('décrit le fichier envoyé comme une ligne optimiste en cours de traitement', () => {
    const fichier = fichierEnCoursEnvoi(new File(['contenu'], 'devis.pdf', { type: 'application/pdf' }));

    expect(fichier.nom).toBe('devis.pdf');
    expect(fichier.type).toBe('application/pdf');
    expect(fichier.status).toBe('pending');
    expect(fichier.enCoursEnvoi).toBe(true);
  });

  it('retombe sur un type générique quand le navigateur ne fournit pas de type MIME', () => {
    expect(fichierEnCoursEnvoi(new File(['contenu'], 'inconnu')).type).toBe('application/octet-stream');
  });

  it('attribue un id local distinct à chaque envoi', () => {
    const a = fichierEnCoursEnvoi(new File(['a'], 'a.pdf'));
    const b = fichierEnCoursEnvoi(new File(['b'], 'b.pdf'));

    expect(a.id).not.toBe(b.id);
  });
});

describe('useAppelsOffres - chargement initial', () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  it('passe de loading=true à loading=false et peuple la liste une fois les AO chargés', async () => {
    const aos = [makeAO({ id: '1' }), makeAO({ id: '2' })];
    vi.mocked(aoService.fetchAOs).mockResolvedValue(aos);

    const { result } = renderHook(() => useAppelsOffres());

    expect(result.current.loading).toBe(true);

    await waitFor(() => expect(result.current.loading).toBe(false));

    expect(result.current.aos).toEqual(aos);
    expect(result.current.selectedId).toBe('1');
  });

  it("expose un message d'erreur quand le chargement initial échoue", async () => {
    vi.mocked(aoService.fetchAOs).mockRejectedValue(new Error('Erreur réseau'));

    const { result } = renderHook(() => useAppelsOffres());

    await waitFor(() => expect(result.current.loading).toBe(false));

    expect(result.current.error).toBe('Erreur réseau');
    expect(result.current.aos).toEqual([]);
  });

  it("laisse selectedId à null quand la liste chargée est vide", async () => {
    vi.mocked(aoService.fetchAOs).mockResolvedValue([]);

    const { result } = renderHook(() => useAppelsOffres());

    await waitFor(() => expect(result.current.loading).toBe(false));

    expect(result.current.selectedId).toBeNull();
    expect(result.current.selectedAO).toBeNull();
  });
});

describe('useAppelsOffres - handleUpdate', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.spyOn(console, 'error').mockImplementation(() => {});
  });

  it("reflète immédiatement la mise à jour puis la synchronise avec la réponse du serveur", async () => {
    const initial = makeAO({ id: '1', commentaire: 'Ancien commentaire' });
    vi.mocked(aoService.fetchAOs).mockResolvedValue([initial]);

    const { result } = renderHook(() => useAppelsOffres());
    await waitFor(() => expect(result.current.loading).toBe(false));

    const updated = { ...initial, commentaire: 'Nouveau commentaire' };
    const saved = { ...updated, commentaire: 'Nouveau commentaire (serveur)' };
    vi.mocked(aoService.updateAO).mockResolvedValue(saved);

    await act(async () => {
      await result.current.handleUpdate(updated);
    });

    expect(result.current.aos[0].commentaire).toBe('Nouveau commentaire (serveur)');
    expect(result.current.updateError).toBeNull();
  });

  it("revient à l'état précédent et affiche une erreur quand la sauvegarde échoue", async () => {
    const initial = makeAO({ id: '1', commentaire: 'Ancien commentaire' });
    vi.mocked(aoService.fetchAOs).mockResolvedValue([initial]);

    const { result } = renderHook(() => useAppelsOffres());
    await waitFor(() => expect(result.current.loading).toBe(false));

    const updated = { ...initial, commentaire: 'Nouveau commentaire' };
    vi.mocked(aoService.updateAO).mockRejectedValue(new Error("Erreur lors de la mise à jour de l'AO"));

    await act(async () => {
      await result.current.handleUpdate(updated);
    });

    expect(result.current.aos[0].commentaire).toBe('Ancien commentaire');
    expect(result.current.updateError).toBe("Erreur lors de la mise à jour de l'AO");
    expect(result.current.error).toBeNull();
  });

  it("ne tente aucun rollback quand l'AO mis à jour ne fait pas partie de la liste courante", async () => {
    const initial = makeAO({ id: '1', commentaire: 'Ancien commentaire' });
    vi.mocked(aoService.fetchAOs).mockResolvedValue([initial]);

    const { result } = renderHook(() => useAppelsOffres());
    await waitFor(() => expect(result.current.loading).toBe(false));

    const introuvable = makeAO({ id: 'inexistant', commentaire: 'Peu importe' });
    vi.mocked(aoService.updateAO).mockRejectedValue(new Error('Introuvable'));

    await act(async () => {
      await result.current.handleUpdate(introuvable);
    });

    expect(result.current.aos).toEqual([initial]);
    expect(result.current.updateError).toBe('Introuvable');
  });

  it("affiche un message d'erreur générique quand l'échec n'est pas une instance d'Error", async () => {
    const initial = makeAO({ id: '1', commentaire: 'Ancien commentaire' });
    vi.mocked(aoService.fetchAOs).mockResolvedValue([initial]);

    const { result } = renderHook(() => useAppelsOffres());
    await waitFor(() => expect(result.current.loading).toBe(false));

    const updated = { ...initial, commentaire: 'Nouveau commentaire' };
    vi.mocked(aoService.updateAO).mockRejectedValue('erreur inattendue');

    await act(async () => {
      await result.current.handleUpdate(updated);
    });

    expect(result.current.updateError).toBe("Erreur lors de la mise à jour de l'AO");
    expect(result.current.aos[0].commentaire).toBe('Ancien commentaire');
  });
});

describe('useAppelsOffres - handleDeleteAO', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.spyOn(console, 'error').mockImplementation(() => {});
  });

  it("réinitialise selectedId quand l'AO supprimé était celui sélectionné", async () => {
    const aos = [makeAO({ id: '1' }), makeAO({ id: '2' })];
    vi.mocked(aoService.fetchAOs).mockResolvedValue(aos);
    vi.mocked(aoService.deleteAO).mockResolvedValue(undefined);

    const { result } = renderHook(() => useAppelsOffres());
    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(result.current.selectedId).toBe('1');

    await act(async () => {
      await result.current.handleDeleteAO('1');
    });

    expect(result.current.aos.map((a) => a.id)).toEqual(['2']);
    expect(result.current.selectedId).toBeNull();
  });

  it("conserve selectedId quand l'AO supprimé n'était pas celui sélectionné", async () => {
    const aos = [makeAO({ id: '1' }), makeAO({ id: '2' })];
    vi.mocked(aoService.fetchAOs).mockResolvedValue(aos);
    vi.mocked(aoService.deleteAO).mockResolvedValue(undefined);

    const { result } = renderHook(() => useAppelsOffres());
    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(result.current.selectedId).toBe('1');

    await act(async () => {
      await result.current.handleDeleteAO('2');
    });

    expect(result.current.aos.map((a) => a.id)).toEqual(['1']);
    expect(result.current.selectedId).toBe('1');
  });
});

describe('useAppelsOffres - handleUploadFile', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.spyOn(console, 'error').mockImplementation(() => {});
  });

  it("n'appelle pas le service d'upload quand aucun AO n'est sélectionné", async () => {
    vi.mocked(aoService.fetchAOs).mockResolvedValue([]);

    const { result } = renderHook(() => useAppelsOffres());
    await waitFor(() => expect(result.current.loading).toBe(false));

    await act(async () => {
      await result.current.handleUploadFile(new File(['contenu'], 'a.pdf'));
    });

    expect(aoService.uploadFile).not.toHaveBeenCalled();
  });

  it("ajoute le fichier reçu à l'AO sélectionné quand l'upload réussit", async () => {
    const initial = makeAO({ id: '1', fichiers: [] });
    vi.mocked(aoService.fetchAOs).mockResolvedValue([initial]);
    const nouveauFichier = { id: 'f1', nom: 'a.pdf', type: 'application/pdf', taille: '1 KB', dateAjout: '01/01/2026', status: 'indexed' as const };
    vi.mocked(aoService.uploadFile).mockResolvedValue(nouveauFichier);

    const { result } = renderHook(() => useAppelsOffres());
    await waitFor(() => expect(result.current.loading).toBe(false));

    await act(async () => {
      await result.current.handleUploadFile(new File(['contenu'], 'a.pdf'));
    });

    expect(result.current.aos[0].fichiers).toEqual([nouveauFichier]);
  });

  it("affiche le fichier en traitement dès le début de l'upload, puis le remplace par la réponse du serveur", async () => {
    vi.mocked(aoService.fetchAOs).mockResolvedValue([makeAO({ id: '1', fichiers: [] })]);
    let resoudreUpload: (f: AOFile) => void = () => {};
    vi.mocked(aoService.uploadFile).mockReturnValue(
      new Promise<AOFile>((resolve) => { resoudreUpload = resolve; }),
    );

    const { result } = renderHook(() => useAppelsOffres());
    await waitFor(() => expect(result.current.loading).toBe(false));

    let upload!: Promise<void>;
    await act(async () => {
      upload = result.current.handleUploadFile(new File(['contenu'], 'devis.pdf'));
    });

    // Requête en vol : la ligne optimiste est visible et signalée comme en traitement.
    const enCours = result.current.aos[0].fichiers[0];
    expect(enCours.nom).toBe('devis.pdf');
    expect(enCours.taille).toBe('7 B');
    expect(enCours.status).toBe('pending');
    expect(enCours.enCoursEnvoi).toBe(true);

    const fichierServeur: AOFile = {
      id: 'f1', nom: 'devis.pdf', type: 'application/pdf', taille: '7 B',
      dateAjout: '01/01/2026', status: 'index_failed',
    };
    await act(async () => {
      resoudreUpload(fichierServeur);
      await upload;
    });

    expect(result.current.aos[0].fichiers).toEqual([fichierServeur]);
  });

  it("retire la ligne optimiste quand l'upload échoue", async () => {
    const dejaPresent = { id: 'f0', nom: 'existant.pdf', type: 'application/pdf', taille: '1 KB', dateAjout: '01/01/2026', status: 'indexed' as const };
    vi.mocked(aoService.fetchAOs).mockResolvedValue([makeAO({ id: '1', fichiers: [dejaPresent] })]);
    vi.mocked(aoService.uploadFile).mockRejectedValue(new Error("Erreur lors de l'upload du fichier"));
    vi.stubGlobal('alert', vi.fn());

    const { result } = renderHook(() => useAppelsOffres());
    await waitFor(() => expect(result.current.loading).toBe(false));

    await act(async () => {
      await result.current.handleUploadFile(new File(['contenu'], 'devis.pdf'));
    });

    expect(result.current.aos[0].fichiers).toEqual([dejaPresent]);
    vi.unstubAllGlobals();
  });

  it("rattache le fichier à l'AO d'origine même si un autre AO est sélectionné entre-temps", async () => {
    vi.mocked(aoService.fetchAOs).mockResolvedValue([
      makeAO({ id: '1', fichiers: [] }),
      makeAO({ id: '2', fichiers: [] }),
    ]);
    let resoudreUpload: (f: AOFile) => void = () => {};
    vi.mocked(aoService.uploadFile).mockReturnValue(
      new Promise<AOFile>((resolve) => { resoudreUpload = resolve; }),
    );

    const { result } = renderHook(() => useAppelsOffres());
    await waitFor(() => expect(result.current.loading).toBe(false));

    let upload!: Promise<void>;
    await act(async () => {
      upload = result.current.handleUploadFile(new File(['contenu'], 'devis.pdf'));
    });

    act(() => result.current.selectAO('2'));

    const fichierServeur: AOFile = {
      id: 'f1', nom: 'devis.pdf', type: 'application/pdf', taille: '7 B',
      dateAjout: '01/01/2026', status: 'indexed',
    };
    await act(async () => {
      resoudreUpload(fichierServeur);
      await upload;
    });

    expect(result.current.aos[0].fichiers).toEqual([fichierServeur]);
    expect(result.current.aos[1].fichiers).toEqual([]);
  });
});

describe('useAppelsOffres - handleDeleteFile', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.spyOn(console, 'error').mockImplementation(() => {});
  });

  it("n'appelle pas le service de suppression de fichier quand aucun AO n'est sélectionné", async () => {
    vi.mocked(aoService.fetchAOs).mockResolvedValue([]);

    const { result } = renderHook(() => useAppelsOffres());
    await waitFor(() => expect(result.current.loading).toBe(false));

    await act(async () => {
      await result.current.handleDeleteFile('f1');
    });

    expect(aoService.deleteFileApi).not.toHaveBeenCalled();
  });

  it("retire le fichier de l'AO sélectionné quand la suppression réussit", async () => {
    const fichier = { id: 'f1', nom: 'a.pdf', type: 'application/pdf', taille: '1 KB', dateAjout: '01/01/2026', status: 'indexed' as const };
    const initial = makeAO({ id: '1', fichiers: [fichier] });
    vi.mocked(aoService.fetchAOs).mockResolvedValue([initial]);
    vi.mocked(aoService.deleteFileApi).mockResolvedValue(undefined);

    const { result } = renderHook(() => useAppelsOffres());
    await waitFor(() => expect(result.current.loading).toBe(false));

    await act(async () => {
      await result.current.handleDeleteFile('f1');
    });

    expect(result.current.aos[0].fichiers).toEqual([]);
  });
});
