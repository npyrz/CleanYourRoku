#!/usr/bin/env python3
"""Make the launcher's small Inter fonts from the official release.

    python3 scripts/make_fonts.py <unzipped Inter release>/extras/ttf

Keeps Latin letters, punctuation and a few symbols (each file drops from about 400 KB to
under 100 KB) and makes the numerals equal-width, so prices and clocks don't jiggle. Roku
can't switch font features on, so the equal-width digits are made the default ones.

Needs fonttools (pip3 install fonttools). Inter is under the SIL Open Font License.
"""
import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

OUT = Path(__file__).resolve().parents[1] / "fonts"
KEEP = [*range(0x20, 0x180), *range(0x2010, 0x2028), 0x2030, 0x2032, 0x2033, 0x2039, 0x203A, 0x20AC, 0x2116, 0x2122,
        *range(0x2190, 0x2194), 0x2197, 0x2198, 0x2212, 0x2248, 0x2260, 0x2264, 0x2265, 0x25B2, 0x25BC, 0x25CF]
FONTS = ["InterDisplay-SemiBold", "Inter-SemiBold", "Inter-Medium", "Inter-Regular"]


def equal_digits(font):
    swaps = {}
    gsub = font["GSUB"].table
    for record in gsub.FeatureList.FeatureRecord:
        if record.FeatureTag != "tnum":
            continue
        for index in record.Feature.LookupListIndex:
            for table in gsub.LookupList.Lookup[index].SubTable:
                swaps.update(getattr(getattr(table, "ExtSubTable", table), "mapping", {}))
    for table in font["cmap"].tables:
        for code in range(0x30, 0x3A):
            name = table.cmap.get(code)
            if name in swaps:
                table.cmap[code] = swaps[name]


def main():
    source = Path(sys.argv[1])
    for name in FONTS:
        font = TTFont(source / f"{name}.ttf")
        equal_digits(font)
        options = subset.Options(layout_features=["kern", "mark", "mkmk", "ccmp"], hinting=False, name_IDs=["*"])
        cutter = subset.Subsetter(options)
        cutter.populate(unicodes=KEEP)
        cutter.subset(font)
        font.save(OUT / f"{name}.ttf")
        widths = {font["hmtx"][font.getBestCmap()[code]][0] for code in range(0x30, 0x3A)}
        print(f"{name}: {(OUT / f'{name}.ttf').stat().st_size // 1024} KB, digit widths {sorted(widths)}")


if __name__ == "__main__":
    main()
