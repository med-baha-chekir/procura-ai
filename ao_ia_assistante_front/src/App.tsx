import { useCallback, useState } from 'react';
import Sidebar from '@/components/Sidebar';
import AppelsOffres from '@/pages/AppelsOffres';
import type { Page } from '@/types/navigation';
import Chat from '@/pages/Chat';
import { NavigationProvider } from '@/context/NavigationContext';
import { useAuth } from '@/context/AuthContext';
import Login from '@/pages/Login';

export default function App() {
  const { user, checking, logout } = useAuth();
  const [activePage, setActivePage] = useState<Page>('chat');

  // Contexte de chat rattaché à un AO.
  // Le token force une nouvelle conversation à chaque ouverture
  // depuis "Discuter de cet AO".
  const [chatTender, setChatTender] = useState<{
    id: string;
    token: number;
  } | null>(null);

  const openChatWithTender = useCallback((tenderId: string) => {
    setChatTender({
      id: tenderId,
      token: Date.now(),
    });
    setActivePage('chat');
  }, []);

  // Vérification d'un jeton déjà stocké : on évite un flash de l'écran de connexion.
  if (checking) {
    return (
      <div className="min-h-screen flex items-center justify-center text-sm text-on-surface-variant">
        Chargement…
      </div>
    );
  }

  if (!user) return <Login />;

  return (
    <NavigationProvider value={{ openChatWithTender }}>
      <div className="flex h-screen">
        <Sidebar
          activePage={activePage}
          onNavigate={setActivePage}
          user={user}
          onLogout={logout}
        />

        <div
          className={
            activePage === 'appels-offres'
              ? 'flex flex-1 min-h-0 overflow-hidden'
              : 'hidden'
          }
        >
          <AppelsOffres />
        </div>

        <div
          className={
            activePage === 'chat'
              ? 'flex flex-1 min-h-0 overflow-hidden'
              : 'hidden'
          }
        >
          <Chat
            key={chatTender?.token ?? 'global'}
            tenderId={chatTender?.id}
          />
        </div>
      </div>
    </NavigationProvider>
  );
}