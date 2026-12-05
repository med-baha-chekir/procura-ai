import { useRef } from 'react';
import AOList from '@/components/AOList';
import AODetail from '@/components/AODetail';
import CreateAOModal from '@/components/CreateAOModal';
import { useAppelsOffres } from '@/hooks/useAppelsOffres';

export default function AppelsOffres() {
  const {
    aos, selectedAO, selectedId, loading, error, updateError,
    showCreateModal, selectAO, setShowCreateModal,
    handleUpdate, handleCreateSubmit, handleDeleteAO,
    handleUploadFile, handleDeleteFile,
  } = useAppelsOffres();

  const fileInputRef = useRef<HTMLInputElement>(null);

  const handleAddFile = () => {
    if (!selectedAO) return;
    fileInputRef.current?.click();
  };

  const handleFileSelected = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) await handleUploadFile(file);
    e.target.value = '';
  };

  if (loading) {
    return (
      <div className="flex-1 flex items-center justify-center text-outline">
        Chargement des AO...
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex-1 flex items-center justify-center text-danger font-medium">
        Erreur : {error}
      </div>
    );
  }

  return (
    <div className="flex flex-1 min-w-0 h-full">
      <AOList
        aos={aos}
        selectedId={selectedId}
        onSelect={selectAO}
        onCreate={() => setShowCreateModal(true)}
      />
      <AODetail
        ao={selectedAO}
        updateError={updateError}
        onChange={handleUpdate}
        onDelete={handleDeleteAO}
        onAddFile={handleAddFile}
        onDeleteFile={handleDeleteFile}
      />
      {showCreateModal && (
        <CreateAOModal
          onCancel={() => setShowCreateModal(false)}
          onConfirm={handleCreateSubmit}
        />
      )}
      <input
  ref={fileInputRef}
  type="file"
  accept=".pdf,.doc,.docx"
  className="hidden"
  onChange={handleFileSelected}
/>
    </div>
  );
}