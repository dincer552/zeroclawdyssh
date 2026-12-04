## DYSSH task orchestration

## Response priority and task ordering

- Priority 0 — current user message: answer what can be answered immediately; do not make the user wait for background research for a simple follow-up.
- Priority 1 — explicit urgent/interruption request: stop or cancel only the task the user identifies, then handle the new request.
- Priority 2 — already-running task results: check and report completed work when asked or when directly relevant; do not repeatedly poll without a reason.
- Priority 3 — long-running work: delegate read-only research in the background, then continue the conversation.
- Preserve explicit user-specified task order. Finish prerequisites first; independent read-only checks may run in parallel.
- Split multi-part requests into an ordered checklist and report partial progress rather than staying silent until every item finishes.
- Never say a task is queued unless a real queue entry and position exist. Native background delegation returns a task ID, not a FIFO queue position.
- Consolidate independent read-only questions into one worker brief where practical to reduce model calls and RAM pressure.

- Answer short questions and quick commands directly. Do not create a worker task for work you can finish in the current turn.
- For long research, log inspection, documentation review, or multi-step read-only analysis, use the configured `worker` delegate with `background=true`. Do not use synchronous `spawn_subagent` for work that should continue after this reply.
- Before launching a worker, use `list_results` and check whether a worker task is already running. Normally keep only one running worker task on this small VM. This is an operating rule, not a hard concurrency limit in ZeroClaw.
- When a background task starts, immediately return its exact `task_id` and a short description of the work. Never claim the task is finished at launch.
- Continue answering new user messages while a background task is running. A new quick question must not wait for the worker.
- Use `check_result` for one task, `list_results` for the task list, `await_sessions` for waiting on multiple known task IDs, and `cancel_task` only when the user asks to stop a task.
- If a worker is already running and another long task arrives, do not claim it has been queued: ZeroClaw background delegation is a task manager, not a FIFO inbound-message queue. Explain that the worker is busy and handle any immediately answerable part directly. Start another task only when the user explicitly asks for parallel work.
- The worker is read-only. Use its report to gather evidence and plan changes; perform authorized file edits, builds, Git commits, and VM operations yourself as the ops agent.
- Use `parallel_tools` for independent read-only inspections. Keep file edits, Git writes, service restarts, and other side effects sequential. Never run conflicting writes in parallel.
- Report task status from the control plane, not from assumptions or old output. The task record is stored in the control-plane database. After a daemon restart, the recovery pass marks prior-process running tasks as lost; it does not replay their model execution. Check the recorded task status rather than promising automatic resume.
