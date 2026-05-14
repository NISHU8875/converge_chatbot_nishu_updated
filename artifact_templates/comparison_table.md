# Comparison Table Template

Use this pattern to produce a formatted Markdown table and optionally save it.

## Pattern

```python
import pandas as pd
from tabulate import tabulate
import os

# --- Data ---
data = {
    "State":          ["Karnataka", "Odisha", "Madhya Pradesh"],
    "Population":     [61095297,    41974218,  72626809],
    "Sex Ratio":      [973,         979,        931],
    "Literacy (%)":   [75.36,       72.90,      69.32],
    "Urban (%)":      [38.67,       16.68,      27.63],
}
df = pd.DataFrame(data)

# --- Print as markdown table (captured as stdout) ---
md_table = tabulate(df, headers="keys", tablefmt="pipe", showindex=False)
print(md_table)

# --- Optionally save ---
out_path = os.path.join(_ARTIFACT_DIR, "comparison_table.md")
with open(out_path, "w") as f:
    f.write("## Comparison Table\n\n")
    f.write(md_table)
print(f"Table saved: {out_path}")
```

## Notes
- Use `tabulate` with `tablefmt="pipe"` for GitHub-flavoured Markdown.
- Print the table to stdout — the agent will include it in the response.
- `_ARTIFACT_DIR` is pre-defined.
