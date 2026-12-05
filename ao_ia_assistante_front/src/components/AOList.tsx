import { useState } from 'react';
import type { AO } from '@/types/ao';
import { Search, Plus } from 'lucide-react';

interface AOListProps {
  readonly aos: AO[];
  readonly selectedId: string | null;
  readonly onSelect: (id: string) => void;
  readonly onCreate: () => void;
}

const STATUT_CLASS: Record<string, string> = {
  Actif:      'badge--actif',
  'En cours': 'badge--en-cours',
  Archivé:    'badge--archive',
};

export default function AOList({ aos, selectedId, onSelect, onCreate }: AOListProps) {
  const [search, setSearch] = useState('');

  const filtered = aos.filter(
    (ao) =>
      ao.reference.toLowerCase().includes(search.toLowerCase()) ||
      ao.commentaire.toLowerCase().includes(search.toLowerCase()),
  );

  return (
    <div className="w-[380px] flex-shrink-0 border-r border-border bg-background flex flex-col h-full">

      {/* En-tête */}
      <div className="flex items-center justify-between px-6 pt-6 pb-4">
        <h2 className="text-xl font-bold text-on-surface m-0">Appels d'Offre</h2>
        <button
  className="btn btn--success flex items-center gap-2"
  onClick={onCreate}
>
  <Plus size={18} />
  Nouvel AO
</button>
      </div>

      {/* Recherche */}
      <div className="relative px-6 pb-4">
  <Search size={16} className="absolute left-9 top-[11px] text-outline pointer-events-none" />
  <input
    type="text"
    placeholder="Rechercher un AO..."
    value={search}
    onChange={(e) => setSearch(e.target.value)}
    className="w-full py-[10px] pl-9 pr-3 border border-[#c4c6cf] rounded-md text-sm bg-surface focus:outline-none focus:border-primary-dark focus:shadow-[0_0_0_2px_rgba(2,36,72,0.15)]"
  />
</div>

      {/* Liste */}
      <div className="flex-1 overflow-y-auto px-4 pb-4 flex flex-col gap-3">
        {filtered.map((ao) => (
          <button
            key={ao.id}
            onClick={() => onSelect(ao.id)}
            className={[
              'block w-full text-left border rounded-lg p-4 cursor-pointer transition-[border-color,box-shadow] duration-150',
              selectedId === ao.id
                ? 'bg-[#eef3fb] border-primary-dark shadow-surface'
                : 'bg-surface border-border hover:border-primary-light hover:shadow-surface',
            ].join(' ')}
          >
            <div className="text-[15px] font-bold text-primary-dark mb-1">{ao.reference}</div>
            <div className="text-[13px] text-on-surface-variant leading-[1.4] mb-3 line-clamp-2">
              {ao.commentaire || 'Aucun commentaire.'}
            </div>
            <div className="flex items-center justify-between">
              <span className={`badge ${STATUT_CLASS[ao.statut] ?? ''}`}>{ao.statut}</span>
              <span className="text-xs text-outline">{ao.fichiers.length} fichier(s)</span>
            </div>
          </button>
        ))}

        {filtered.length === 0 && (
          <div className="px-6 py-6 text-center text-outline text-sm">
            Aucun AO ne correspond à votre recherche.
          </div>
        )}
      </div>
    </div>
  );
}
