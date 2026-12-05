import { createContext, useContext } from 'react';

// Navigation applicative légère (pas de react-router) : permet à un composant profond comme
// AODetail d'ouvrir la page Chat pré-rattachée à un AO sans faire transiter de props par
// AppelsOffres. La valeur par défaut est un no-op pour que les composants restent rendables
// hors provider (ex. tests unitaires isolés).
export interface NavigationContextValue {
  // Ouvre la page Chat sur une nouvelle conversation rattachée au tender fourni.
  readonly openChatWithTender: (tenderId: string) => void;
}

const NavigationContext = createContext<NavigationContextValue>({
  openChatWithTender: () => {},
});

export const NavigationProvider = NavigationContext.Provider;

export function useNavigation(): NavigationContextValue {
  return useContext(NavigationContext);
}
