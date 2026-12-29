select reader, writers, findings from answer
where commit_id = ? and counts = 1 and (stops > 0 or (base = ? and purpose = ?))
order by stops desc
