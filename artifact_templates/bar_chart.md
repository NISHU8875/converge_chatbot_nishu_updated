# Bar Chart Template

Use this pattern to produce a bar chart and save it as a PNG file.

## Required libraries
```python
import matplotlib.pyplot as plt
import numpy as np
import os
```

## Pattern

```python
import matplotlib.pyplot as plt
import os

# --- Data (fill in from census_search results) ---
labels = ["Karnataka", "Odisha", "MP"]   # x-axis labels
values = [75.36, 72.90, 69.30]           # metric values
title = "Literacy Rate by State (2011)"
ylabel = "Literacy Rate (%)"

# --- Chart ---
fig, ax = plt.subplots(figsize=(8, 5))
bars = ax.bar(labels, values, color=["#4C72B0", "#DD8452", "#55A868"])
ax.bar_label(bars, fmt="%.1f%%", padding=3)
ax.set_title(title, fontsize=14, fontweight="bold")
ax.set_ylabel(ylabel)
ax.set_ylim(0, max(values) * 1.2)
ax.spines[["top", "right"]].set_visible(False)
plt.tight_layout()

# --- Save to artifact directory ---
out_path = os.path.join(_ARTIFACT_DIR, "bar_chart.png")
plt.savefig(out_path, dpi=120, bbox_inches="tight")
plt.close()
print(f"Chart saved: {out_path}")
```

## Notes
- `_ARTIFACT_DIR` is pre-defined in the execution scope — use it as-is.
- Always call `plt.close()` after saving to free memory.
- Use descriptive filenames (e.g. `literacy_comparison.png`).
