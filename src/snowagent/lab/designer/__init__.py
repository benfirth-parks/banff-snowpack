"""Claude as designer (ADR-173): Claude rewrites the process agent's rules (code, not knobs), each version is scored
on the training winters only, and the better ones are kept and built on. The locked winters judge the result
afterwards; the 2026-27 blind test is never read."""
