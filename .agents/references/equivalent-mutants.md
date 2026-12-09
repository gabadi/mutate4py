# Equivalent Survivors — mutate4py Project

An equivalent Survivor is a Mutant that no input can tell apart from the original code. This project handles it by rewriting the code. The source carries no `# mutate4py: equivalent` markers.

## Rewrite route

1. Find the Site on the Survivor's line in the `just mutate` report.
2. If a unit test can kill the Mutant, write that test.
3. If not, rewrite the code so that the Site is removed or the Mutant can be killed.
4. Run `just mutate <file>` and check that the Survivor is gone.

## Site kinds

Discovery in `src/mutate4py/_discovery.py` makes Mutants only from these Sites:

- the binary operators `+`, `-` and `*`;
- comparison operators;
- `and` and `or`;
- unary operators;
- the constants `True` and `False`, and the integers `0` and `1`.

A `None` or a string literal is never a Site, so a Survivor never comes from one.

## Recorded patterns

No recurring pattern is recorded for the current code. When a pattern recurs, add it here with three facts: the Site kind, the function where it occurs, and the rewrite that removes the Site.
