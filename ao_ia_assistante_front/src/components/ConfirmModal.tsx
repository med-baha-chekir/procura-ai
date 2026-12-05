import { TriangleAlert } from "lucide-react";

interface ConfirmModalProps {
  readonly title: string;
  readonly message: string;
  readonly confirmLabel?: string;
  readonly cancelLabel?: string;
  readonly onConfirm: () => void;
  readonly onCancel: () => void;
}

export default function ConfirmModal({
  title,
  message,
  confirmLabel = 'Confirmer',
  cancelLabel  = 'Annuler',
  onConfirm,
  onCancel,
}: ConfirmModalProps) {
  return (
    <div
      className="fixed inset-0 bg-[rgba(2,36,72,0.45)] flex items-center justify-center z-[1000]"
      style={{ animation: 'modal-fade-in 0.15s ease' }}
    >
      <button
        type="button"
        aria-label={cancelLabel}
        className="absolute inset-0 w-full h-full cursor-default"
        onClick={onCancel}
      />
      <div
        className="relative bg-surface rounded-lg p-7 w-[360px] max-w-[90vw] shadow-overlay text-center"
        style={{ animation: 'modal-pop-in 0.18s ease' }}
      >
       <div className="w-11 h-11 mx-auto mb-4 rounded-full bg-[rgba(186,26,26,0.1)] text-[#ba1a1a] flex items-center justify-center">
  <TriangleAlert size={22} />
</div>
        <h3 className="text-base font-bold text-on-surface m-0 mb-2">{title}</h3>
        <p className="text-sm text-on-surface-variant leading-relaxed mb-6">{message}</p>
        <div className="flex gap-2.5 justify-center">
          <button className="btn btn--secondary flex-1 justify-center" onClick={onCancel}>
            {cancelLabel}
          </button>
          <button className="btn btn--danger flex-1 justify-center" onClick={onConfirm}>
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
