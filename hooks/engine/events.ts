import type { EventName, HookOf } from 'claude-code'

export type ArgOf<E extends EventName> = Parameters<HookOf<E>>[1]

export type NextOf<E extends EventName> = Parameters<HookOf<E>>[2]
