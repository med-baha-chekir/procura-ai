import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import AODetail from './AODetail';
import type { AO } from '@/types/ao';

function makeAO(overrides: Partial<AO> = {}): AO {
  return {
    id: '1',
    reference: 'AO-001',
    statut: 'Actif',
    commentaire: 'Commentaire initial',
    fichiers: [],
    ...overrides,
  };
}

function renderAODetail(ao: AO, updateError: string | null = null) {
  const onChange = vi.fn();
  const onDelete = vi.fn();
  const onAddFile = vi.fn();
  const onDeleteFile = vi.fn();

  render(
    <AODetail
      ao={ao}
      updateError={updateError}
      onChange={onChange}
      onDelete={onDelete}
      onAddFile={onAddFile}
      onDeleteFile={onDeleteFile}
    />,
  );

  return { onChange, onDelete, onAddFile, onDeleteFile };
}

describe('AODetail', () => {
  it("invite à sélectionner un AO quand aucun n'est fourni", () => {
    render(
      <AODetail
        ao={null}
        updateError={null}
        onChange={vi.fn()}
        onDelete={vi.fn()}
        onAddFile={vi.fn()}
        onDeleteFile={vi.fn()}
      />,
    );

    expect(screen.getByText(/sélectionnez un appel d'offre/i)).toBeInTheDocument();
  });

  it("n'affiche aucun message d'erreur quand updateError est nul", () => {
    renderAODetail(makeAO());

    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it("affiche updateError en message inline sans remplacer le reste du détail", () => {
    renderAODetail(makeAO(), "Erreur lors de la mise à jour de l'AO");

    expect(screen.getByRole('alert')).toHaveTextContent("Erreur lors de la mise à jour de l'AO");
    expect(screen.getByLabelText('Commentaire')).toBeInTheDocument();
  });

  it('démarre en mode lecture avec les champs désactivés', () => {
    renderAODetail(makeAO());

    expect(screen.getByLabelText('Statut')).toBeDisabled();
    expect(screen.getByLabelText('Commentaire')).toBeDisabled();
    expect(screen.getByRole('button', { name: /modifier/i })).toBeInTheDocument();
  });

  it('passe en mode édition et active les champs quand on clique sur "Modifier"', async () => {
    const user = userEvent.setup();
    renderAODetail(makeAO());

    await user.click(screen.getByRole('button', { name: /modifier/i }));

    expect(screen.getByLabelText('Statut')).toBeEnabled();
    expect(screen.getByLabelText('Commentaire')).toBeEnabled();
    expect(screen.getByRole('button', { name: /enregistrer/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /annuler/i })).toBeInTheDocument();
  });

  it('appelle onChange avec les valeurs modifiées quand on enregistre', async () => {
    const user = userEvent.setup();
    const { onChange } = renderAODetail(makeAO({ commentaire: 'Ancien' }));

    await user.click(screen.getByRole('button', { name: /modifier/i }));
    const textarea = screen.getByLabelText('Commentaire');
    await user.clear(textarea);
    await user.type(textarea, 'Nouveau commentaire');
    await user.click(screen.getByRole('button', { name: /enregistrer/i }));

    expect(onChange).toHaveBeenCalledWith(expect.objectContaining({ commentaire: 'Nouveau commentaire' }));
  });

  it('revient en mode lecture après un enregistrement', async () => {
    const user = userEvent.setup();
    renderAODetail(makeAO());

    await user.click(screen.getByRole('button', { name: /modifier/i }));
    await user.click(screen.getByRole('button', { name: /enregistrer/i }));

    expect(screen.getByLabelText('Commentaire')).toBeDisabled();
    expect(screen.getByRole('button', { name: /modifier/i })).toBeInTheDocument();
  });

  it("n'appelle pas onChange et restaure les valeurs d'origine quand on annule", async () => {
    const user = userEvent.setup();
    const { onChange } = renderAODetail(makeAO({ commentaire: 'Valeur initiale' }));

    await user.click(screen.getByRole('button', { name: /modifier/i }));
    const textarea = screen.getByLabelText('Commentaire');
    await user.clear(textarea);
    await user.type(textarea, 'Valeur modifiée');
    await user.click(screen.getByRole('button', { name: /annuler/i }));

    expect(onChange).not.toHaveBeenCalled();
    expect(screen.getByLabelText('Commentaire')).toHaveValue('Valeur initiale');
    expect(screen.getByLabelText('Commentaire')).toBeDisabled();
  });

  it('affiche la modale de confirmation quand on clique sur "Supprimer cet AO"', async () => {
    const user = userEvent.setup();
    renderAODetail(makeAO({ reference: 'AO-042' }));

    await user.click(screen.getByRole('button', { name: /supprimer cet ao/i }));

    expect(screen.getByText('Supprimer cet appel d\'offre ?')).toBeInTheDocument();
    expect(screen.getByText(/AO-042 sera supprimé définitivement/)).toBeInTheDocument();
  });

  it("appelle onDelete avec l'id de l'AO et ferme la modale quand on confirme la suppression", async () => {
    const user = userEvent.setup();
    const { onDelete } = renderAODetail(makeAO({ id: '42' }));

    await user.click(screen.getByRole('button', { name: /supprimer cet ao/i }));
    await user.click(screen.getByRole('button', { name: 'Oui, supprimer' }));

    expect(onDelete).toHaveBeenCalledWith('42');
    expect(screen.queryByText('Supprimer cet appel d\'offre ?')).not.toBeInTheDocument();
  });
});
