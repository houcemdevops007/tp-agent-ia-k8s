-- Une ligne par morceau de document : texte, vecteur sémantique et index plein texte.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS morceaux (
    id          bigserial PRIMARY KEY,
    source      text NOT NULL,              -- nom du fichier
    titre       text NOT NULL,              -- titre du document (ligne « # »)
    section     text NOT NULL,              -- titre de la section (ligne « ## »)
    contenu     text NOT NULL,
    empreinte   text NOT NULL UNIQUE,       -- sha256 du contenu : réindexer ne crée pas de doublon
    embedding   vector(%(dimensions)s) NOT NULL,
    tsv         tsvector GENERATED ALWAYS AS (
                  setweight(to_tsvector('french', titre || ' ' || section), 'A') ||
                  setweight(to_tsvector('french', contenu), 'B')) STORED
);

-- HNSW : recherche approchée des plus proches voisins, rapide même avec des millions de vecteurs
CREATE INDEX IF NOT EXISTS morceaux_embedding ON morceaux USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS morceaux_tsv ON morceaux USING gin (tsv);
CREATE INDEX IF NOT EXISTS morceaux_source ON morceaux (source);
