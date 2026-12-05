import { useEffect, useState } from 'react';
import type { AO, AOFile } from '@/types/ao';
import {
  fetchAOs, createAO, updateAO, deleteAO, uploadFile, deleteFileApi, formatFileSize,
} from '@/services/aoService';

export function updateAoInList(list: AO[], id: string, updater: (ao: AO) => AO): AO[] {
  return list.map((a) => (a.id === id ? updater(a) : a));
}

export function removeFichierFromAo(ao: AO, fileId: string): AO {
  return { ...ao, fichiers: ao.fichiers.filter((f) => f.id !== fileId) };
}

export function replaceFichierInAo(ao: AO, fileId: string, fichier: AOFile): AO {
  return { ...ao, fichiers: ao.fichiers.map((f) => (f.id === fileId ? fichier : f)) };
}

/**
 * Construit la ligne affichée pendant que le POST d'upload est en vol.
 * L'indexation RAG est faite dans la requête d'upload elle-même : tant qu'elle
 * n'a pas répondu, le traitement est en cours et le fichier n'a pas encore d'id serveur.
 */
export function fichierEnCoursEnvoi(file: File): AOFile {
  return {
    id:        `upload-${crypto.randomUUID()}`,
    nom:       file.name,
    type:      file.type || 'application/octet-stream',
    taille:    formatFileSize(file.size),
    dateAjout: new Date().toLocaleDateString('fr-FR'),
    status:    'pending',
    enCoursEnvoi: true,
  };
}

export interface UseAppelsOffresReturn {
  aos: AO[];
  selectedAO: AO | null;
  selectedId: string | null;
  loading: boolean;
  error: string | null;
  updateError: string | null;
  showCreateModal: boolean;
  selectAO: (id: string) => void;
  setShowCreateModal: (show: boolean) => void;
  handleUpdate: (updated: AO) => Promise<void>;
  handleCreateSubmit: (data: { title: string; description: string; comment: string }) => Promise<void>;
  handleDeleteAO: (id: string) => Promise<void>;
  handleUploadFile: (file: File) => Promise<void>;
  handleDeleteFile: (fileId: string) => Promise<void>;
}

export function useAppelsOffres(): UseAppelsOffresReturn {
  const [aos, setAos] = useState<AO[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [updateError, setUpdateError] = useState<string | null>(null);
  const [showCreateModal, setShowCreateModal] = useState(false);

  useEffect(() => {
    fetchAOs()
      .then((data) => {
        setAos(data);
        setSelectedId(data[0]?.id ?? null);
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoading(false));
  }, []);

  const selectedAO = aos.find((a) => a.id === selectedId) ?? null;

  const selectAO = (id: string) => {
    setUpdateError(null);
    setSelectedId(id);
  };

  const handleUpdate = async (updated: AO) => {
    const previous = aos.find((a) => a.id === updated.id) ?? null;
    setUpdateError(null);
    setAos((prev) => updateAoInList(prev, updated.id, () => updated));
    try {
      const saved = await updateAO(updated);
      setAos((prev) => updateAoInList(prev, saved.id, () => saved));
    } catch (err) {
      if (previous) {
        setAos((prev) => updateAoInList(prev, updated.id, () => previous));
      }
      setUpdateError(err instanceof Error ? err.message : "Erreur lors de la mise à jour de l'AO");
      console.error(err);
    }
  };

  const handleCreateSubmit = async (data: { title: string; description: string; comment: string }) => {
    const newAO = await createAO(data);
    setAos((prev) => [newAO, ...prev]);
    setUpdateError(null);
    setSelectedId(newAO.id);
    setShowCreateModal(false);
  };

  const handleDeleteAO = async (id: string) => {
    try {
      await deleteAO(id);
      setAos((prev) => prev.filter((a) => a.id !== id));
      if (selectedId === id) {
        setUpdateError(null);
        setSelectedId(null);
      }
    } catch (err) {
      console.error(err);
    }
  };

  const handleUploadFile = async (file: File) => {
    if (!selectedAO) return;
    // Figé ici : l'utilisateur peut changer d'AO sélectionné pendant l'upload.
    const tenderId = selectedAO.id;
    const optimiste = fichierEnCoursEnvoi(file);
    setAos((prev) =>
      updateAoInList(prev, tenderId, (a) => ({ ...a, fichiers: [...a.fichiers, optimiste] }))
    );
    try {
      const newFile = await uploadFile(tenderId, file);
      setAos((prev) =>
        updateAoInList(prev, tenderId, (a) => replaceFichierInAo(a, optimiste.id, newFile))
      );
    } catch (err) {
      setAos((prev) => updateAoInList(prev, tenderId, (a) => removeFichierFromAo(a, optimiste.id)));
      console.error(err);
      alert("Erreur lors de l'upload du fichier.");
    }
  };

  const handleDeleteFile = async (fileId: string) => {
    if (!selectedAO) return;
    try {
      await deleteFileApi(selectedAO.id, fileId);
      setAos((prev) =>
        updateAoInList(prev, selectedAO.id, (a) => removeFichierFromAo(a, fileId))
      );
    } catch (err) {
      console.error(err);
    }
  };

  return {
    aos,
    selectedAO,
    selectedId,
    loading,
    error,
    updateError,
    showCreateModal,
    selectAO,
    setShowCreateModal,
    handleUpdate,
    handleCreateSubmit,
    handleDeleteAO,
    handleUploadFile,
    handleDeleteFile,
  };
}