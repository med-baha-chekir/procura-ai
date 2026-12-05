import type { Page } from "@/types/navigation";
import { MessageSquare, FileText, Building2, LogOut } from "lucide-react";
import type { AuthUser } from "@/types/auth";
import type { ElementType } from "react";

interface SidebarProps {
  readonly activePage: Page;
  readonly onNavigate: (page: Page) => void;
  readonly user?: AuthUser | null;
  readonly onLogout?: () => void;
}

const NAV_ITEMS: { id: Page; label: string; icon: ElementType }[] = [
  { id: "chat", label: "Chat", icon: MessageSquare },
  { id: "appels-offres", label: "Appels d'Offres", icon: FileText },
];

export default function Sidebar({ activePage, onNavigate, user, onLogout }: SidebarProps) {
  return (
    <aside className="w-[280px] min-h-screen bg-primary-dark text-white flex flex-col px-4 py-6 flex-shrink-0">

      <div className="flex items-center gap-3 px-2 pb-6">
       <div className="w-9 h-9 rounded-md bg-white/10 flex items-center justify-center">
  <Building2 size={20} />
</div>

        <div>
          <div className="text-base font-bold leading-5">
            Gestion AO
          </div>
          <div className="text-xs text-white/65">
            Portail Entreprise
          </div>
        </div>
      </div>

      <nav className="flex flex-col gap-1">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;

          return (
            <button
              key={item.id}
              onClick={() => onNavigate(item.id)}
              className={`
                flex items-center gap-3 px-3 py-2 rounded-md text-left
                transition
                ${
                  activePage === item.id
                    ? "bg-white/15"
                    : "hover:bg-white/10"
                }
              `}
            >
              <Icon size={18} />
              <span>{item.label}</span>
            </button>
          );
        })}
      </nav>

      {user && (
        <div className="mt-auto pt-4 border-t border-white/10 flex items-center gap-2 px-2">
          <div className="min-w-0 flex-1">
            {user.full_name && (
              <div className="text-sm font-semibold truncate">{user.full_name}</div>
            )}
            <div className="text-xs text-white/65 truncate">{user.email}</div>
          </div>
          {onLogout && (
            <button
              type="button"
              onClick={onLogout}
              aria-label="Se déconnecter"
              title="Se déconnecter"
              className="p-2 rounded-md hover:bg-white/10 transition"
            >
              <LogOut size={18} />
            </button>
          )}
        </div>
      )}
    </aside>
  );
}