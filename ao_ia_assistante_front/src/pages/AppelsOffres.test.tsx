import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import AppelsOffres from './AppelsOffres';
import { useAppelsOffres } from '@/hooks/useAppelsOffres';
import type { UseAppelsOffresReturn } from '@/hooks/useAppelsOffres';
import type { AO } from '@/types/ao';

vi.mock('@/hooks/useAppelsOffres');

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

function mockUseAppelsOffres(overrides: Partial<UseAppelsOffresReturn>) {
  const value: UseAppelsOffresReturn = {
    aos: [],
    selectedAO: null,
    selectedId: null,
    loading: false,
    error: null,
    updateError: null,
    showCreateModal: false,
    selectAO: vi.fn(),
    setShowCreateModal: vi.fn(),
    handleUpdate: vi.fn(),
    handleCreateSubmit: vi.fn(),
    handleDeleteAO: vi.fn(),
    handleUploadFile: vi.fn(),
    handleDeleteFile: vi.fn(),
    ...overrides,
  };
  vi.mocked(useAppelsOffres).mockReturnValue(value);
  return value;
}

describe('AppelsOffres', () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  it('affiche un indicateur de chargement pendant le chargement initial', () => {
    mockUseAppelsOffres({ loading: true });

    render(<AppelsOffres />);

    expect(screen.getByText('Chargement des AO...')).toBeInTheDocument();
  });

  it("affiche un message d'erreur plein écran quand le chargement initial a échoué", () => {
    mockUseAppelsOffres({ loading: false, error: 'Erreur réseau' });

    render(<AppelsOffres />);

    expect(screen.getByText('Erreur : Erreur réseau')).toBeInTheDocument();
  });

  it('affiche la liste et le détail des AO une fois les données chargées', () => {
    const ao = makeAO({ id: '1', reference: 'AO-001' });
    mockUseAppelsOffres({ loading: false, error: null, aos: [ao], selectedAO: ao, selectedId: '1' });

    render(<AppelsOffres />);

    expect(screen.getByText('AO-001')).toBeInTheDocument();
  });

  it('affiche la modale de création quand showCreateModal est vrai', () => {
    mockUseAppelsOffres({ loading: false, error: null, showCreateModal: true });

    render(<AppelsOffres />);

    expect(screen.getByText("Nouvel appel d'offre")).toBeInTheDocument();
  });

  describe('sélection de fichier à uploader', () => {
    afterEach(() => {
      vi.restoreAllMocks();
    });

    it("déclenche l'ouverture du sélecteur de fichier quand on clique sur \"Ajouter\" avec un AO sélectionné", async () => {
      const user = userEvent.setup();
      const clickSpy = vi.spyOn(HTMLInputElement.prototype, 'click').mockImplementation(() => {});
      const ao = makeAO({ id: '1', reference: 'AO-001' });
      mockUseAppelsOffres({ loading: false, error: null, aos: [ao], selectedAO: ao, selectedId: '1' });

      render(<AppelsOffres />);

      await user.click(screen.getByRole('button', { name: /ajouter/i }));

      expect(clickSpy).toHaveBeenCalled();
    });

    it('appelle handleUploadFile avec le fichier choisi dans le sélecteur', async () => {
      const user = userEvent.setup();
      const ao = makeAO({ id: '1', reference: 'AO-001' });
      const { handleUploadFile } = mockUseAppelsOffres({
        loading: false,
        error: null,
        aos: [ao],
        selectedAO: ao,
        selectedId: '1',
      });

      const { container } = render(<AppelsOffres />);
      const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
      const file = new File(['contenu'], 'a.pdf', { type: 'application/pdf' });

      await user.upload(fileInput, file);

      expect(handleUploadFile).toHaveBeenCalledWith(file);
    });

    it("n'appelle pas handleUploadFile quand la sélection de fichier est annulée", () => {
      const ao = makeAO({ id: '1', reference: 'AO-001' });
      const { handleUploadFile } = mockUseAppelsOffres({
        loading: false,
        error: null,
        aos: [ao],
        selectedAO: ao,
        selectedId: '1',
      });

      const { container } = render(<AppelsOffres />);
      const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;

      fireEvent.change(fileInput, { target: { files: [] } });

      expect(handleUploadFile).not.toHaveBeenCalled();
    });
  });
});
