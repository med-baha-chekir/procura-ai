import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import Sidebar from './Sidebar';

describe('Sidebar', () => {
  it('affiche les éléments de navigation', () => {
    render(<Sidebar activePage="appels-offres" onNavigate={vi.fn()} />);

    expect(screen.getByRole('button', { name: 'Chat' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: "Appels d'Offres" })).toBeInTheDocument();
  });

  it("appelle onNavigate avec l'id de la page cliquée", async () => {
    const user = userEvent.setup();
    const onNavigate = vi.fn();

    render(<Sidebar activePage="appels-offres" onNavigate={onNavigate} />);

    await user.click(screen.getByRole('button', { name: 'Chat' }));

    expect(onNavigate).toHaveBeenCalledWith('chat');
  });
});
