# Part selection preferences

Read by the selection agent with `parts.csv`. The library computes requirements; the agent picks parts that meet them; the library validates.

- Prefer parts already in `parts.csv`; when two fit, prefer the most recently bought.
- Control wire 18 AWG unless the calculation needs bigger.
- Terminals: KN-T12 in the rail's colour. Jumpers: KN-2J12 / 3J12 / 4J12 / 10J12, never cut; the smallest bar that covers the bank.
- Banks over 10 positions: (to decide) KN-2JCC12 comb between bars, or separate feeds.
- PLC field I/O lands on ZIPLink; sensor power leads go to the common banks.
- Stay within one vendor's breaker and contactor families where possible.
- Never choose a part that fails a requirement. If nothing fits, say so and propose one marked `new=True`.
