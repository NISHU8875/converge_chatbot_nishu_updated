# District Summary Template

Use this pattern to produce a structured district summary.

## Pattern

```python
import os

state = "Karnataka"
district = "Bangalore Urban"

summary_lines = [
    f"## {district} District — {state} (Census 2011)",
    "",
    "### Key Statistics",
    "| Metric | Value |",
    "|--------|-------|",
    "| Total Population | 96,21,551 |",
    "| Sex Ratio | 916 females per 1000 males |",
    "| Literacy Rate | 87.67% |",
    "| Urban Population | 90.94% |",
    "| Decadal Growth | 47.18% |",
    "| Population Density | 4,381 per sq km |",
    "",
    "### Highlights",
    "- Highest population density in Karnataka",
    "- Highest decadal growth rate in Karnataka",
    "- Lowest sex ratio in Karnataka",
    "- Most urbanised district in Karnataka",
]

summary = "\n".join(summary_lines)
print(summary)

out_path = os.path.join(_ARTIFACT_DIR, "district_summary.md")
with open(out_path, "w") as f:
    f.write(summary)
print(f"Summary saved: {out_path}")
```

## Notes
- Fill in the statistics from census_search results.
- Print the summary to stdout so the agent includes it in the response.
- `_ARTIFACT_DIR` is pre-defined.
