# Manifest hash is SHA-256 of `ast.unparse()`, not whitespace-collapsed text

The Unit hash is `sha256(ast.unparse(node))` over a copy of the AST subtree of the unit with its docstrings removed: the docstring of the unit, and of each class, function and module inside it.

## Considered Options

- **mutate4go's `normalize`: collapse each whitespace run to one space.** It does not see indentation. In Python, indentation is block structure, so a re-indent that moves a statement into or out of a block gives the same hash, and the function is not tested again.
- **Normalise f-string quoting before hashing.** It hides a PEP 701 rendering change between Python minors. The hash corpus pins one digest per minor, so a third rendering fails loudly.
- **Hash the docstrings with the rest of the unit.** A docstring edit changes no Mutant and no test result, yet it re-scored the unit. A docstring that code reads at run time (`__doc__`) is the accepted gap: the function is scored again when its code next changes.
