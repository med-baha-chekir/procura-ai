import type { AO, AOFile, BackendTender, BackendTenderFile } from '@/types/ao';
import { authFetch } from '@/services/authService';

const API_URL = '/api';

const statutBackendToFrontend: Record<BackendTender['status'], AO['statut']> = {
  actif:    'Actif',
  en_cours: 'En cours',
  acheve:   'Archivé',
};

const statutFrontendToBackend: Record<AO['statut'], BackendTender['status']> = {
  Actif:      'actif',
  'En cours': 'en_cours',
  Archivé:    'acheve',
};

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

// Libellés courts pour les types MIME : le type complet d'un .docx
// (application/vnd.openxmlformats-officedocument.wordprocessingml.document) est trop long pour
// une colonne de tableau et faisait déborder tout le panneau de détail.
const TYPE_LABELS: Record<string, string> = {
  'application/pdf': 'PDF',
  'application/msword': 'Word (DOC)',
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document': 'Word (DOCX)',
  'text/plain': 'Texte',
};

export function formatFileType(mimeType: string, nom: string): string {
  const label = TYPE_LABELS[mimeType.toLowerCase()];
  if (label) return label;
  const ext = nom.includes('.') ? nom.split('.').pop()?.toUpperCase() : undefined;
  return ext || mimeType || 'Inconnu';
}

export function mapBackendFile(f: BackendTenderFile): AOFile {
  return {
    id: f.id,
    nom: f.filename,
    type: f.content_type,
    taille: formatFileSize(f.size_bytes),
    dateAjout: new Date().toLocaleDateString('fr-FR'),
    status: f.status,
  };
}

export function mapTenderToAO(tender: BackendTender): AO {
  return {
    id:          tender.id,
    reference:   tender.title,
    statut:      statutBackendToFrontend[tender.status] ?? 'En cours',
    commentaire: tender.comment ?? '',
    fichiers:    (tender.files ?? []).map(mapBackendFile),
  };
}

// --- Tenders ---

export async function fetchAOs(): Promise<AO[]> {
  const res = await authFetch(`${API_URL}/tenders/`);
  if (!res.ok) throw new Error('Erreur lors du chargement des AO');
  const data: BackendTender[] = await res.json();
  return data.map(mapTenderToAO);
}

export async function createAO(
  data: { title: string; description: string; comment: string },
): Promise<AO> {
  const res = await authFetch(`${API_URL}/tenders/`, {
    method:  'POST',
    headers: { 'Content-Type': 'application/json' },
    body:    JSON.stringify({
      title:       data.title,
      description: data.description,
      comment:     data.comment || undefined,
    }),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => null) as { detail?: unknown } | null;
    throw new Error(
      body?.detail ? JSON.stringify(body.detail) : "Erreur lors de la création de l'AO",
    );
  }
  return mapTenderToAO(await res.json() as BackendTender);
}

export async function updateAO(ao: AO): Promise<AO> {
  const res = await authFetch(`${API_URL}/tenders/${ao.id}`, {
    method:  'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body:    JSON.stringify({
      title:   ao.reference,
      comment: ao.commentaire,
      status:  statutFrontendToBackend[ao.statut],
    }),
  });
  if (!res.ok) throw new Error("Erreur lors de la mise à jour de l'AO");
  return mapTenderToAO(await res.json() as BackendTender);
}

export async function deleteAO(id: string): Promise<void> {
  const res = await authFetch(`${API_URL}/tenders/${id}`, { method: 'DELETE' });
  if (!res.ok) throw new Error("Erreur lors de la suppression de l'AO");
}

// --- Fichiers ---

export async function uploadFile(tenderId: string, file: File): Promise<AOFile> {
  const formData = new FormData();
  formData.append('file', file);

  const res = await authFetch(`${API_URL}/tenders/${tenderId}/files`, {
    method: 'POST',
    body: formData,
  });
  if (!res.ok) throw new Error("Erreur lors de l'upload du fichier");
  return mapBackendFile(await res.json());
}

export async function deleteFileApi(tenderId: string, fileId: string): Promise<void> {
  const res = await authFetch(`${API_URL}/tenders/${tenderId}/files/${fileId}`, { method: 'DELETE' });
  if (!res.ok) throw new Error('Erreur lors de la suppression du fichier');
}

export async function getFileDownloadUrl(tenderId: string, fileId: string): Promise<string> {
  const res = await authFetch(`${API_URL}/tenders/${tenderId}/files/${fileId}/download-url`);
  if (!res.ok) throw new Error('Erreur lors de la récupération du lien de téléchargement');
  const data: { url: string } = await res.json();
  return data.url;
}