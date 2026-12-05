export type AOStatut = 'Actif' | 'En cours' | 'Archivé';

export type AOFileStatus = 'pending' | 'indexed' | 'index_failed';

export interface AOFile {
  id: string;
  nom: string;
  type: string;
  taille: string;
  dateAjout: string;
  status: AOFileStatus;
  url?: string;
  // Ligne optimiste : le POST d'upload est encore en vol, le fichier n'existe pas
  // encore côté serveur et son id est local (aucune action serveur possible dessus).
  enCoursEnvoi?: boolean;
}

export interface AO {
  id: string;
  reference: string;
  statut: AOStatut;
  commentaire: string;
  fichiers: AOFile[];
}


export interface BackendTender {
  id: string;
  title: string;
  description: string;
  status: 'actif' | 'en_cours' | 'acheve';
  comment: string | null;
  files?: BackendTenderFile[];
}

export interface BackendTenderFile {
  id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  status: AOFileStatus;
}
