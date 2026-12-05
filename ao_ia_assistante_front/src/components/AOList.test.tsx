import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import AOList from './AOList';
import type { AO } from '@/types/ao';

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

describe('AOList', () => {
  it('affiche chaque AO de la liste avec sa référence et son statut', () => {
    const aos = [
      makeAO({ id: '1', reference: 'AO-001', statut: 'Actif' }),
      makeAO({ id: '2', reference: 'AO-002', statut: 'En cours' }),
    ];

    render(<AOList aos={aos} selectedId={null} onSelect={vi.fn()} onCreate={vi.fn()} />);

    expect(screen.getByText('AO-001')).toBeInTheDocument();
    expect(screen.getByText('AO-002')).toBeInTheDocument();
    expect(screen.getByText('Actif')).toBeInTheDocument();
    expect(screen.getByText('En cours')).toBeInTheDocument();
  });

  it('affiche un message quand aucun AO ne correspond (liste vide)', () => {
    render(<AOList aos={[]} selectedId={null} onSelect={vi.fn()} onCreate={vi.fn()} />);

    expect(screen.getByText('Aucun AO ne correspond à votre recherche.')).toBeInTheDocument();
  });

  it("appelle onSelect avec l'id de l'AO cliqué", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    const aos = [makeAO({ id: '1', reference: 'AO-001' }), makeAO({ id: '2', reference: 'AO-002' })];

    render(<AOList aos={aos} selectedId={null} onSelect={onSelect} onCreate={vi.fn()} />);

    await user.click(screen.getByText('AO-002'));

    expect(onSelect).toHaveBeenCalledWith('2');
  });

  it('filtre la liste selon le texte recherché', async () => {
    const user = userEvent.setup();
    const aos = [
      makeAO({ id: '1', reference: 'AO-001', commentaire: 'Marché public' }),
      makeAO({ id: '2', reference: 'AO-002', commentaire: 'Autre sujet' }),
    ];

    render(<AOList aos={aos} selectedId={null} onSelect={vi.fn()} onCreate={vi.fn()} />);

    await user.type(screen.getByPlaceholderText('Rechercher un AO...'), 'Marché');

    expect(screen.getByText('AO-001')).toBeInTheDocument();
    expect(screen.queryByText('AO-002')).not.toBeInTheDocument();
  });
});
