import { useState } from 'react';
import { FileText, ChevronDown, ChevronUp, Download } from 'lucide-react';
import type { ResultCardData } from '@/components/resultCardMapping';
import { authFetch } from '@/services/authService';

const BACKEND_URL = '/api';

function scoreColor(score: number): string {
  if (score >= 70) return 'bg-emerald-100 text-emerald-700';
  if (score >= 40) return 'bg-amber-100 text-amber-700';
  return 'bg-gray-100 text-gray-500';
}

interface ResultCardProps {
  readonly result: ResultCardData;
  readonly fullContent: string;
}

export default function ResultCard({ result, fullContent }: ResultCardProps) {
  const [expanded, setExpanded] = useState(false);
  const [downloading, setDownloading] = useState(false);

  const canDownload = Boolean(result.tenderId && result.documentId);

  const handleDownload = async () => {
    if (!result.tenderId || !result.documentId || downloading) return;
    setDownloading(true);

    try {
      const res = await authFetch(
        `${BACKEND_URL}/tenders/${result.tenderId}/files/${result.documentId}/download-url`,
      );
      if (!res.ok) throw new Error(`Erreur API: ${res.status}`);

      const data: { url: string } = await res.json();
      window.open(data.url, '_blank');
    } catch (err) {
      console.error('[Procura AI] Échec de la récupération du lien de téléchargement :', err);
    } finally {
      setDownloading(false);
    }
  };

  return (
    <div className="border border-gray-200 bg-white rounded-lg px-3 py-2.5 hover:shadow-sm transition-shadow">
      <div className="flex items-start justify-between gap-2">
        <div className="flex flex-col min-w-0 gap-0.5">
          {result.title && (
            <h3 className="text-sm font-semibold text-primary-dark truncate">{result.title}</h3>
          )}
          <div className="flex items-center gap-1.5 min-w-0">
            <FileText size={12} className="text-gray-400 flex-shrink-0" />
            <span className="text-xs text-gray-500 truncate">{result.client}</span>
          </div>
        </div>
        <span
          className={`text-[10px] font-bold px-2 py-0.5 rounded flex-shrink-0 ${scoreColor(result.score)}`}
        >
          {result.score}% pertinence
        </span>
      </div>

      {!expanded && <p className="text-xs text-gray-500 mt-1.5 leading-relaxed">{result.excerpt}</p>}

      {expanded && (
        <pre className="text-xs text-gray-600 mt-1.5 whitespace-pre-wrap font-sans bg-gray-50 rounded p-2 max-h-64 overflow-y-auto">
          {fullContent}
        </pre>
      )}

      <div className="flex items-center gap-3 mt-1.5">
        <button
          onClick={() => setExpanded((v) => !v)}
          className="flex items-center gap-1 text-[11px] text-primary-dark font-medium hover:underline"
        >
          {expanded ? (
            <>Réduire <ChevronUp size={12} /></>
          ) : (
            <>Voir l'extrait complet <ChevronDown size={12} /></>
          )}
        </button>

        {canDownload && (
          <button
            onClick={handleDownload}
            disabled={downloading}
            className="flex items-center gap-1 text-[11px] text-primary-dark font-medium hover:underline disabled:opacity-50"
          >
            {downloading ? 'Génération du lien...' : (
              <>Télécharger le fichier <Download size={12} /></>
            )}
          </button>
        )}
      </div>
    </div>
  );
}
