# Playbook: usage

**Match when the user explicitly enters `usage` or `usage: <topic>`.** This playbook
answers in the current thread and can run during an open playbook.

## Steps

1. Read `docs/guide/usage.md`. For bare `usage`, use the Steps section. For
   `usage: <topic>`, use the section that covers the requested topic.
2. Give the user the next action and a copyable command or prompt. Use the syntax for
   their host. Show both hosts if the request leaves the host open.
3. Link the relevant guide section and stop. Treat work mentioned in the topic as an
   example. If a run is open, return to its current step after answering.
