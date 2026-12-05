import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import FilesTable from './FilesTable';
import type { AOFile } from '@/types/ao';

// On ne simule que l'appel réseau : formatFileType (pur) garde son vrai comportement.
vi.mock('@/services/aoService', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/services/aoService')>()),
  getFileDownloadUrl: vi.fn(),
}));

function makeFile(overrides: Partial<AOFile> = {}): AOFile {
  return {
    id: 'f1',
    nom: 'document.pdf',
    type: 'application/pdf',
    taille: '1.0 KB',
    dateAjout: '01/01/2026',
    status: 'indexed',
    ...overrides,
  };
}

describe('FilesTable', () => {
  it("affiche un message quand aucun fichier n'est associé", () => {
    render(<FilesTable tenderId="1" files={[]} onDelete={vi.fn()} />);

    expect(screen.getByText('Aucun fichier associé à cet AO.')).toBeInTheDocument();
  });

  it('affiche une ligne par fichier, avec son nom, son type et sa taille, quelle que soit son extension', () => {
    const files = [
      makeFile({ id: 'f1', nom: 'cahier-des-charges.pdf', type: 'application/pdf' }),
      makeFile({ id: 'f2', nom: 'annexe.docx', type: 'application/msword' }),
      makeFile({ id: 'f3', nom: 'notes.txt', type: 'text/plain' }),
    ];

    render(<FilesTable tenderId="1" files={files} onDelete={vi.fn()} />);

    expect(screen.getByText('cahier-des-charges.pdf')).toBeInTheDocument();
    expect(screen.getByText('annexe.docx')).toBeInTheDocument();
    expect(screen.getByText('notes.txt')).toBeInTheDocument();
    expect(screen.getAllByRole('row')).toHaveLength(files.length + 1); // + ligne d'en-tête
  });

  it('affiche un libellé court pour le type, avec le type MIME complet en info-bulle', () => {
    const docxMime = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';
    const files = [
      makeFile({ id: 'f1', nom: 'offre.docx', type: docxMime }),
      makeFile({ id: 'f2', nom: 'cctp.pdf', type: 'application/pdf' }),
    ];

    render(<FilesTable tenderId="1" files={files} onDelete={vi.fn()} />);

    expect(screen.getByText('Word (DOCX)')).toHaveAttribute('title', docxMime);
    expect(screen.getByText('PDF')).toHaveAttribute('title', 'application/pdf');
    expect(screen.queryByText(docxMime)).not.toBeInTheDocument();
  });

  it("appelle onDelete avec l'id du fichier ciblé par le bouton supprimer", async () => {
    const user = userEvent.setup();
    const onDelete = vi.fn();
    const files = [makeFile({ id: 'f1', nom: 'a.pdf' }), makeFile({ id: 'f2', nom: 'b.pdf' })];

    render(<FilesTable tenderId="1" files={files} onDelete={onDelete} />);

    const deleteButtons = screen.getAllByTitle('Supprimer');
    await user.click(deleteButtons[1]);

    expect(onDelete).toHaveBeenCalledWith('f2');
  });
});

describe("FilesTable - statut d'indexation", () => {
  it('affiche un badge distinct pour chaque statut', () => {
    const files = [
      makeFile({ id: 'f1', nom: 'a.pdf', status: 'pending' }),
      makeFile({ id: 'f2', nom: 'b.pdf', status: 'indexed' }),
      makeFile({ id: 'f3', nom: 'c.pdf', status: 'index_failed' }),
    ];

    render(<FilesTable tenderId="1" files={files} onDelete={vi.fn()} />);

    expect(screen.getByText('Indexation en cours...')).toBeInTheDocument();
    expect(screen.getByText('Indexé')).toBeInTheDocument();
    expect(screen.getByText('Indexation échouée')).toBeInTheDocument();
  });

  it("explique dans une infobulle qu'un document non indexé reste téléchargeable", () => {
    render(
      <FilesTable tenderId="1" files={[makeFile({ status: 'index_failed' })]} onDelete={vi.fn()} />,
    );

    expect(screen.getByText('Indexation échouée')).toHaveAttribute(
      'title',
      expect.stringContaining('téléchargeable'),
    );
  });

  it("laisse le téléchargement et la suppression accessibles sur un document dont l'indexation a échoué", () => {
    render(
      <FilesTable tenderId="1" files={[makeFile({ status: 'index_failed' })]} onDelete={vi.fn()} />,
    );

    expect(screen.getByTitle('Télécharger')).toBeEnabled();
    expect(screen.getByTitle('Supprimer')).toBeEnabled();
  });

  it("n'affiche aucun badge quand le statut est inconnu du front", () => {
    const file = makeFile({ status: 'statut_inconnu' as AOFile['status'] });

    render(<FilesTable tenderId="1" files={[file]} onDelete={vi.fn()} />);

    expect(screen.getByText('document.pdf')).toBeInTheDocument();
    expect(screen.queryByText('Indexé')).not.toBeInTheDocument();
  });
});

describe("FilesTable - fichier en cours d'envoi", () => {
  it("désactive les actions serveur tant que l'envoi n'a pas abouti", () => {
    const file = makeFile({ status: 'pending', enCoursEnvoi: true });

    render(<FilesTable tenderId="1" files={[file]} onDelete={vi.fn()} />);

    const boutons = screen.getAllByTitle("Disponible une fois l'envoi terminé");
    expect(boutons).toHaveLength(2);
    boutons.forEach((b) => expect(b).toBeDisabled());
  });

  it("affiche le fichier et son indicateur de traitement pendant l'envoi", () => {
    const file = makeFile({ nom: 'en-cours.pdf', status: 'pending', enCoursEnvoi: true });

    render(<FilesTable tenderId="1" files={[file]} onDelete={vi.fn()} />);

    expect(screen.getByText('en-cours.pdf')).toBeInTheDocument();
    expect(screen.getByText('Indexation en cours...')).toBeInTheDocument();
  });
});
