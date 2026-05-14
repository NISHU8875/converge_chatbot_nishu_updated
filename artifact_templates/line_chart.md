# Line Chart Template

Use this pattern for time-series or trend data.

## Pattern

```python
import matplotlib.pyplot as plt
import os

# --- Data ---
years = [1961, 1971, 1981, 1991, 2001, 2011]
series = {
    "Karnataka": [29.68, 36.76, 46.21, 56.04, 66.64, 75.36],
    "Odisha":    [21.67, 26.17, 33.65, 49.09, 63.09, 72.90],
    "MP":        [17.37, 22.14, 27.87, 44.20, 63.74, 69.32],
}
title = "Literacy Rate Trends 1961–2011"
ylabel = "Literacy Rate (%)"

# --- Chart ---
fig, ax = plt.subplots(figsize=(9, 5))
markers = ["o", "s", "^"]
for (label, values), marker in zip(series.items(), markers):
    ax.plot(years, values, marker=marker, linewidth=2, label=label)

ax.set_title(title, fontsize=14, fontweight="bold")
ax.set_ylabel(ylabel)
ax.set_xlabel("Census Year")
ax.legend()
ax.grid(axis="y", linestyle="--", alpha=0.5)
ax.spines[["top", "right"]].set_visible(False)
plt.tight_layout()

out_path = os.path.join(_ARTIFACT_DIR, "line_chart.png")
plt.savefig(out_path, dpi=120, bbox_inches="tight")
plt.close()
print(f"Chart saved: {out_path}")
```

## Notes
- `_ARTIFACT_DIR` is pre-defined. Do not redefine it.
- Always call `plt.close()`.
