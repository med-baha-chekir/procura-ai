import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import CreateAOModal from './CreateAOModal';

function renderModal() {
  const onCancel = vi.fn();
  const onConfirm = vi.fn();
  render(<CreateAOModal onCancel={onCancel} onConfirm={onConfirm} />);
  return { onCancel, onConfirm };
}

describe('CreateAOModal', () => {
  it('affiche tous les champs du formulaire de création', () => {
    renderModal();

    expect(screen.getByLabelText(/titre \/ référence/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/^description/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/commentaire/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /créer l'ao/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /annuler/i })).toBeInTheDocument();
  });

  it('affiche une erreur et ne soumet pas si le titre fait moins de 3 caractères', async () => {
    const user = userEvent.setup();
    const { onConfirm } = renderModal();

    await user.type(screen.getByLabelText(/titre \/ référence/i), 'AB');
    await user.type(screen.getByLabelText(/^description/i), 'Une description suffisamment longue');
    await user.click(screen.getByRole('button', { name: /créer l'ao/i }));

    expect(screen.getByText('Le titre doit contenir au moins 3 caractères.')).toBeInTheDocument();
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it('affiche une erreur et ne soumet pas si la description fait moins de 10 caractères', async () => {
    const user = userEvent.setup();
    const { onConfirm } = renderModal();

    await user.type(screen.getByLabelText(/titre \/ référence/i), 'AO-2026-0042');
    await user.type(screen.getByLabelText(/^description/i), 'Courte');
    await user.click(screen.getByRole('button', { name: /créer l'ao/i }));

    expect(screen.getByText('La description doit contenir au moins 10 caractères.')).toBeInTheDocument();
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it("appelle onConfirm avec les données nettoyées des espaces quand le formulaire est valide", async () => {
    const user = userEvent.setup();
    const { onConfirm } = renderModal();

    await user.type(screen.getByLabelText(/titre \/ référence/i), '  AO-2026-0042  ');
    await user.type(screen.getByLabelText(/^description/i), '  Une description suffisamment longue  ');
    await user.type(screen.getByLabelText(/commentaire/i), '  Un commentaire  ');
    await user.click(screen.getByRole('button', { name: /créer l'ao/i }));

    expect(onConfirm).toHaveBeenCalledWith({
      title: 'AO-2026-0042',
      description: 'Une description suffisamment longue',
      comment: 'Un commentaire',
    });
  });

  it('appelle onCancel quand on clique sur "Annuler"', async () => {
    const user = userEvent.setup();
    const { onCancel, onConfirm } = renderModal();

    await user.click(screen.getByRole('button', { name: /annuler/i }));

    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(onConfirm).not.toHaveBeenCalled();
  });
});
