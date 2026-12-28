"""Turn quarterly sales into a bar chart or a line chart."""

import json
from argparse import ArgumentParser
from pathlib import Path
from tempfile import mkdtemp

from agno.tools.visualization import VisualizationTools

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--line", action="store_true", help="Plot the trend as a line.")
    args = parser.parse_args()

    sales: dict[str, int | float] = {"Q1": 100, "Q2": 150, "Q3": 120, "Q4": 180}
    output = mkdtemp(prefix="sales-", dir=Path.cwd())
    charts = VisualizationTools(output_dir=output)
    draw = charts.create_line_chart if args.line else charts.create_bar_chart
    result = json.loads(
        draw(
            data=sales,
            title="Quarterly sales",
            x_label="Quarter",
            y_label="Units sold",
            filename="sales.png",
        )
    )
    if result["status"] != "success":
        raise SystemExit(result["error"])
    print("Saved chart:", result["file_path"])
