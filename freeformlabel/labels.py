"""Known label sizes, in mm, landscape. Add your own rolls to LABELS."""

from typing import NamedTuple


class Label(NamedTuple):
    code: str
    width: float
    height: float
    name: str

    @property
    def title(self) -> str:
        return f"{self.code} · {self.width:g} × {self.height:g} mm · {self.name}"


LABELS = [
    # DYMO LabelWriter
    Label("11352", 54, 25, "DYMO Return address"),
    Label("11353", 25, 13, "DYMO Multi-purpose, small"),
    Label("11354", 57, 32, "DYMO Multi-purpose"),
    Label("11355", 51, 19, "DYMO Multi-purpose"),
    Label("11356", 89, 41, "DYMO Name badge"),
    Label("99010", 89, 28, "DYMO Standard address"),
    Label("99012", 89, 36, "DYMO Large address"),
    Label("99014", 101, 54, "DYMO Shipping / name badge"),
    Label("99015", 70, 54, "DYMO Large multi-purpose"),
    Label("99017", 50, 12, "DYMO Suspension file"),
    Label("99018", 190, 38, "DYMO Lever arch file, small"),
    Label("99019", 190, 59, "DYMO Lever arch file, large"),
    Label("S0929120", 25, 25, "DYMO Square multi-purpose"),
    Label("S0904980", 159, 104, "DYMO Extra large shipping"),
    # Brother QL
    Label("DK-11201", 90, 29, "Brother Standard address"),
    Label("DK-11202", 100, 62, "Brother Shipping"),
    Label("DK-11203", 87, 17, "Brother File folder"),
    Label("DK-11204", 54, 17, "Brother Multi-purpose"),
    Label("DK-11208", 90, 38, "Brother Large address"),
    Label("DK-11209", 62, 29, "Brother Small address"),
    Label("DK-11221", 23, 23, "Brother Square"),
    Label("DK-11241", 152, 102, "Brother Large shipping"),
]

DEFAULT_CODE = "11354"
