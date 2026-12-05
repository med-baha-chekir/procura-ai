import {
  FileText, File as FileIcon, Download, Trash2, LoaderCircle, CircleCheck, TriangleAlert,
  type LucideIcon,
} from 'lucide-react';
import type { AOFile, AOFileStatus } from '@/types/ao';
import { formatFileType, getFileDownloadUrl } from '@/services/aoService';

interface FilesTableProps {
  readonly tenderId: string;
  readonly files: AOFile[];
  readonly onDelete: (fileId: string) => void;
}

const HEADERS = ['Nom du fichier', 'Type', 'Taille', "Date d'ajout", 'Statut', 'Actions'];

interface StatutIndexation {
  readonly badgeClass: string;
  readonly Icon: LucideIcon;
  readonly iconClass?: string;
  readonly label: string;
  readonly title: string;
}

const STATUT_INDEXATION: Record<AOFileStatus, StatutIndexation> = {
  pending: {
    badgeClass: 'badge--pending',
    Icon:       LoaderCircle,
    iconClass:  'animate-spin',
    label:      'Indexation en cours...',
    title:      "L'indexation du document est en cours. La recherche ne le trouvera pas tant qu'elle n'est pas terminée.",
  },
  indexed: {
    badgeClass: 'badge--indexed',
    Icon:       CircleCheck,
    label:      'Indexé',
    title:      'Le document est indexé : la recherche peut le trouver.',
  },
  index_failed: {
    badgeClass: 'badge--index-failed',
    Icon:       TriangleAlert,
    label:      'Indexation échouée',
    title:      "L'indexation de ce document a échoué : il reste consultable et téléchargeable, mais la recherche ne le trouvera pas.",
  },
};

function iconFor(nom: string) {
  const ext = nom.split('.').pop()?.toLowerCase() ?? '';
  if (ext === 'pdf')                    return <FileText size={20} color="#dc2626" />;
  if (ext === 'doc' || ext === 'docx')  return <FileText size={20} color="#2563eb" />;
  return <FileIcon size={20} color="#6b7280" />;
}

function IndexationBadge({ status }: { readonly status: AOFileStatus }) {
  const statut = STATUT_INDEXATION[status] as StatutIndexation | undefined;
  if (!statut) return null;

  const { badgeClass, Icon, iconClass, label, title } = statut;
  return (
    <span className={`badge ${badgeClass} gap-1.5`} title={title}>
      <Icon size={13} className={iconClass} aria-hidden="true" />
      {label}
    </span>
  );
}

export default function FilesTable({ tenderId, files, onDelete }: FilesTableProps) {
  const handleDownload = async (f: AOFile) => {
    try {
      const url = await getFileDownloadUrl(tenderId, f.id);
      const a = document.createElement('a');
      a.href = url;
      a.download = f.nom;
      document.body.appendChild(a);
      a.click();
      a.remove();
    } catch (err) {
      console.error(err);
      alert('Impossible de télécharger ce fichier.');
    }
  };

  if (files.length === 0) {
    return (
      <div className="py-6 text-center text-outline text-sm">
        Aucun fichier associé à cet AO.
      </div>
    );
  }

  return (
    // @container : la colonne « Type » n'apparaît que si la carte est assez large (≥ 42rem) ;
    // en dessous, l'icône colorée (PDF rouge / Word bleu) et l'info-bulle du nom suffisent.
    <div className="@container overflow-x-auto">
    <table className="w-full border-collapse">
      <thead>
        <tr>
          {HEADERS.map((h) => (
            <th
              key={h}
              className={`text-left text-xs font-semibold tracking-[0.03em] uppercase text-outline py-2.5 px-2 border-b border-border align-bottom ${h === 'Type' ? 'hidden @2xl:table-cell' : ''}`}
            >
              {h}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {files.map((f) => (
          <tr key={f.id} className="hover:bg-surface-hover">
            <td className="py-3.5 px-2 border-b border-border">
              <div
                className="flex items-center gap-2 font-medium text-primary-dark text-sm min-w-[9rem]"
                title={`${f.nom} — ${formatFileType(f.type, f.nom)}`}
              >
                <span className="inline-flex items-center flex-shrink-0">{iconFor(f.nom)}</span>
                <span className="[overflow-wrap:anywhere]">{f.nom}</span>
              </div>
            </td>
            <td className="hidden @2xl:table-cell py-3.5 px-2 border-b border-border text-sm text-on-surface whitespace-nowrap" title={f.type}>
              {formatFileType(f.type, f.nom)}
            </td>
            <td className="py-3.5 px-2 border-b border-border text-sm text-on-surface whitespace-nowrap">{f.taille}</td>
            <td className="py-3.5 px-2 border-b border-border text-sm text-on-surface whitespace-nowrap">{f.dateAjout}</td>
            <td className="py-3.5 px-2 border-b border-border whitespace-nowrap">
              <IndexationBadge status={f.status} />
            </td>
            <td className="py-3.5 px-2 border-b border-border">
              <div className="flex gap-2">
                <button
                  className="icon-btn"
                  title={f.enCoursEnvoi ? "Disponible une fois l'envoi terminé" : 'Télécharger'}
                  disabled={f.enCoursEnvoi}
                  onClick={() => handleDownload(f)}
                >
                  <Download size={16} />
                </button>
                <button
                  className="icon-btn icon-btn--danger"
                  title={f.enCoursEnvoi ? "Disponible une fois l'envoi terminé" : 'Supprimer'}
                  disabled={f.enCoursEnvoi}
                  onClick={() => onDelete(f.id)}
                >
                  <Trash2 size={16} />
                </button>
              </div>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
    </div>
  );
}