SELECT feedback_id, created_at, split
FROM iceberg.gold.correction_training_set
WHERE reviewer_id = 'late-drill';

SELECT
    (SELECT max(created_at) FROM iceberg.gold.correction_training_set) AS train_max,
    (SELECT min(created_at) FROM iceberg.gold.llm_eval_set) AS eval_min;
