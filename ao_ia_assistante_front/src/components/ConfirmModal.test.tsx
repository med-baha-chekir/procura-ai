import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import ConfirmModal from './ConfirmModal';

describe('ConfirmModal', () => {
  it('affiche le titre et le message reçus en props', () => {
    render(
      <ConfirmModal
        title="Supprimer cet AO ?"
        message="Cette action est irréversible."
        onConfirm={vi.fn()}
        onCancel={vi.fn()}
      />,
    );

    expect(screen.getByText('Supprimer cet AO ?')).toBeInTheDocument();
    expect(screen.getByText('Cette action est irréversible.')).toBeInTheDocument();
  });

  it('utilise les libellés par défaut "Confirmer" et "Annuler" quand aucun libellé personnalisé n\'est fourni', () => {
    render(<ConfirmModal title="Titre" message="Message" onConfirm={vi.fn()} onCancel={vi.fn()} />);

    expect(screen.getByRole('button', { name: 'Confirmer' })).toBeInTheDocument();
    expect(screen.getByText('Annuler')).toBeInTheDocument();
  });

  it('appelle onConfirm quand on clique sur le bouton de confirmation', async () => {
    const user = userEvent.setup();
    const onConfirm = vi.fn();
    const onCancel = vi.fn();

    render(
      <ConfirmModal
        title="Titre"
        message="Message"
        confirmLabel="Oui, supprimer"
        onConfirm={onConfirm}
        onCancel={onCancel}
      />,
    );

    await user.click(screen.getByRole('button', { name: 'Oui, supprimer' }));

    expect(onConfirm).toHaveBeenCalledTimes(1);
    expect(onCancel).not.toHaveBeenCalled();
  });

  it("appelle onCancel sans appeler onConfirm quand on clique sur le bouton d'annulation", async () => {
    const user = userEvent.setup();
    const onConfirm = vi.fn();
    const onCancel = vi.fn();

    render(<ConfirmModal title="Titre" message="Message" onConfirm={onConfirm} onCancel={onCancel} />);

    await user.click(screen.getByText('Annuler'));

    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(onConfirm).not.toHaveBeenCalled();
  });
});
