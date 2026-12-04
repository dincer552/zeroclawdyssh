# DYSSH task orchestration

This deployment uses the native task control plane shipped with the VM's pinned ZeroClaw 0.9.0 build. It does not add Redis, Kafka, Temporal, or a second agent daemon.

## Runtime shape

- `ops` remains the primary agent and keeps its existing tool permissions.
- `worker` is a separate bounded delegate using the same NVIDIA NIM provider. Its risk profile exposes only `file_read`, `glob_search`, `web_search_tool`, and `web_fetch`; only those four tools are auto-approved. It has no shell, file-write, Git, or delegation tools.
- The worker can read the ops workspace but has no write access to it.
- Ops can start a detached worker task with `delegate(background=true)`. ZeroClaw returns a task ID; the ops turn can then answer the user while the background worker continues.
- Task operations are native: `list_results`, `check_result`, `await_sessions`, and `cancel_task`. Progress includes elapsed time, iteration count, recent tool activity, and the latest tool call.

## Concurrency and ordering

The ops prompt uses a response-first priority policy: answer the current message immediately where possible, handle explicit interruptions next, check existing task results when relevant, and delegate longer work last. Explicit user-specified task order is preserved. Independent read-only inspections may run in parallel; dependent or side-effecting steps remain ordered.

`parallel_tools = true` allows independent tool calls within an agent turn to execute concurrently. It is useful for parallel read-only inspections; writes and service operations must remain sequential.

The ops prompt normally allows one background worker at a time because the VM has roughly 0.9 GiB RAM. That limit is a model instruction, not a hard scheduler-enforced semaphore. A user may explicitly request multiple independent jobs, but this is not intended as an unlimited worker farm.

Important distinction: ZeroClaw persists task lifecycle in `data/control_plane.db`, including task identity, status, progress, and result references. It is not a FIFO queue for inbound SSH messages, and it is not a checkpointed execution engine. The pinned 0.9.0 recovery pass marks prior-process running tasks as `Lost`; it does not replay the interrupted model execution. Completed result artifacts survive restart, but live cancellation handles do not. Check the task status after any daemon restart. The ops prompt must never tell the user that a new long task is queued when it has not actually been queued.

## Similar-agent design comparison

OpenClaw's session queue separates four policies: `steer` (inject a new message at a safe model boundary), `followup` (run each message after the active turn), `collect` (combine compatible messages after a quiet window), and `interrupt` (cancel the active run and start the newest input). Those are useful patterns, but they are not implemented by ZeroClaw's A2A bridge today. See [OpenClaw queue modes](https://docs.openclaw.ai/concepts/queue).

For DYSSH, the immediate win is detached worker delegation plus task IDs, progress, and cancellation. A true ordered inbound-message queue would need a separate per-session dispatcher in the Android/bridge layer with sequence numbers, pending/running/completed/cancelled states, bounded concurrency, and explicit user-visible queue controls. It should be a separate follow-up rather than confusing ZeroClaw's background task store with a message queue.

## Lessons from other agent runtimes

- **OpenClaw:** separates active-turn steering from a FIFO follow-up queue, batching compatible messages (`collect`) and explicit interruption (`interrupt`). For DYSSH, a future queue should default to FIFO follow-up; a collect mode can merge quick, related messages after a short quiet period. A stop button should cancel the active task rather than silently replacing it.
- **AutoGen:** supports both a manager-controlled sequential group chat and concurrent processors. The first is useful for ordered specialist handoffs; the second is useful only for independent subtasks. On this VM, one read-only worker is a safer starting point than a large concurrent agent team.
- **LangGraph:** persists graph checkpoints and node writes so a workflow can resume from a saved step. ZeroClaw's task control plane records lifecycle and progress, but does not checkpoint the model's internal execution. If resumable multi-step work becomes essential, a future workflow layer needs explicit step checkpoints and idempotent side effects.

These patterns inform the next DYSSH queue phase; they are not claims that those capabilities already exist in the current bridge.

## Apply and rollback

Run `scripts/apply-task-orchestration.sh` on the VM as `azureuser`. It:

1. verifies the installed ZeroClaw binary is the reviewed `0.9.0 (6c78ba5)` build and the service is running;
2. backs up the live config, bridge, and current agent prompts;
3. merges only the reviewed ops/worker settings and installs the managed prompt sections;
4. installs the tested bridge and restarts `zeroclaw.service`;
5. restores the prior files and restarts the old config if the new service does not become active.

The ZeroClaw binary itself is not upgraded by this script.
