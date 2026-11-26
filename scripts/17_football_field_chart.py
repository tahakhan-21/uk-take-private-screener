"""
Step 17 - Draw the football field as a PNG (outputs/fig_football_field.png) from the recalculated
workbook (open and save GBG_valuation.xlsx in Excel first, or run LibreOffice recalculation).
"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from openpyxl import load_workbook

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
wb = load_workbook(ROOT / "outputs" / "GBG_valuation.xlsx", data_only=True)
ws = wb["Football field"]
rows, r = [], 5
while ws[f"A{r}"].value:
    rows.append((ws[f"A{r}"].value, ws[f"B{r}"].value, ws[f"C{r}"].value))
    r += 1
lab = {ws[f"A{k}"].value: ws[f"B{k}"].value for k in range(r, r + 8) if ws[f"A{k}"].value}
price, hi52 = lab["Current share price (p)"], lab["52-week high (p)"]
lo_off, hi_off = lab["Recommended offer range: low (p)"], lab["Recommended offer range: high (p)"]
if price is None:
    sys.exit("Workbook has no calculated values: open and save it in Excel, or recalculate first")

fig, ax = plt.subplots(figsize=(10, 6.2), facecolor="white")
ax.set_facecolor("white")
labels = [r[0] for r in rows][::-1]
for i, (lab, lo, hi) in enumerate(rows[::-1]):
    ax.barh(i, hi - lo, left=lo, color="0.35", edgecolor="black", height=0.55, zorder=3)
    box = dict(facecolor="white", edgecolor="none", pad=1)
    ax.text(lo + 2, i, f"{lo:.0f}p", va="center", ha="left", fontsize=8, color="white", fontweight="bold")
    ax.text(hi + 4, i, f"{hi:.0f}p", va="center", ha="left", fontsize=8, color="black", bbox=box)
ax.axvspan(lo_off, hi_off, color="0.85", zorder=0, label=f"PE ability-to-pay, 20%-15% IRR ({lo_off:.0f}-{hi_off:.0f}p)")
ax.axvline(price, color="black", linestyle="--", linewidth=1.2, label=f"Share price today ({price:.1f}p)")
ax.axvline(hi52, color="black", linestyle=":", linewidth=1.2, label=f"52-week high ({hi52:.1f}p)")
ax.set_yticks(range(len(labels)), labels)
ax.set_xlabel("Value per share (pence)")
ax.set_title("GB Group plc: valuation football field (pence per share; LSEG data and H1 FY27 results)")
ax.set_xlim(100, max(r[2] for r in rows) + 40)
ax.grid(axis="x", color="black", alpha=0.15)
ax.tick_params(colors="black")
for s in ax.spines.values():
    s.set_color("black")
ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=3, frameon=True, edgecolor="black", fontsize=8)
fig.tight_layout()
fig.savefig(ROOT / "outputs" / "fig_football_field.png", dpi=150)
print("saved fig_football_field.png")
