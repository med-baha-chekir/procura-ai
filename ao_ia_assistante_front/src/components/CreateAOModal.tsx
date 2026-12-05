import { useState } from 'react';

interface CreateAOModalProps {
  readonly onCancel: () => void;
  readonly onConfirm: (data: { title: string; description: string; comment: string }) => void;
}

export default function CreateAOModal({ onCancel, onConfirm }: CreateAOModalProps) {
  const [title,       setTitle]       = useState('');
  const [description, setDescription] = useState('');
  const [comment,     setComment]     = useState('');
  const [error,       setError]       = useState<string | null>(null);

  const handleSubmit = () => {
    if (title.trim().length < 3) {
      setError('Le titre doit contenir au moins 3 caractères.');
      return;
    }
    if (description.trim().length < 10) {
      setError('La description doit contenir au moins 10 caractères.');
      return;
    }
    setError(null);
    onConfirm({ title: title.trim(), description: description.trim(), comment: comment.trim() });
  };

  return (
    <div
      className="fixed inset-0 bg-[rgba(2,36,72,0.45)] flex items-center justify-center z-[1000]"
      style={{ animation: 'modal-fade-in 0.15s ease' }}
    >
      <button
        type="button"
        aria-label="Fermer"
        className="absolute inset-0 w-full h-full cursor-default"
        onClick={onCancel}
      />
      <div
        className="relative bg-surface rounded-lg px-7 pt-7 pb-6 w-[420px] max-w-[90vw] shadow-overlay"
        style={{ animation: 'modal-pop-in 0.18s ease' }}
      >
        <h3 className="text-base font-bold text-on-surface mb-4">Nouvel appel d'offre</h3>

        <div className="field">
          <label htmlFor="ao-create-title">Titre / Référence *</label>
          <input
            id="ao-create-title"
            type="text"
            placeholder="Ex: AO-2026-0042-FR"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            autoFocus
          />
        </div>

        <div className="field">
          <label htmlFor="ao-create-description">Description *</label>
          <textarea
            id="ao-create-description"
            rows={3}
            placeholder="Décrivez l'objet de cet appel d'offre (10 caractères minimum)..."
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
        </div>

        <div className="field">
          <label htmlFor="ao-create-comment">Commentaire</label>
          <textarea
            id="ao-create-comment"
            rows={2}
            placeholder="Commentaire optionnel..."
            value={comment}
            onChange={(e) => setComment(e.target.value)}
          />
        </div>

        {error && <p className="text-danger text-sm mb-2">{error}</p>}

        <div className="flex gap-2.5 justify-end mt-2">
          <button className="btn btn--secondary" onClick={onCancel}>Annuler</button>
          <button className="btn btn--success"   onClick={handleSubmit}>Créer l'AO</button>
        </div>
      </div>
    </div>
  );
}
