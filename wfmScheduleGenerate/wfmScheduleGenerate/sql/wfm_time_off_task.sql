SELECT 
    tr.customer_id,
    tr.wfm_config_id,
    tr.agent_id,
    tr.timeoff_task_id,
    tr.start_timestamp,
    tr.end_timestamp,
    tr.timeoff_status_id,
    tk.task_name
FROM &timeoff_request_table AS tr
LEFT JOIN &timeoff_status_table AS ts 
    ON tr.timeoff_status_id = ts.timeoff_status_id
LEFT JOIN &task_table AS  tk 
    ON tr.timeoff_task_id = tk.task_id 
WHERE
    tr.customer_id =&customer_id 
    AND tr.wfm_config_id=&wfm_config_id 
    AND tr.timeoff_status_id = (SELECT timeoff_status_id FROM &timeoff_status_table WHERE LOWER(status)='approved' LIMIT 1)
    AND tr.start_timestamp::DATE >= &start_timestamp
    AND tr.end_timestamp::DATE <= &end_timestamp
    AND tr.agent_id in &agent_id
