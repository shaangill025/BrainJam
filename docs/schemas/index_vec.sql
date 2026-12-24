-- OPTIONAL part of index.sqlite. Run only when a vector provider is configured. Needs sqlite-vec.
-- The dimension follows the model in index_meta. Deletes do not cascade from chunk.
CREATE VIRTUAL TABLE chunk_vec USING vec0(chunk_id INTEGER PRIMARY KEY, embedding FLOAT[384] distance_metric=cosine);
