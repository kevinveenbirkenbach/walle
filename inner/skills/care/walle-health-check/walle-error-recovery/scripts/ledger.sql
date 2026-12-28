SELECT job_id, status, delivery_outcome, coalesce(started_at, claimed_at), finished_at, coalesce(error, '')
FROM executions
WHERE finished_at IS NOT NULL AND status IN ('completed', 'failed', 'unknown')
