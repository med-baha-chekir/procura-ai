import { useState } from 'react';
import type { AO, AOStatut } from '@/types/ao';
import FilesTable from '@/components/FilesTable';
import ConfirmModal from '@/components/ConfirmModal';
import { Trash2, Pencil, X, Save, FilePlus, MessageSquare } from 'lucide-react';
import { useNavigation } from '@/context/NavigationContext';

interface AODetailProps {
  readonly ao: AO | null;
  readonly updateError: string | null;
  readonly onChange: (updated: AO) => void;
  readonly onDelete: (id: string) => void;
  readonly onAddFile: () => void;
  readonly onDeleteFile: (fileId: string) => void;
}

const STATUTS: AOStatut[] = ['Actif', 'En cours', 'Archivé'];

export default function AODetail({ ao, updateError, onChange, onDelete, onAddFile, onDeleteFile }: AODetailProps) {
  const [isEditing, setIsEditing] = useState(false);
  const [draft, setDraft] = useState<AO | null>(null);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const { openChatWithTender } = useNavigation();

  if (!ao) {
    return (
      <div className="flex-1 flex items-center justify-center text-outline text-sm">
        Sélectionnez un appel d'offre pour voir le détail.
      </div>
    );
  }

  const current = isEditing && draft ? draft : ao;

  const startEdit  = () => { 
    setDraft(ao);
    setIsEditing(true); 
  };
  
  const cancelEdit = () => { 
    setDraft(null);
     setIsEditing(false);
  };

  const saveEdit   = () => { 
    if (draft) {
      onChange(draft);
    }
      setDraft(null); 
      setIsEditing(false); 
  };

  const update = (patch: Partial<AO>) => {
    if (!isEditing) return;
    setDraft((prev) => (prev ? { ...prev, ...patch } : prev));
  };

  return (
    <div className="flex-1 min-w-0 px-8 py-6 overflow-y-auto">

      {/* Fil d'Ariane + accès au chat rattaché à cet AO */}
      <div className="mb-4 flex items-center justify-between gap-4">
        <span className="text-[13px] font-semibold text-on-surface-variant tracking-[0.02em] min-w-0 break-words">
          # {current.reference}
        </span>
        <button
          className="btn btn--primary flex items-center gap-2 flex-shrink-0"
          onClick={() => openChatWithTender(ao.id)}
        >
          <MessageSquare size={16} />
          Discuter de cet AO
        </button>
      </div>

      {updateError && (
        <p role="alert" className="text-danger text-sm mb-4">
          Erreur : {updateError}
        </p>
      )}

      {/* Informations générales */}
      <section className="bg-surface border border-border rounded-lg p-6 mb-6 shadow-surface">
        <div className="flex items-center justify-between mb-4">
  <h3 className="text-xl font-semibold text-primary-dark m-0">
    Informations générales
  </h3>

  {isEditing ? (
    <div className="flex gap-2">
      <button
        className="btn btn--secondary flex items-center gap-2"
        onClick={cancelEdit}
      >
        <X size={16} />
        Annuler
      </button>

      <button
        className="btn btn--success flex items-center gap-2"
        onClick={saveEdit}
      >
        <Save size={16} />
        Enregistrer
      </button>
    </div>
  ) : (
    <button
      className="btn btn--primary flex items-center gap-2"
      onClick={startEdit}
    >
      <Pencil size={16} />
      Modifier
    </button>
  )}
</div>

        <div className="field">
          <label htmlFor="ao-statut">Statut</label>
          <select
            id="ao-statut"
            value={current.statut}
            disabled={!isEditing}
            onChange={(e) => update({ statut: e.target.value as AOStatut })}
          >
            {STATUTS.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </div>

        <div className="field">
          <label htmlFor="ao-commentaire">Commentaire</label>
          <textarea
            id="ao-commentaire"
            rows={4}
            placeholder="Ajouter un commentaire sur cet AO..."
            value={current.commentaire}
            disabled={!isEditing}
            onChange={(e) => update({ commentaire: e.target.value })}
          />
        </div>
      </section>

      {/* Fichiers */}
      <section className="bg-surface border border-border rounded-lg p-6 mb-6 shadow-surface">
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-xl font-semibold text-primary-dark m-0">Fichiers associés</h3>
          <button
  className="btn btn--primary flex items-center gap-2"
  onClick={onAddFile}
>
  <FilePlus  size={16} />
  Ajouter
</button>
        </div>
        <FilesTable tenderId={ao.id} files={ao.fichiers} onDelete={onDeleteFile} />
      </section>

      {/* Zone de danger */}
      <div className="flex justify-end pt-2">
  <button className="btn btn--danger" onClick={() => setConfirmingDelete(true)}>
    <Trash2 size={16} className="mr-1.5 inline" />
    Supprimer cet AO
  </button>
</div>

      {confirmingDelete && (
        <ConfirmModal
          title="Supprimer cet appel d'offre ?"
          message={`L'AO ${ao.reference} sera supprimé définitivement. Cette action est irréversible.`}
          confirmLabel="Oui, supprimer"
          cancelLabel="Annuler"
          onCancel={() => setConfirmingDelete(false)}
          onConfirm={() => { setConfirmingDelete(false); onDelete(ao.id); }}
        />
      )}
    </div>
  );
}
